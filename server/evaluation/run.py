"""End-to-end evaluation on labelled Python and Java samples (Milestone 4).

Measures, for every sample in evaluation/samples:
  - Code Analysis Agent: precision, recall and F1 against the labels
  - Security Agent: precision, recall, F1, severity agreement and OWASP category agreement
  - Remediation Agent: verified fixes, labelled vulnerabilities gone after the fix, score before/after
  - Code Assistant: answers mention the expected fix, are short, and retrieval finds the right document
  - RAG retrieval: hit@k and MRR on the knowledge base question sets
  - PDF report: every section and every finding is in the exported report

This calls the real LLMs, so GEMINI_API_KEY or GROQ_API_KEY must be set in .env.
Run from the backend folder (the server folder on Windows):

    python -m evaluation.run                     # all samples
    python -m evaluation.run --only py_medium_accounts.py
    python -m evaluation.run --delay 30          # wait longer between samples (free-tier limits)
    python -m evaluation.run --skip-recheck      # do not re-review the corrected code (fewer API calls)

Results are written to evaluation/results/: a JSON file with every number, a Markdown summary
and the PDF report for each sample.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path

from app.agents.assistant import answer_question
from app.agents.llm import LLMError, has_api_key
from app.agents.orchestrator import run_review, run_syntax_review
from app.report.pdf_report import SECTION_TITLES, build_pdf
from app.submission.validator import validate
from evaluation import metrics

HERE = Path(__file__).resolve().parent
SAMPLES = HERE / "samples"
LABELS = HERE / "labels.json"
RESULTS = Path(os.getenv("EVAL_RESULTS_DIR", HERE / "results"))  # the portal reads the same folder


def review(code: str, language: str, with_fix: bool = True) -> dict:
    check = validate(code, language)
    if not check.is_valid:
        return run_syntax_review(code, language, check.error, with_fix)
    return run_review(code, language, with_fix)


def get_retriever():
    try:
        from app import config
        from app.rag.retriever import Retriever

        return Retriever(config.VECTOR_STORE_DIR, backend=config.EMBEDDING_BACKEND, model=config.EMBEDDING_MODEL)
    except Exception as exc:
        print(f"  (knowledge base not available: {exc})")
        return None


def evaluate_sample(name: str, spec: dict, retriever, delay: float, recheck: bool, reports_dir: Path) -> dict:
    code = (SAMPLES / name).read_text(encoding="utf-8")
    language = spec["language"]
    labels = metrics.resolve_labels(code, spec["expected"])
    print(f"\n== {name} ({spec['complexity']}, {len(code.splitlines())} lines, {len(labels)} labelled issues)")

    started = time.time()
    report = review(code, language)
    seconds = round(time.time() - started, 1)
    findings = report["findings"]
    result = {
        "sample": name, "language": language, "complexity": spec["complexity"],
        "lines": len(code.splitlines()), "labels": len(labels), "seconds": seconds,
        "agent_errors": report.get("errors", {}), "score_before": report.get("score"),
        "findings": len(findings),
    }
    result["detection"] = metrics.detection_scores(findings, labels)

    # PDF report
    pdf = build_pdf(report, code, name)
    (reports_dir / f"{Path(name).stem}.pdf").write_bytes(pdf)
    result["report"] = metrics.report_completeness(pdf, report, SECTION_TITLES)

    # Remediation
    fix = report.get("fix") or {}
    result["remediation"] = {"produced": bool(fix.get("corrected_code")), "verified": bool(fix.get("verified")),
                             "changes": len(fix.get("changes") or []), "warnings": fix.get("warnings") or []}
    if recheck and fix.get("verified"):
        time.sleep(delay)
        after = review(fix["corrected_code"], language, with_fix=False)
        sec_labels = [lb for lb in labels if lb["agent"] == "security"]
        remaining = metrics.still_detected(after["findings"], sec_labels)
        result["remediation"].update({
            "score_after": after.get("score"),
            "security_labels": len(sec_labels),
            "security_still_reported": remaining,
            "security_resolved": (len(sec_labels) - len(remaining)) / len(sec_labels) if sec_labels else None,
            "recheck_errors": after.get("errors", {}),
        })

    # Code assistant
    answers = []
    for q in spec.get("questions", []):
        time.sleep(delay / 2)
        passages, chunk_ids = [], []
        if retriever is not None:
            hits = retriever.search(q["q"], k=3)
            if hits:
                hits = [h for h in hits if h.score >= 0.75 * hits[0].score]
            passages = [{"text": h.text} for h in hits]
            chunk_ids = [h.chunk_id for h in hits]
        a = answer_question(q["q"], findings, passages, code=code, language=language)
        scores = metrics.answer_scores(a["answer"], q["keywords"])
        answers.append({"question": q["q"], "answer": a["answer"], "mode": a["mode"], **scores,
                        "retrieval_hit": metrics.retrieval_hit(chunk_ids, q.get("sources", []))})
    result["assistant"] = answers

    d = result["detection"]
    print(f"  security recall {fmt(d['security']['recall'])}, quality recall {fmt(d['quality']['recall'])}, "
          f"report {result['report']['completeness']:.0%}, fix verified {result['remediation']['verified']}, {seconds}s")
    if d["missed"]:
        print(f"  missed: {', '.join(d['missed'])}")
    return result


def fmt(value) -> str:
    return "-" if value is None else f"{value:.0%}"


def ratio(a: int, b: int) -> float | None:
    return a / b if b else None


def aggregate(results: list[dict]) -> dict:
    agg: dict = {}
    for group in ("security", "quality"):
        tp = sum(r["detection"][group]["tp"] for r in results)
        fp = sum(r["detection"][group]["fp"] for r in results)
        fn = sum(r["detection"][group]["fn"] for r in results)
        agg[group] = metrics.prf(tp, fp, fn)
    matched = sum(r["detection"]["severity"]["matched"] for r in results)
    agg["severity_exact"] = ratio(sum(r["detection"]["severity"]["exact"] for r in results), matched)
    agg["severity_within_one"] = ratio(sum(r["detection"]["severity"]["within_one"] for r in results), matched)
    agg["owasp_correct"] = ratio(sum(r["detection"]["owasp"]["correct"] for r in results), matched)
    clean = [r for r in results if r["complexity"] == "clean"]
    agg["false_alarms_on_clean_code"] = sum(r["detection"]["security"]["fp"] for r in clean)

    rem = [r["remediation"] for r in results if r["remediation"]["produced"]]
    agg["fix_verified"] = ratio(sum(1 for x in rem if x["verified"]), len(rem))
    rechecked = [x for x in rem if x.get("security_labels")]
    agg["security_resolved_after_fix"] = ratio(
        sum(x["security_labels"] - len(x["security_still_reported"]) for x in rechecked),
        sum(x["security_labels"] for x in rechecked))
    pairs = [(r["score_before"], r["remediation"].get("score_after")) for r in results
             if r["score_before"] is not None and r["remediation"].get("score_after") is not None]
    agg["average_score_before"] = sum(a for a, _ in pairs) / len(pairs) if pairs else None
    agg["average_score_after"] = sum(b for _, b in pairs) / len(pairs) if pairs else None

    answers = [a for r in results for a in r["assistant"]]
    generated = [a for a in answers if a["mode"] == "generated"]
    agg["assistant_answers"] = len(answers)
    agg["assistant_mentions_expected"] = ratio(sum(1 for a in generated if a["mentions_expected"]), len(generated))
    agg["assistant_concise"] = ratio(sum(1 for a in generated if a["concise"]), len(generated))
    with_sources = [a for a in answers if a["retrieval_hit"] is not None]
    agg["assistant_retrieval_hit"] = ratio(sum(1 for a in with_sources if a["retrieval_hit"]), len(with_sources))

    agg["report_completeness"] = sum(r["report"]["completeness"] for r in results) / len(results) if results else None
    return agg


def rag_scores(retriever) -> dict:
    if retriever is None:
        return {}
    from app.rag.evaluate import EVAL_SET, HOLDOUT_SET, evaluate

    return {"main": evaluate(retriever, verbose=False), "holdout": evaluate(retriever, verbose=False, questions=HOLDOUT_SET)}


def markdown(results: list[dict], agg: dict, rag: dict, started: datetime) -> str:
    p = lambda v: fmt(v)  # noqa: E731
    lines = [
        "# End-to-end evaluation results",
        "",
        f"Run: {started:%d %b %Y %H:%M}. Samples: {len(results)}. "
        "Precision counts findings that match no label as false positives, so it is a lower bound.",
        "",
        "## Summary",
        "",
        "| Measure | Result |",
        "| --- | --- |",
        f"| Security Agent precision / recall / F1 | {p(agg['security']['precision'])} / {p(agg['security']['recall'])} / {p(agg['security']['f1'])} |",
        f"| Code Analysis Agent precision / recall / F1 | {p(agg['quality']['precision'])} / {p(agg['quality']['recall'])} / {p(agg['quality']['f1'])} |",
        f"| Severity matches label (exact / within one level) | {p(agg['severity_exact'])} / {p(agg['severity_within_one'])} |",
        f"| OWASP category correct | {p(agg['owasp_correct'])} |",
        f"| Security false alarms on the clean sample | {agg['false_alarms_on_clean_code']} |",
        f"| Corrected code verified | {p(agg['fix_verified'])} |",
        f"| Labelled vulnerabilities gone after the fix | {p(agg['security_resolved_after_fix'])} |",
        f"| Average score before / after fix | {agg['average_score_before'] or '-'} / {agg['average_score_after'] or '-'} |",
        f"| Assistant answers mention the expected fix | {p(agg['assistant_mentions_expected'])} |",
        f"| Assistant answers under 180 words (code excluded) | {p(agg['assistant_concise'])} |",
        f"| Assistant retrieval finds an expected document | {p(agg['assistant_retrieval_hit'])} |",
        f"| PDF report completeness | {p(agg['report_completeness'])} |",
    ]
    if rag:
        for name, s in rag.items():
            lines.append(f"| RAG {name} set ({s['questions']} questions): hit@1 / hit@3 / hit@5 / MRR | "
                         f"{p(s['hit@1'])} / {p(s['hit@3'])} / {p(s['hit@5'])} / {s['mrr']:.2f} |")
    lines += ["", "## Per sample", "",
              "| Sample | Complexity | Lines | Security recall | Quality recall | Score before | Score after | Fix verified | Report |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in results:
        d = r["detection"]
        lines.append(f"| {r['sample']} | {r['complexity']} | {r['lines']} | {p(d['security']['recall'])} | "
                     f"{p(d['quality']['recall'])} | {r['score_before'] if r['score_before'] is not None else '-'} | "
                     f"{r['remediation'].get('score_after', '-')} | {'yes' if r['remediation']['verified'] else 'no'} | "
                     f"{r['report']['completeness']:.0%} |")
    lines += ["", "## Missed issues", ""]
    for r in results:
        if r["detection"]["missed"]:
            lines.append(f"- **{r['sample']}**: {', '.join(r['detection']['missed'])}")
    errors = [(r["sample"], r["agent_errors"]) for r in results if r["agent_errors"]]
    if errors:
        lines += ["", "## Agent errors during the run", ""]
        lines += [f"- {s}: {e}" for s, e in errors]
    return "\n".join(lines) + "\n"


def run_evaluation(names: list[str] | None = None, delay: float = 20.0, recheck: bool = True,
                   progress=None) -> Path:
    """Run the evaluation and save the results. Returns the path of the JSON results file.

    progress(done, total, name) is called before each sample and once at the end (name None),
    so the portal can show how far the run has got.
    """
    specs = {k: v for k, v in json.loads(LABELS.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    names = names or list(specs)
    started = datetime.now()
    RESULTS.mkdir(exist_ok=True)
    reports_dir = RESULTS / "reports"
    reports_dir.mkdir(exist_ok=True)
    retriever = get_retriever()

    results = []
    for i, name in enumerate(names):
        if progress:
            progress(i, len(names), name)
        if i:
            time.sleep(delay)
        try:
            results.append(evaluate_sample(name, specs[name], retriever, delay, recheck, reports_dir))
        except LLMError as exc:
            print(f"  skipped: {exc}")
    if progress:
        progress(len(names), len(names), None)
    if not results:
        raise LLMError("Every sample was skipped because the AI could not be reached. Try again later.")

    agg = aggregate(results)
    rag = rag_scores(retriever)
    stamp = f"{started:%Y%m%d_%H%M%S}"
    out = RESULTS / f"evaluation_{stamp}.json"
    out.write_text(
        json.dumps({"run": started.isoformat(), "summary": agg, "rag": rag, "samples": results}, indent=2), encoding="utf-8")
    md = markdown(results, agg, rag, started)
    (RESULTS / f"evaluation_{stamp}.md").write_text(md, encoding="utf-8")
    print("\n" + md)
    print(f"Saved to {RESULTS}")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="End-to-end evaluation on labelled samples.")
    parser.add_argument("--only", nargs="*", help="sample file names to run (default: all)")
    parser.add_argument("--delay", type=float, default=20.0, help="seconds to wait between LLM-heavy steps")
    parser.add_argument("--skip-recheck", action="store_true", help="do not re-review the corrected code")
    args = parser.parse_args()

    if not has_api_key():
        raise SystemExit("Set GEMINI_API_KEY or GROQ_API_KEY in .env first.")
    run_evaluation(args.only, args.delay, not args.skip_recheck)


if __name__ == "__main__":
    main()
