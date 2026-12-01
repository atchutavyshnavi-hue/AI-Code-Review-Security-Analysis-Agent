"""Check retrieval quality with a fixed set of test questions.

For each question we know which document(s) should answer it. The script
reports, over all questions:

- hit@1 / hit@3 / hit@5: share of questions where a correct document is in the top 1 / 3 / 5
- MRR (mean reciprocal rank): 1.0 if the right document is always first, 0.5 if always second, ...

Run from the backend folder after building the index:

    python -m app.rag.evaluate
"""

from __future__ import annotations

import argparse

from app import config
from app.rag.retriever import Retriever

# (question, acceptable doc_ids)
EVAL_SET: list[tuple[str, set[str]]] = [
    ("How do I prevent SQL injection in Java?", {"cs-sql_injection_prevention", "cs-query_parameterization"}),
    ("Use prepared statements with parameterized queries in Python", {"cs-query_parameterization", "cs-sql_injection_prevention"}),
    ("How should I escape user input before putting it in an HTML page?", {"cs-cross_site_scripting_prevention"}),
    ("XSS through innerHTML and document.write in JavaScript", {"cs-dom_based_xss_prevention", "cs-cross_site_scripting_prevention"}),
    ("How to protect forms against cross-site request forgery with tokens", {"cs-cross-site_request_forgery_prevention"}),
    ("Where should API keys and database passwords be stored instead of source code?", {"cs-secrets_management"}),
    ("hardcoded password in Java code", {"cs-secrets_management"}),
    ("API key written directly in source code", {"cs-secrets_management"}),
    ("Which algorithm should I use to hash user passwords? bcrypt or argon2", {"cs-password_storage"}),
    ("Limit failed login attempts and protect against brute force", {"cs-authentication"}),
    ("Session ID cookie should be HttpOnly and Secure, regenerate after login", {"cs-session_management"}),
    ("User can change the id in the URL and see another user's order", {"cs-insecure_direct_object_reference_prevention", "cs-authorization", "top10-a01"}),
    ("Deny access by default and enforce authorization checks on the server", {"cs-authorization", "top10-a01"}),
    ("Do not show stack traces to users; handle exceptions safely", {"cs-error_handling", "top10-a10"}),
    ("Running shell commands with user input, Runtime.exec, os.system", {"cs-os_command_injection_defense"}),
    ("Deserializing untrusted data with Java ObjectInputStream or Python pickle", {"cs-deserialization"}),
    ("What security events should an application log?", {"cs-logging", "top10-a09"}),
    ("Validate input with an allowlist of allowed characters and length", {"cs-input_validation"}),
    ("Encrypting sensitive data at rest with AES and managing keys", {"cs-cryptographic_storage"}),
    ("Restrict uploaded file types and file size", {"cs-file_upload"}),
    ("Keep third-party libraries updated and scan dependencies for known vulnerabilities", {"cs-vulnerable_dependency_management", "top10-a03"}),
    ("What is security misconfiguration, like debug mode and default passwords?", {"top10-a02"}),
]


def evaluate(retriever: Retriever, k: int = 5, verbose: bool = True) -> dict:
    hits = {1: 0, 3: 0, 5: 0}
    rr_total = 0.0
    rows = []
    for question, expected in EVAL_SET:
        results = retriever.search(question, k=k)
        doc_ids = [r.chunk_id.rsplit("-", 1)[0] for r in results]
        rank = next((i + 1 for i, d in enumerate(doc_ids) if d in expected), None)
        for n in hits:
            if rank is not None and rank <= n:
                hits[n] += 1
        rr_total += 1.0 / rank if rank else 0.0
        rows.append((question, rank, results[0].source if results else "-"))

    n = len(EVAL_SET)
    summary = {
        "questions": n,
        "hit@1": round(hits[1] / n, 3),
        "hit@3": round(hits[3] / n, 3),
        "hit@5": round(hits[5] / n, 3),
        "mrr": round(rr_total / n, 3),
        "embedder": retriever.embedder.name,
    }
    if verbose:
        for question, rank, top in rows:
            mark = f"rank {rank}" if rank else "MISS  "
            print(f"{mark:7} | {question[:62]:62} | top: {top}")
        print()
        print(
            f"Embedder: {summary['embedder']}\n"
            f"hit@1 {summary['hit@1']:.0%}  hit@3 {summary['hit@3']:.0%}  "
            f"hit@5 {summary['hit@5']:.0%}  MRR {summary['mrr']:.2f}  ({n} questions)"
        )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate knowledge base retrieval.")
    parser.add_argument("--index", default=config.VECTOR_STORE_DIR)
    args = parser.parse_args()
    evaluate(Retriever(args.index, backend=config.EMBEDDING_BACKEND, model=config.EMBEDDING_MODEL))


if __name__ == "__main__":
    main()
