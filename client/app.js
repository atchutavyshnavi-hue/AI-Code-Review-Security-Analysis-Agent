const API = "http://127.0.0.1:8000";

const FINDING_SECTIONS = [
  { key: "errors", title: "Errors", hint: "The code will not run until these are fixed." },
  { key: "security", title: "Security", hint: "Vulnerabilities found by the Security agent (OWASP)." },
  { key: "runtime", title: "Runtime risks", hint: "The code will crash or give wrong results in normal use." },
  { key: "suggestions", title: "Suggestions", hint: "Style, naming and design. These do not stop the code." },
];

// The corrected-code review shows only errors and security findings.
const HIDDEN_IN_CORRECTED = ["runtime", "suggestions"];

const HEALTH_CLASS = {
  "Good": "good",
  "Needs attention": "attention",
  "Poor": "poor",
  "Critical": "critical",
  "Not ready": "blocked",
  "Not scored": "muted",
};

const $ = (id) => document.getElementById(id);

const el = {
  modeButtons: document.querySelectorAll(".mode-btn"),
  tabButtons: document.querySelectorAll(".tab"),
  pasteBox: $("paste-box"),
  uploadBox: $("upload-box"),
  code: $("code"),
  file: $("file"),
  fileName: $("file-name"),
  language: $("language"),
  submit: $("submit"),
  output: $("output"),
  outputStatus: $("output-status"),
  changes: $("changes"),
  copy: $("copy"),
  results: $("results"),
  summary: $("summary"),
  chat: $("chat"),
  chatForm: $("chat-form"),
  question: $("question"),
  ask: $("ask"),
  status: $("status"),
  downloadReport: $("download-report"),
};

let mode = "paste";
let selectedFile = null;
let lastReport = null; // the original review, used by the PR summary and the assistant
let lastCode = ""; // the reviewed code, sent to the assistant
let lastFileName = null; // the uploaded file's name, used in the PDF report

// ---------- helpers ----------

function node(tag, className = "", text = null) {
  const n = document.createElement(tag);
  if (className) n.className = className;
  if (text !== null) n.textContent = text; // textContent keeps user text from running as HTML
  return n;
}

async function postJson(path, body) {
  const r = await fetch(API + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return { ok: r.ok, status: r.status, data: await r.json() };
}

function sectionOf(f) {
  if (f.agent === "syntax" || f.agent === "compile") return "errors";
  if (f.agent === "security") return "security";
  if (f.category === "Error Handling") return "runtime";
  return "suggestions";
}

function scoreLabel(data) {
  if (data.syntax_error) return "not scored (it did not parse)";
  if (data.score === null) return "unavailable (the analysis did not finish)";
  return `${data.score} / 100`;
}

// ---------- input ----------

function setMode(next) {
  mode = next;
  el.modeButtons.forEach((b) => {
    const active = b.dataset.mode === next;
    b.classList.toggle("active", active);
    b.setAttribute("aria-pressed", String(active));
  });
  el.pasteBox.hidden = next !== "paste";
  el.uploadBox.hidden = next !== "upload";
}

async function readInput() {
  if (mode === "upload") {
    if (!selectedFile) {
      addStatus("Choose a .py or .java file first.", "warning");
      return null;
    }
    const code = await selectedFile.text();
    const language = selectedFile.name.toLowerCase().endsWith(".py") ? "python" : "java";
    return { code, language, note: "", upload: selectedFile };
  }

  const code = el.code.value;
  if (!code.trim()) {
    addStatus("Paste some code first.", "warning");
    return null;
  }
  let language = el.language.value;
  let note = "";
  if (language === "auto") {
    const { data } = await postJson("/api/detect", { code });
    if (!data.language) {
      addStatus(`${data.note} Choose Python or Java in the dropdown.`, "warning");
      return null;
    }
    language = data.language;
    note = `Detected ${data.language} (${data.confidence} confidence). `;
  }
  return { code, language, note, upload: null };
}

// Returns true when the review should run. A syntax error still goes on to the review,
// because the backend returns a corrected version for it.
async function submitCode(input) {
  let response;
  if (input.upload) {
    const body = new FormData();
    body.append("file", input.upload);
    response = await fetch(`${API}/api/submissions/upload`, { method: "POST", body });
  } else {
    response = await fetch(`${API}/api/submissions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: input.language, code: input.code }),
    });
  }

  const data = await response.json();
  if (response.status === 422) {
    renderSyntaxError(data, input.code, input.note);
    return true;
  }
  if (!response.ok) {
    addStatus(data.detail || "Something went wrong.", "error");
    return false;
  }
  addStatus(`${input.note}No syntax errors found in your ${data.language} code.`, "success");
  return true;
}

async function onSubmit() {
  resetResults();
  resetOutput();
  lastReport = null;
  lastCode = "";
  lastFileName = null;
  el.downloadReport.disabled = true;
  el.submit.disabled = true;
  try {
    const input = await readInput();
    if (!input) return;
    lastFileName = input.upload ? input.upload.name : null;
    const ready = await submitCode(input);
    if (ready) await reviewCode(input.code, input.language);
  } catch (error) {
    addStatus(`Cannot reach the backend. Is it running at ${API}?`, "error");
  } finally {
    el.submit.disabled = false;
  }
}

// ---------- findings panel ----------

function resetResults() {
  el.results.replaceChildren();
}

function addBlock(...children) {
  const block = node("div", "block");
  block.append(...children);
  el.results.append(block);
  block.scrollIntoView({ behavior: "smooth", block: "nearest" });
  return block;
}

function addStatus(text, kind = "info") {
  return addBlock(node("p", `msg ${kind}`, text));
}

function buildSnippet(code, errorLine, context = 3) {
  const lines = code.split("\n");
  const center = errorLine || 1;
  const pre = node("pre", "snippet");
  for (let n = Math.max(1, center - context); n <= Math.min(lines.length, center + context); n++) {
    const marker = n === center ? ">>" : "  ";
    pre.append(node("div", n === center ? "error-line" : "", `${marker} ${String(n).padStart(4)} | ${lines[n - 1]}`));
  }
  return pre;
}

function renderSyntaxError(data, code, note) {
  if (note) addStatus(note.trim(), "info");
  const err = data.syntax_error;
  const position = `Line ${err.line ?? "?"}${err.column ? `, column ${err.column}` : ""}`;
  const card = node("div", "syntax-card");
  card.append(node("h3", "", "Syntax error"), node("p", "", `${position}: ${err.message}`), buildSnippet(code, err.line));
  addBlock(card);
}

// Severity counts for the pills. Suggestions are left out, so the counts show
// only errors, security issues and runtime risks.
function countExcludingSuggestions(findings) {
  const counted = findings.filter((f) => sectionOf(f) !== "suggestions");
  const count = (severity) => counted.filter((f) => f.severity === severity).length;
  return { critical: count("critical"), high: count("high"), medium: count("medium"), low: count("low") };
}

function countsRow(c) {
  const row = node("div", "counts");
  for (const [label, n] of [["Critical", c.critical], ["High", c.high], ["Medium", c.medium], ["Low", c.low]]) {
    row.append(node("span", "pill", `${label} ${n}`));
  }
  return row;
}

// The matching lines of the corrected code, with the changed lines highlighted.
function buildFixedSnippet(fixed) {
  const pre = node("pre", "snippet fixed");
  const changed = new Set(fixed.changed || []);
  fixed.lines.forEach((text, i) => {
    const n = fixed.start + i;
    const isChanged = changed.has(n);
    pre.append(node("div", isChanged ? "fixed-line" : "", `${isChanged ? "+ " : "  "} ${String(n).padStart(4)} | ${text}`));
  });
  return pre;
}

// Changes from the corrected code that mention this finding's line ("Line 12: ...").
function changesForLine(changes, line) {
  if (!line) return [];
  return (changes || []).filter((c) => {
    const m = /^lines?\s+(\d+)(?:\s*[-–,]\s*(\d+))?/i.exec(c.trim());
    if (!m) return false;
    const from = Number(m[1]);
    const to = m[2] ? Number(m[2]) : from;
    return line >= from && line <= to;
  });
}

// A compact row (severity, title, line) that opens to show the explanation,
// the error lines from the submitted code, the fix and the matching change.
function findingCard(f, code, changes) {
  const card = node("details", `finding ${f.severity}`);
  const summary = node("summary", "finding-summary");
  summary.append(
    node("span", `badge ${f.severity}`, f.severity.toUpperCase()),
    node("span", "finding-title", f.title),
    node("span", "finding-line", f.line ? `line ${f.line}` : "")
  );

  const body = node("div", "finding-body");
  const meta = [f.category, f.owasp, f.cwe].filter(Boolean).join(" · ");
  if (meta) body.append(node("p", "finding-meta", meta));
  if (f.explanation) body.append(node("p", "", f.explanation));
  if (code && f.line) {
    body.append(node("div", "finding-label", "Error lines"), buildSnippet(code, f.line, 2));
  }
  if (f.fixed && f.fixed.lines && f.fixed.lines.length) {
    body.append(node("div", "finding-label", "Fixed code"), buildFixedSnippet(f.fixed));
    if (f.fixed.note) body.append(node("p", "muted small-note", f.fixed.note));
  }
  body.append(node("div", "finding-label", "Fix"), node("p", "finding-fix", f.suggestion || "No fix suggested."));
  const related = changesForLine(changes, f.line);
  if (related.length) {
    const list = node("ul", "finding-changes");
    for (const c of related) list.append(node("li", "", c));
    body.append(node("div", "finding-label", "Changed in the corrected code"), list);
  }
  card.append(summary, body);
  return card;
}

function findingSection(section, items, code, changes) {
  const wrap = node("div", "finding-section");
  wrap.append(node("h4", "", `${section.title} (${items.length})`), node("p", "muted", section.hint));
  for (const f of items) wrap.append(findingCard(f, code, changes));
  return wrap;
}

// Opens or closes every finding in the review.
function expandToggle() {
  const button = node("button", "ghost expand-all", "Expand all");
  button.type = "button";
  button.addEventListener("click", () => {
    const open = button.textContent === "Expand all";
    button.closest(".block").querySelectorAll("details.finding").forEach((d) => (d.open = open));
    button.textContent = open ? "Collapse all" : "Expand all";
  });
  return button;
}

// beforeText is set only for the corrected-code review.
function renderReview(data, beforeText, code = "") {
  const isCorrected = beforeText !== null;
  const heading = node("div", "review-heading");
  heading.append(node("h3", "", isCorrected ? "Corrected code review" : "AI review"));
  if (data.findings.length) heading.append(expandToggle());
  const parts = [heading];

  const scoreRow = node("div", "score-row");
  const box = node("div", "score-box");
  const value = data.syntax_error || data.score === null ? "—" : String(data.score);
  box.append(node("div", "score-value", value), node("div", "score-label", isCorrected ? "Score after fix" : "Review score"));
  let note;
  if (isCorrected) note = `Before fix: ${beforeText}`;
  else if (data.syntax_error) note = "The code does not parse, so it is not scored until it is fixed.";
  else note = "An estimate: each finding lowers the score by its severity.";
  scoreRow.append(box, node("p", "muted", note));
  parts.push(scoreRow);

  if (!isCorrected) parts.push(countsRow(countExcludingSuggestions(data.findings)));

  const visible = data.findings.filter((f) => !(isCorrected && HIDDEN_IN_CORRECTED.includes(sectionOf(f))));
  const hasErrors = Object.keys(data.errors || {}).length > 0;
  if (visible.length === 0 && !hasErrors) {
    parts.push(node("p", "msg success", isCorrected ? "No errors or security issues in the corrected code." : "No issues found."));
  }

  for (const section of FINDING_SECTIONS) {
    if (isCorrected && HIDDEN_IN_CORRECTED.includes(section.key)) continue;
    const items = visible.filter((f) => sectionOf(f) === section.key);
    if (items.length) parts.push(findingSection(section, items, code, data.fix && data.fix.changes));
  }

  for (const [step, message] of Object.entries(data.errors || {})) {
    parts.push(node("p", "msg warning", `${step} step: ${message}`));
  }
  addBlock(...parts);
}

async function reviewCode(code, language, withFix = true, beforeText = null) {
  const waiting = addStatus(beforeText !== null ? "Reviewing the corrected code..." : "Reviewing with AI...", "info");
  const { ok, data } = await postJson("/api/reviews", { code, language, with_fix: withFix });
  waiting.remove();
  if (!ok) {
    addStatus(data.detail || "The AI review failed.", "error");
    return;
  }
  renderReview(data, beforeText, code);
  if (data.fix) showFix(data.fix, data.language, scoreLabel(data));
  if (beforeText === null) {
    lastReport = data;
    lastCode = code;
    el.downloadReport.disabled = false;
    if (!el.summary.hidden) refreshSummary();
  }
}

// ---------- corrected code panel ----------

function resetOutput() {
  el.output.textContent = "";
  el.outputStatus.textContent = "The corrected code appears here after a review.";
  el.outputStatus.className = "output-status muted";
  el.changes.replaceChildren();
  el.copy.disabled = true;
}

function showFix(fix, language, scoreText) {
  el.output.textContent = fix.corrected_code || "";
  el.outputStatus.textContent = fix.verified
    ? "Checked: no syntax errors and no unsafe calls."
    : `Not verified: ${fix.verify_message}`;
  el.outputStatus.className = `output-status ${fix.verified ? "ok" : "bad"}`;
  el.changes.replaceChildren(
    ...(fix.changes || []).map((c) => node("li", "", c)),
    ...(fix.warnings || []).map((w) => node("li", "warning-item", `Warning: ${w}`))
  );
  el.copy.disabled = !fix.corrected_code;
}

async function onCopy() {
  try {
    await navigator.clipboard.writeText(el.output.textContent);
    el.copy.textContent = "Copied";
  } catch (error) {
    el.copy.textContent = "Copy failed";
  }
  setTimeout(() => (el.copy.textContent = "Copy"), 1500);
}

// ---------- PR summary tab ----------

function switchTab(name) {
  el.tabButtons.forEach((b) => {
    const active = b.dataset.tab === name;
    b.classList.toggle("active", active);
    b.setAttribute("aria-selected", String(active));
  });
  el.results.hidden = name !== "review";
  el.summary.hidden = name !== "summary";
  if (name === "summary") refreshSummary();
}

async function refreshSummary() {
  if (!lastReport) {
    el.summary.replaceChildren(node("p", "muted", "Run a review to create a PR summary."));
    return;
  }
  el.summary.replaceChildren(node("p", "muted", "Preparing the summary..."));
  try {
    const { ok, data } = await postJson("/api/summary", { report: lastReport });
    if (!ok) {
      el.summary.replaceChildren(node("p", "msg error", data.detail || "Could not create the summary."));
      return;
    }
    renderSummary(data);
  } catch (error) {
    el.summary.replaceChildren(node("p", "msg error", "Cannot reach the backend."));
  }
}

function renderSummary(s) {
  const wrap = node("div", "block");

  const top = node("div", "summary-top");
  top.append(
    node("span", `health ${HEALTH_CLASS[s.health] || "muted"}`, s.health),
    node("span", "summary-score", s.score === null ? "not scored" : `${s.score} / 100`)
  );
  wrap.append(top, node("p", "summary-overview", s.overview), countsRow(s.severity_breakdown));

  const sb = s.section_breakdown;
  wrap.append(
    node("p", "muted", `Errors ${sb.errors} · Security ${sb.security} · Runtime risks ${sb.runtime} · Suggestions ${sb.suggestions}`)
  );

  wrap.append(node("h4", "", "Prioritized fix list"));
  if (s.fix_list.length === 0) {
    wrap.append(node("p", "msg success", "Nothing to fix in this code."));
  } else {
    const list = node("ol", "fix-list");
    for (const item of s.fix_list) {
      const where = item.line ? ` · line ${item.line}` : "";
      const li = node("li", "");
      li.append(
        node("div", "fix-head", `${item.type} · ${item.severity.toUpperCase()}${where}`),
        node("div", "fix-title", item.title),
        node("div", "muted", item.action)
      );
      list.append(li);
    }
    wrap.append(list);
  }

  wrap.append(
    node(
      "p",
      "muted",
      s.fix_available
        ? "A verified corrected version is in the Corrected code panel."
        : "No verified corrected version yet."
    )
  );
  el.summary.replaceChildren(wrap);
}

// ---------- PDF report ----------

async function onDownloadReport() {
  if (!lastReport) return;
  const label = el.downloadReport.textContent;
  el.downloadReport.disabled = true;
  el.downloadReport.textContent = "Preparing PDF...";
  try {
    const r = await fetch(`${API}/api/report`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ report: lastReport, code: lastCode, filename: lastFileName }),
    });
    if (!r.ok) throw new Error((await r.json()).detail || "Could not create the report.");
    const url = URL.createObjectURL(await r.blob());
    const link = document.createElement("a");
    const stem = (lastFileName || "code").replace(/\.[^.]+$/, "").replace(/[^A-Za-z0-9_-]+/g, "_");
    link.href = url;
    link.download = `code_review_${stem}.pdf`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    addStatus(error.message || "Cannot reach the backend.", "error");
  } finally {
    el.downloadReport.textContent = label;
    el.downloadReport.disabled = !lastReport;
  }
}

// ---------- code assistant ----------

function appendChat(role, ...children) {
  const msg = node("div", `chat-msg ${role}`);
  msg.append(...children);
  el.chat.append(msg);
  msg.scrollIntoView({ behavior: "smooth", block: "end" });
  return msg;
}

function assistantContent(data) {
  const parts = [node("p", "", data.answer || "No answer was found.")];
  if (data.note) parts.push(node("p", "muted", data.note));
  return parts;
}

async function onAsk(event) {
  event.preventDefault();
  const question = el.question.value.trim();
  if (question.length < 3) return;
  el.question.value = "";
  el.ask.disabled = true;
  el.chat.querySelector(".chat-hint")?.remove();
  appendChat("user", node("p", "", question));
  const pending = appendChat("bot", node("p", "muted", "Thinking..."));
  try {
    const { ok, data } = await postJson("/api/assistant", { question, report: lastReport || {}, code: lastCode, k: 3 });
    pending.remove();
    if (!ok) {
      appendChat("bot", node("p", "msg error", data.detail || "The assistant could not answer."));
    } else {
      appendChat("bot", ...assistantContent(data));
    }
  } catch (error) {
    pending.remove();
    appendChat("bot", node("p", "msg error", "Cannot reach the backend. Is it running?"));
  } finally {
    el.ask.disabled = false;
  }
}

// ---------- status and events ----------

async function checkHealth() {
  try {
    const r = await fetch(`${API}/api/health`);
    el.status.textContent = r.ok ? "Backend connected" : "Backend error";
    el.status.className = `status ${r.ok ? "ok" : "bad"}`;
  } catch (error) {
    el.status.textContent = "Backend offline";
    el.status.className = "status bad";
  }
}

el.modeButtons.forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
el.tabButtons.forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));

el.file.addEventListener("change", () => {
  selectedFile = el.file.files[0] || null;
  el.fileName.textContent = selectedFile ? selectedFile.name : "No file chosen";
});

el.submit.addEventListener("click", onSubmit);
el.code.addEventListener("keydown", (event) => {
  if (event.ctrlKey && event.key === "Enter") onSubmit();
});
el.copy.addEventListener("click", onCopy);
el.downloadReport.addEventListener("click", onDownloadReport);
el.chatForm.addEventListener("submit", onAsk);

setMode("paste");
checkHealth();
