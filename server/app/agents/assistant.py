"""Conversational Code Assistant: answers follow-up questions about a review.

The LLM answers from the user's code, the review findings and its own programming
knowledge. OWASP knowledge base passages are given to the model as background only;
they are not shown to the user. Answers are structured Markdown: a direct answer, then
"Why it matters", "How to fix" and a short code example when they help.

If the LLM is unavailable (for example, the quota is used up), a short answer is
built from the findings instead, so the user still gets something useful.
"""

from __future__ import annotations

from app.agents.llm import LLMError, generate_json

MAX_CODE_CHARS = 12000

OFF_TOPIC_ANSWER = (
    "I can only help with questions about your code, this review and secure coding. "
    "Try asking about a finding, a fix or the corrected code."
)

PROMPT = """You are a senior secure-coding mentor inside a code review tool.
Answer the developer's question about their code so that it is easy to read and understand.

Format the answer in simple Markdown:
- Start with **one or two plain sentences** that answer the question directly.
- Then, only when they help, add these parts in this order, each under a bold label on its own line:
  **Why it matters** - 1 to 3 short bullet points ("- ...").
  **How to fix** - numbered steps ("1. ..."), each one short and concrete.
  **Example** - a short fenced code block (```{fence}) with only the lines that change, at most 12 lines.
- A simple question gets a simple answer: skip the parts it does not need.
- Use `backticks` for names of functions, variables and calls. Mention line numbers as "line 22".
- Keep the whole answer under about 150 words, not counting the code.

Scope rule (check this first):
- You only answer questions about programming, software development, code quality, software
  security, this code or this review. A question is in scope if it asks about any of these, even
  loosely (for example "what should I fix first?" or "is this safe?").
- For anything else (general knowledge, geography, history, maths homework, news, people, health,
  personal advice, jokes, writing that is not about code), do not answer it. Return
  {{"answer": "", "off_topic": true}} instead.

Content rules:
- Use the code, the review findings and your own programming knowledge.
- For security questions, follow the OWASP guidelines below when they cover the topic and do not
  contradict them. Do not quote them or mention sources.
- Only talk about problems that are in the code or the findings. If the code does not show enough
  to answer, say so in one sentence instead of guessing.

Code ({language}):
{code}

Review findings:
{findings}

Background guidelines:
{passages}

Question: {question}

Return ONLY a JSON object: {{"answer": "<your answer>", "off_topic": false}}"""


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
    """Return {"answer", "mode", "note"}. mode is "generated", "off_topic" or "fallback"."""
    prompt = PROMPT.format(
        fence=(language or "").lower() or "text",
        language=language or "unknown",
        code=(code or "(not provided)")[:MAX_CODE_CHARS],
        findings=_findings_text(findings),
        passages=_passages_text(passages),
        question=question,
    )
    try:
        data = generate_json(prompt)
        if data.get("off_topic") is True:
            return {"answer": OFF_TOPIC_ANSWER, "mode": "off_topic", "note": ""}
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
