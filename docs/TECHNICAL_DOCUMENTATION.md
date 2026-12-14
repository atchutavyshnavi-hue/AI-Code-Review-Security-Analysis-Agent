# Technical Documentation

AI Code Review & Security Analysis Agent — version 1.0 (Milestone 4)

## 1. Purpose and scope

The system reviews Python and Java source code. It finds code quality problems and security vulnerabilities, explains them, produces a corrected version of the code, summarises the review like a pull request, exports a PDF report, and answers follow-up questions in a chat.

Scope: single files or snippets up to 100 KB, in Python or Java. The code is parsed and compiled, never executed.

## 2. Architecture

```text
Browser portal (HTML/CSS/JS)
        │ REST (JSON, PDF)
        ▼
FastAPI backend
 ├─ Submission module ─── language detection, syntax check (ast / javalang), SQLite
 ├─ Orchestrator
 │    ├─ Code Analysis Agent ──── LLM
 │    ├─ Security Agent ───────── LLM + OWASP context from the knowledge base
 │    ├─ Compile check ────────── pyflakes / javac
 │    └─ Severity calibration and duplicate removal
 ├─ Remediation Agent ────────── LLM, then parse and safety verification
 ├─ PR Summary Agent ─────────── rule-based
 ├─ Report module ────────────── assessment, roadmap, PDF (reportlab)
 ├─ Code Assistant ───────────── LLM + knowledge base
 └─ Knowledge base (RAG) ─────── 36 OWASP documents, ChromaDB
```

All LLM calls go through one module (`app/agents/llm.py`). Gemini is tried first; if it fails (quota, timeout, missing key), the same prompt is sent to Groq. Every agent asks for JSON output at temperature 0.1.

## 3. Review flow

1. **Submit.** The portal sends pasted code or an uploaded file. The language is detected if not chosen.
2. **Syntax check.** Python uses `ast.parse`; Java uses `javalang`, trying a whole file, then a class body, then statements in a method.
3. **Code that does not parse** skips the analysis agents. The syntax error becomes finding `E-001` (critical), the Remediation Agent still produces a corrected version, and the code is not scored.
4. **Code that parses** goes to the orchestrator, which runs three checks in parallel (a thread pool of 3):
   - Code Analysis Agent (LLM)
   - Security Agent (LLM, with OWASP passages chosen from risky patterns in the code)
   - Compile check (pyflakes or javac, no LLM)
5. **Calibration.** Findings are calibrated (section 5) and duplicates removed, then sorted by severity and line.
6. **Remediation.** If there are findings, the Remediation Agent rewrites the code and the result is verified.
7. **Scoring.** Score = 100 − (25 per critical, 10 per high, 5 per medium, 2 per low), minimum 0. It is left empty if an analysis agent failed.
8. **Results.** The portal shows the findings in four sections, the corrected code, the PR summary, the PDF report and the assistant.

If one agent fails, the others' findings are still returned and the failure is listed under `errors`.

## 4. Agents

| Agent | File | Input | Output |
| --- | --- | --- | --- |
| Code Analysis | `agents/quality_agent.py` | Code with line numbers | Findings: Code Smell, Design, Complexity, Error Handling, Naming |
| Security | `agents/security_agent.py` | Code with line numbers, OWASP passages | Findings with OWASP Top 10:2025 category |
| Compile check | `agents/compile_check.py` | Code | Undefined names (pyflakes), javac errors, with line and type |
| Remediation | `agents/remediation_agent.py` | Code, findings | Corrected code, list of changes, verified flag, warnings |
| PR Summary | `agents/pr_summary.py` | Review report | Health, overview, severity and section counts, top-10 fix list |
| Code Assistant | `agents/assistant.py` | Question, code, findings, OWASP passages | A short answer |

### Prompt design (Milestone 4)

- **Shared severity rubric.** Both analysis agents get the same written definitions of critical, high, medium and low, with examples (`agents/severity.py`).
- **Explicit checklists.** The Code Analysis prompt lists the smells, design and complexity problems to check (for example functions over about 40 lines, nesting deeper than 3 levels, mutable default arguments, unclosed resources). The Security prompt lists the OWASP categories and the common vulnerability types.
- **Grounding.** The Security prompt includes OWASP passages for the risky patterns found in the code (`rag/context.py`), and asks for the input-to-dangerous-call path in each explanation.
- **Specific suggestions.** Every agent must name the function, variable or call to change, report each problem once at the line where it starts, and not invent issues. The Code Analysis Agent reports at most 10 findings.
- **Remediation rules.** Parameterized queries, no `eval`/`exec`/`pickle`, no `shell=True`, secrets from environment variables, bcrypt/argon2/PBKDF2 for passwords, `secrets`/`SecureRandom` for tokens, no empty error handlers, resources closed with `with` or try-with-resources, and each change listed with its line number.
- **Assistant.** At most 3 sentences or 4 bullet points. Security advice must follow the OWASP passages; if the code does not show enough to answer, it says so instead of guessing.

## 5. Severity scoring and consistency

The model does not always give the same severity to the same problem, so `agents/severity.py` applies fixed rules after the agents answer:

- **Security findings.** A finding that matches a known vulnerability type gets that type's severity and OWASP category:

| Type | Severity | OWASP 2025 |
| --- | --- | --- |
| SQL injection, OS command injection, code injection (eval) | critical | A05 Injection |
| Unsafe deserialization (pickle, ObjectInputStream) | critical | A08 |
| XSS, XXE | high | A05 |
| Path traversal, SSRF, broken access control | high | A01 |
| Hardcoded secret, weak password hashing (MD5, SHA-1) | high | A04 |
| Insecure authentication | high | A07 |
| CSRF | medium | A01 |
| Insecure randomness, weak cipher | medium | A04 |
| Debug mode, stack traces, information disclosure | medium | A02 |
| Sensitive data in logs | medium | A09 |

  Other security findings keep the model's severity, and their OWASP label is normalised to the 2025 form (for example `A5` becomes `A05:2025 Injection`).
- **Quality findings.** Each category has a maximum severity: Naming is at most low; Code Smell, Complexity and Design are at most medium; Error Handling is at most high.
- **Duplicates.** A quality finding on the same line as a security finding, describing the same problem, is removed. Exact repeats are removed too.

**Portal sections:** Errors (syntax and compile), Security, Runtime risks (quality findings in Error Handling) and Suggestions (other quality findings). Severity counts and the PR summary sentence leave out suggestions.

## 6. Knowledge base and retrieval (RAG)

- **Sources:** 26 OWASP Cheat Sheets and the 10 OWASP Top 10:2025 pages (`knowledge_base/`).
- **Ingestion** (`python -m app.rag.ingest`): images, links and HTML are removed, and documents are split at headings into chunks of about 500 tokens with 75 tokens of overlap. Code blocks are never cut.
- **Embeddings:** `all-MiniLM-L6-v2` (sentence-transformers). If that model is unavailable, a keyword-hashing embedder is used. Vectors are stored in ChromaDB (cosine similarity).
- **Search (Milestone 4)** in `rag/retriever.py`:
  1. **Query expansion.** Developer wording is mapped to OWASP vocabulary, for example "hardcoded password" adds "secrets management" and "stack trace" adds "error handling".
  2. **Re-ranking.** Four times more candidates than needed are fetched, and chunks whose document title shares words with the query get a small boost.
  3. **Diversity.** At most 2 chunks are taken from one document.
  4. **Relevance filter.** For the assistant, a passage is used only if its score is at least 75% of the best passage's score.
- **OWASP context for the Security agent** (`rag/context.py`): risky code patterns (SQL calls, `os.system`, `pickle`, secrets, MD5, `random`, file paths, URL fetches, XML parsers, broad catches) are mapped to queries. The top passage for each (at most 4) is added to the prompt. If the knowledge base is missing, the review runs without context.

## 7. Remediation verification

The corrected code is marked **verified** only if all of these hold:

1. It is not empty, and it kept its line breaks.
2. It parses (the same syntax checker as for submissions).
3. It contains no `eval(`, `exec(` or `pickle.load(s)(` (`ast.literal_eval` is allowed).

Empty error handlers (`except ...: pass`, `catch (...) {}`) do not block verification, but are reported as warnings. An unverified fix is still shown, with the reason.

## 8. PR summary and PDF report

**PR summary** (`/api/summary`, no LLM): a health label (Good ≥ 90, Needs attention ≥ 70, Poor ≥ 40, otherwise Critical; "Not ready" if the code has errors or does not parse), an overview sentence, severity and section counts, the top 10 fixes, and whether a verified fix exists.

**PDF report** (`/api/report`, `app/report/`, no LLM):

| Section | Content |
| --- | --- |
| 1. Overall code quality assessment | Health, score, verdict (for example "Not ready to merge: fix 2 critical security issues first"), and ratings for correctness, security, reliability and maintainability |
| 2. Findings summary | Overview sentence and counts per section |
| 3. Severity breakdown | Severity × section table and a bar chart |
| 4. Remediation roadmap | Phase 1 fix immediately (errors, critical security); Phase 2 before release (other security, high runtime risks); Phase 3 reliability; Phase 4 clean up (suggestions) |
| 5. Detailed findings | Every finding with severity, category, OWASP, line, explanation and fix |
| 6. Corrected code | Verification result, warnings, changes and the corrected code |
| Appendix | The reviewed code with line numbers |

Text is converted to characters the built-in PDF fonts can draw, and code listings stop after 400 lines.

## 9. API

| Method | Endpoint | Body | Response |
| --- | --- | --- | --- |
| POST | `/api/submissions` | `{language, code}` | 201 submission, or 422 with `syntax_error` |
| POST | `/api/submissions/upload` | form field `file` | as above; 415 for other file types |
| POST | `/api/detect` | `{code}` | `{language, confidence, note}` |
| POST | `/api/reviews` | `{code, language, with_fix}` | `{language, findings, counts, score, fix, errors, syntax_error?}` |
| POST | `/api/summary` | `{report}` | PR summary |
| POST | `/api/report` | `{report, code, filename}` | `application/pdf` |
| POST | `/api/assistant` | `{question, report, code, k}` | `{answer, mode, note}` |
| POST | `/api/knowledge/search` | `{query, k, category}` | Retrieved chunks |
| GET | `/api/knowledge/stats`, `/api/health` | | Statistics, status |

A finding has: `id`, `agent` (syntax, compile, quality, security), `category`, `line`, `severity`, `title`, `explanation`, `suggestion`, `owasp`.

## 10. Testing and evaluation

**Unit and integration tests** (`python -m pytest -q`, 112 tests, no API key needed; the LLM is replaced by fixed answers):

| Area | Files |
| --- | --- |
| Submission, validation, detection | `test_api.py`, `test_validator.py`, `test_detector.py` |
| Knowledge base and retrieval | `test_rag.py` |
| Agents, orchestrator, LLM fallback | `test_agents.py`, `test_llm_fallback.py`, `test_score.py` |
| Compile check, remediation and its safety | `test_compile_check.py`, `test_remediation.py`, `test_remediation_safety.py` |
| PR summary and assistant | `test_milestone3.py` |
| Severity calibration, OWASP context, query expansion | `test_m4_optimization.py` |
| PDF report, roadmap, assessment | `test_m4_report.py` |
| Evaluation harness, including a full offline run | `test_m4_evaluation.py` |

**End-to-end evaluation** (`python -m evaluation.run`, real LLMs):

| Sample | Language | Complexity | Labelled issues |
| --- | --- | --- | --- |
| `py_simple_calculator.py` | Python | simple | 2 |
| `py_medium_accounts.py` | Python | medium | 7 |
| `py_complex_documents.py` | Python | complex | 10 |
| `py_clean_inventory.py` | Python | clean (false alarms) | 0 |
| `JavaSimpleGrades.java` | Java | simple | 4 |
| `JavaMediumUserDao.java` | Java | medium | 5 |
| `JavaComplexFileService.java` | Java | complex | 9 |

Each label gives the agent, the issue type, the line (found from a text snippet), the expected severity, the OWASP category and keywords. A finding matches a label if it comes from the right agent, is within 3 lines (more for nesting), and mentions a keyword. Each finding matches at most one label.

| Criterion | Measure |
| --- | --- |
| Code Analysis Agent accuracy and coverage | Precision, recall and F1 against the quality labels |
| Security Agent effectiveness and severity | Precision, recall and F1; severity exact and within one level; OWASP category correct; false alarms on the clean sample |
| Remediation quality | Share of fixes verified; labelled vulnerabilities no longer reported when the corrected code is reviewed again; score before and after |
| Assistant relevance and grounding | Answer mentions the expected fix; answer under 90 words; retrieval finds an expected OWASP document |
| PR summary and report completeness | Every report section and every finding title present in the PDF |
| RAG retrieval relevance | hit@1, hit@3, hit@5 and MRR on 22 main and 14 held-out questions |

Precision treats findings that match no label as false positives. Some of them are real issues the labels do not list, so precision is a lower bound.

## 11. Security of the tool itself

- The submitted code is parsed and compiled in a temporary folder, never run.
- API keys are read from `.env`, which is excluded from git.
- The portal inserts all text with `textContent`, so code and model output cannot run as HTML.
- Uploads are limited to `.py` and `.java`, 100 KB, UTF-8, and folder paths are removed from file names.
- CORS is open (`*`) for local development; restrict it before deployment.

## 12. Limitations and future work

- LLM output varies between runs; the free tiers have rate limits.
- `javalang` supports older Java syntax better than the newest features.
- Single-file analysis: problems that span several files are not found.
- **Future work:** multi-file and repository review, GitHub pull-request integration, more languages, caching of reviews, and fine-tuned severity models.
