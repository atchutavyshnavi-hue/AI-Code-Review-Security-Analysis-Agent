"""Conversational Code Assistant: answers follow-up questions about a review.

The LLM answers from the user's code, the review findings and its own programming
knowledge. OWASP knowledge base passages are given to the model as background only;
they are not shown to the user. Answers are short and direct.

If the LLM is unavailable (for example, the quota is used up), a short answer is
built from the findings instead, so the user still gets something useful.
"""

from __future__ import annotations

from app.agents.llm import LLMError, generate_json

MAX_CODE_CHARS = 12000

PROMPT = """You are a helpful secure coding assistant inside a code review tool.
Answer the user's question about their code.

Rules:
- Be short and direct: at most 3 sentences, or at most 4 short bullet points when listing.
- Answer only what was asked. No introductions, no summaries, no extra explanation.
- Use the code, the review findings and your own programming knowledge.
- For security questions, base the advice on the OWASP guidelines below when they cover the topic,
  and do not contradict them. Do not quote them or mention sources.
- Only talk about problems that are in the code or the findings. If the code does not show
  enough to answer, say so in one sentence instead of guessing.
- When you mention a problem in the code, give its line number if you know it.
- If the question needs code, give only the few lines that are needed.

Code ({language}):
{code}

Review findings:
{findings}

Background guidelines:
{passages}

Question: {question}

Return ONLY a JSON object: {{"answer": "<your answer>"}}"""


def _findings_text(findings: list[dict]) -> str:
    lines = [
        f"- [{f.get('severity')}] {f.get('title')} (line {f.get('line') or '?'}): {f.get('suggestion')}"
        for f in findings[:20]
    ]
    return "\n".join(lines) or "(no findings)"


def _passages_text(passages: list[dict]) -> str:
    return "\n\n".join(p["text"][:600] for p in passages[:3]) or "(none)"


def _fallback_answer(findings: list[dict]) -> str:
    """A short answer built from the findings when the LLM cannot be reached."""
    if not findings:
        return "The review found no issues in this code."
    top = findings[:3]
    parts = [f"{f.get('title')} (line {f.get('line') or '?'}, {f.get('severity')})" for f in top]
    more = f" and {len(findings) - len(top)} more" if len(findings) > len(top) else ""
    return "Main issues: " + "; ".join(parts) + more + "."


def answer_question(
    question: str,
    findings: list[dict],
    passages: list[dict],
    code: str = "",
    language: str = "",
) -> dict:
    """Return {"answer", "mode", "note"}. mode is "generated" or "fallback"."""
    prompt = PROMPT.format(
        language=language or "unknown",
        code=(code or "(not provided)")[:MAX_CODE_CHARS],
        findings=_findings_text(findings),
        passages=_passages_text(passages),
        question=question,
    )
    try:
        data = generate_json(prompt)
        answer = str(data.get("answer", "")).strip()
    except LLMError as exc:
        return {
            "answer": _fallback_answer(findings),
            "mode": "fallback",
            "note": f"The AI is unavailable right now ({str(exc)[:120]}).",
        }

    if not answer:
        return {"answer": _fallback_answer(findings), "mode": "fallback", "note": "The AI returned no answer."}
    return {"answer": answer, "mode": "generated", "note": ""}
