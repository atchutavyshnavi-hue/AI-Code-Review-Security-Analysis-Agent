# Final Demonstration Script

About 10 minutes. The demo analyses three code samples of increasing complexity, then shows the PDF report, the PR summary, the assistant and the evaluation results.

## Before the demo

1. Start the backend: `cd server`, `venv\Scripts\activate`, `uvicorn app.main:app --reload`.
2. Start the portal: `cd client`, `python -m http.server 5500`, open http://127.0.0.1:5500.
3. Check that the top bar says **Backend connected**.
4. Keep these files ready (in `server/evaluation/samples/`):
   - `py_simple_calculator.py` (simple, 20 lines)
   - `JavaMediumUserDao.java` (medium, 33 lines)
   - `py_complex_documents.py` (complex, 80 lines)
5. Run `python -m evaluation.run` beforehand and keep the result file open (`server/evaluation/results/evaluation_....md`).
6. Free-tier limits: wait about a minute between reviews. If a review fails with a quota message, use the PDF report saved by the evaluation run instead.

## 1. Introduction (1 minute)

"This is an AI code review and security analysis agent for Python and Java. Several agents work together: a Code Analysis Agent for quality, a Security Agent for OWASP vulnerabilities, and a compile check. Then a Remediation Agent writes corrected code. The Security Agent and the assistant use a knowledge base of 36 OWASP documents."

## 2. Sample 1: simple Python (2 minutes)

1. Choose **File Upload**, select `py_simple_calculator.py`, click **Submit**.
2. Point out:
   - **Security:** critical code injection at line 5, `eval` of user input, OWASP A05:2025 Injection.
   - **Runtime risks:** the bare `except: pass` at line 15 hides every error.
   - The **score** and the **severity counts**. Suggestions are not counted.
3. Show the **Corrected code** panel: "Checked: no syntax errors and no unsafe calls". `eval` is replaced, and the change list gives line numbers.

## 3. Sample 2: medium Java (2 minutes)

1. Upload `JavaMediumUserDao.java`.
2. Point out:
   - Two **SQL injections** (string concatenation in `executeQuery`). Both are critical, because the same vulnerability type always gets the same severity.
   - The **hardcoded database password**: high, A04.
   - **Quality:** the empty `catch`, and connections that are never closed.
3. Open the **PR summary** tab: the health label, the overview, and the prioritized fix list (security first).
4. Click **Download PDF report** and open it. Walk through the cover page, then sections 2 to 5 (overall quality assessment, findings summary, severity breakdown, remediation roadmap), then one detailed finding with its vulnerable and fixed code.

## 4. Sample 3: complex Python (2 minutes)

1. Upload `py_complex_documents.py`, a Flask service with 6 planted vulnerabilities and several design problems.
2. Point out:
   - `pickle.loads` of an upload (critical, A08), path traversal in `download`, `render_template_string` with user input, a `random` reset token, the `delete` route with no authorization, `debug=True`.
   - **Design problems:** the duplicated `summarise` / `summarise_shared` logic, deep nesting, long parameter lists, and global state.
3. In the PDF report, show the **remediation roadmap**: Phase 1 is the critical issues, Phase 2 is the rest of the security issues, and Phase 4 is the design clean-up.

## 5. Code assistant (1 minute)

Ask, with the complex sample still loaded:
- "Is it safe to load the uploaded file with pickle?"
- "How do I stop users from downloading files outside the upload folder?"

Point out that the answers are short, refer to this code, and follow the OWASP guidance.

## 6. Evaluation results (1.5 minutes)

Open the **Evaluation** tab in the portal: it shows the latest run as charts. Start a run before the demo with **Run evaluation** (about 15 to 20 minutes), since it uses the AI quota.


Show the evaluation summary table:
- **Security Agent:** precision, recall and F1, severity agreement and OWASP category accuracy; false alarms on the clean file.
- **Code Analysis Agent:** precision, recall and F1.
- **Remediation:** fixes verified, and vulnerabilities gone when the fix is reviewed again (score before and after).
- **Assistant:** answers that mention the expected fix, and retrieval hits.
- **Retrieval:** hit@5 rose from 86% to 100% on the main set, and from 71% to 100% on held-out questions.
- **Report completeness.**
- **Tests:** "141 automated tests pass".

## 7. Close (30 seconds)

"Milestone 4 added the PDF report, a labelled evaluation across simple, medium and complex Python and Java code, and optimizations: consistent severities, OWASP-grounded security findings, better retrieval and stricter remediation. Future work: multi-file review and GitHub pull-request integration."

## If something fails

| Problem | What to do |
| --- | --- |
| "quota" or 429 error | Wait one minute and submit again, or show the saved PDF from `evaluation/results/reports/` |
| Assistant says the knowledge base is not built | Run `python -m app.rag.ingest` in the server folder |
| "Backend offline" | Restart uvicorn; check the terminal for errors |
| Corrected code "Not verified" | Explain the safety check, then submit again |
