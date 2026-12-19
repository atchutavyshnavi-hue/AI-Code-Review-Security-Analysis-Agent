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
  evaluation: $("evaluation"),
  suggestions: $("suggestions"),
};

// Colours for the four finding types (validated categorical slots 1 to 4) and the severities.
const TYPE_COLORS = {
  errors: "var(--series-1)",
  security: "var(--series-2)",
  runtime: "var(--series-3)",
  suggestions: "var(--series-4)",
};
const SEVERITY_COLORS = {
  critical: "var(--critical)",
  high: "var(--high)",
  medium: "var(--medium)",
  low: "var(--low)",
};

// Short OWASP Top 10:2025 names for chart labels (the full name is in the tooltip).
const OWASP_SHORT = {
  A01: "A01 Access Control", A02: "A02 Misconfiguration", A03: "A03 Supply Chain", A04: "A04 Cryptography",
  A05: "A05 Injection", A06: "A06 Insecure Design", A07: "A07 Authentication", A08: "A08 Integrity",
  A09: "A09 Logging & Alerting", A10: "A10 Exceptional Conditions",
};
function owaspShort(name) {
  const m = /A(\d{1,2})/.exec(name || "");
  return m ? OWASP_SHORT[`A${m[1].padStart(2, "0")}`] || name : name || "Not classified";
}

function healthOf(score) {
  if (score === null || score === undefined) return "Not scored";
  if (score >= 90) return "Good";
  if (score >= 70) return "Needs attention";
  if (score >= 40) return "Poor";
  return "Critical";
}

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
  el.suggestions.hidden = true;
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

// Dashboard row at the top of the Findings tab: score, findings by type, severity bars.
function reviewOverview(data) {
  const wrap = node("div", "overview");
  const notScored = data.syntax_error || data.score === null;
  const health = data.syntax_error ? "Not ready" : healthOf(data.score);

  const scoreCard = node("div", `viz-card score-card ${HEALTH_CLASS[health] || "muted"}`);
  scoreCard.append(
    node("div", "score-value", notScored ? "—" : String(data.score)),
    node("div", "score-label", "Review score"),
    node("span", `health ${HEALTH_CLASS[health] || "muted"}`, health),
    node("p", "viz-sub", data.syntax_error ? "Not scored until the code parses." : "Suggestions do not lower the score.")
  );
  scoreCard.dataset.tip = "Score = 100 × e^(−penalty/100); penalty 25 per critical, 10 high, 5 medium, 2 low. Suggestions are not counted.";

  const byType = { errors: 0, security: 0, runtime: 0, suggestions: 0 };
  data.findings.forEach((f) => (byType[sectionOf(f)] += 1));
  const typeCard = Charts.card("Findings by type");
  if (data.findings.length) {
    typeCard.append(Charts.donut(
      FINDING_SECTIONS.map((sec) => ({ label: sec.title, value: byType[sec.key], color: TYPE_COLORS[sec.key] })),
      { centerLabel: data.findings.length === 1 ? "finding" : "findings" }
    ));
  } else {
    typeCard.append(node("p", "viz-empty", "No findings."));
  }

  const counts = countExcludingSuggestions(data.findings);
  const sevCard = Charts.card("Severity", "Errors, security issues and runtime risks");
  sevCard.append(Charts.hbars(
    ["critical", "high", "medium", "low"].map((k) => ({
      label: k.charAt(0).toUpperCase() + k.slice(1), value: counts[k], color: SEVERITY_COLORS[k],
    })),
    { max: Math.max(1, ...Object.values(counts)), labelWidth: "64px" }
  ));

  wrap.append(scoreCard, typeCard, sevCard);
  return wrap;
}

// beforeText is set only for the corrected-code review.
function renderReview(data, beforeText, code = "") {
  const isCorrected = beforeText !== null;
  const heading = node("div", "review-heading");
  heading.append(node("h3", "", isCorrected ? "Corrected code review" : "AI review"));
  if (data.findings.length) heading.append(expandToggle());
  const parts = [heading];

  if (isCorrected) {
    const scoreRow = node("div", "score-row");
    const box = node("div", "score-box");
    box.append(node("div", "score-value", data.score === null ? "—" : String(data.score)), node("div", "score-label", "Score after fix"));
    scoreRow.append(box, node("p", "muted", `Before fix: ${beforeText}`));
    parts.push(scoreRow);
  } else {
    parts.push(reviewOverview(data));
  }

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
    showSuggestions(data);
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
  el.evaluation.hidden = name !== "evaluation";
  if (name === "summary") refreshSummary();
  if (name === "evaluation") loadEvaluation();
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
  wrap.append(top, node("p", "summary-overview", s.overview));

  const charts = node("div", "viz-grid");
  const owaspCard = Charts.card("Security findings by OWASP category");
  owaspCard.append(Charts.hbars(
    (s.owasp_breakdown || []).map((o) => ({ label: owaspShort(o.category), value: o.count,
      tip: `${o.category}: ${o.count} finding${o.count === 1 ? "" : "s"}` })),
    { empty: "No security findings." }
  ));
  const phaseCard = Charts.card("Fixes by remediation phase");
  phaseCard.append(Charts.hbars(
    (s.phases || []).map((p) => ({ label: p.title.replace(/^Phase (\d): /, "$1 · "), value: p.count,
      tip: `${p.title} (target: ${p.timeframe}): ${p.count}` })),
    { empty: "Nothing to fix.", color: "var(--series-7)" }
  ));
  charts.append(owaspCard, phaseCard);
  wrap.append(charts);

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

async function getJson(path) {
  const r = await fetch(API + path);
  const data = await r.json().catch(() => ({}));
  return { ok: r.ok, data };
}


// ---------- Evaluation tab ----------

let evalPoll = null;

async function loadEvaluation() {
  el.evaluation.replaceChildren(node("p", "muted", "Loading the latest evaluation..."));
  try {
    const status = await getJson("/api/evaluation/status");
    if (status.ok && status.data.running) {
      showEvaluationProgress(status.data);
      pollEvaluation();
      return;
    }
    const { ok, data } = await getJson("/api/evaluation/latest");
    if (!ok) {
      const box = node("div", "block");
      box.append(node("h3", "", "No evaluation results yet"),
        node("p", "muted", "The evaluation reviews the 7 labelled samples with every agent, checks the fixes and the PDF report, and compares the results with the labels. It takes about 15 to 20 minutes and uses your AI quota."),
        runEvaluationButton("Run evaluation"));
      if (status.ok && status.data.error) box.append(node("p", "msg error", `The last run failed: ${status.data.error}`));
      el.evaluation.replaceChildren(box);
      return;
    }
    renderEvaluation(data);
  } catch (error) {
    el.evaluation.replaceChildren(node("p", "msg error", "Cannot reach the backend."));
  }
}

function runEvaluationButton(label) {
  const button = node("button", "primary eval-run", label);
  button.type = "button";
  button.addEventListener("click", startEvaluation);
  return button;
}

async function startEvaluation(event) {
  const button = event.currentTarget;
  button.disabled = true;
  button.textContent = "Starting...";
  try {
    const { ok, data } = await postJson("/api/evaluation/run", { delay: 30 });
    if (!ok) {
      button.disabled = false;
      button.textContent = "Run evaluation";
      button.after(node("p", "msg error", data.detail || "The evaluation could not be started."));
      return;
    }
    showEvaluationProgress(data);
    pollEvaluation();
  } catch (error) {
    button.disabled = false;
    button.textContent = "Run evaluation";
    button.after(node("p", "msg error", "Cannot reach the backend."));
  }
}

function showEvaluationProgress(st) {
  const box = node("div", "block");
  const total = st.total || 7;
  const done = Math.min(st.done || 0, total);
  const share = Math.round((100 * done) / total);
  box.append(node("h3", "", "Evaluation running"));
  box.append(node("p", "muted", st.current
    ? `Sample ${done + 1} of ${total}: ${st.current}`
    : done >= total ? "Saving the results..." : "Preparing the samples..."));
  const track = node("div", "eval-progress");
  const bar = node("div", "eval-progress-bar");
  bar.style.width = `${Math.max(3, share)}%`;
  track.append(bar);
  track.setAttribute("role", "progressbar");
  track.setAttribute("aria-valuenow", String(share));
  track.setAttribute("aria-valuemin", "0");
  track.setAttribute("aria-valuemax", "100");
  box.append(track, node("p", "muted small-note",
    `${done} of ${total} samples done. It pauses between steps so the AI quota is not used up. You can keep using the portal; the results appear here when the run finishes.`));
  el.evaluation.replaceChildren(box);
}

function pollEvaluation() {
  clearTimeout(evalPoll);
  evalPoll = setTimeout(async () => {
    try {
      const { ok, data } = await getJson("/api/evaluation/status");
      if (ok && data.running) {
        if (!el.evaluation.hidden) showEvaluationProgress(data);
        pollEvaluation();
        return;
      }
      loadEvaluation(); // finished: show the new results (or the error)
    } catch (error) {
      pollEvaluation(); // the server may be restarting; try again
    }
  }, 5000);
}

function renderEvaluation(ev) {
  const s = ev.summary || {};
  const wrap = node("div", "block");
  const when = ev.run ? new Date(ev.run).toLocaleString() : ev.file;
  const head = node("div", "eval-head");
  const again = runEvaluationButton("Run again");
  again.className = "secondary eval-run";
  head.append(node("p", "viz-sub", `Latest run: ${when} · ${ev.samples.length} samples`), again);
  wrap.append(head);
  wrap.append(Charts.tiles([
    { value: Charts.pct(s.fix_verified), label: "Corrected code verified" },
    { value: Charts.pct(s.security_resolved_after_fix), label: "Vulnerabilities gone after fix" },
    { value: Charts.pct(s.report_completeness), label: "PDF report completeness" },
    { value: String(s.false_alarms_on_clean_code ?? "–"), label: "False alarms on clean code" },
  ]));

  const grid = node("div", "viz-grid");
  const series = [{ name: "Precision", color: "var(--series-1)" }, { name: "Recall", color: "var(--series-2)" }, { name: "F1", color: "var(--series-3)" }];
  const accCard = Charts.card("Agent detection accuracy", "Against the labelled issues");
  accCard.append(Charts.legend(series.map((x) => ({ label: x.name, color: x.color }))), Charts.grouped(
    [["Security Agent", s.security], ["Code Analysis Agent", s.quality]].map(([label, m]) => ({
      label, values: [m?.precision ?? null, m?.recall ?? null, m?.f1 ?? null] })),
    series
  ));
  const sevCard = Charts.card("Severity and OWASP agreement", "Security findings that matched a label");
  sevCard.append(Charts.hbars([
    { label: "Exact severity", value: s.severity_exact ?? 0 },
    { label: "Within one level", value: s.severity_within_one ?? 0 },
    { label: "OWASP category", value: s.owasp_correct ?? 0 },
    { label: "Assistant: expected fix", value: s.assistant_mentions_expected ?? 0 },
  ], { max: 1, format: Charts.pct }));
  grid.append(accCard, sevCard);

  const scoreCard = Charts.card("Review score before and after the fix");
  const scoreSeries = [{ name: "Before", color: "var(--viz-muted)" }, { name: "After", color: "var(--series-1)" }];
  scoreCard.append(Charts.legend(scoreSeries.map((x) => ({ label: x.name, color: x.color }))), Charts.grouped(
    ev.samples.filter((x) => x.score_before !== null).map((x) => ({
      label: `${x.sample} (${x.complexity})`, values: [x.score_before, x.score_after ?? null] })),
    scoreSeries, { max: 100, format: (v) => (v === null || v === undefined ? "–" : String(v)) }
  ));
  const detCard = Charts.card("Labelled issues found per sample");
  detCard.append(Charts.legend([{ label: "Found", color: "var(--series-1)" }, { label: "Missed", color: "var(--viz-muted)" }]),
    Charts.stacked(ev.samples.filter((x) => x.labels).map((x) => ({
      label: x.sample, parts: [{ name: "Found", value: x.found, color: "var(--series-1)" }, { name: "Missed", value: x.missed, color: "var(--viz-muted)" }] }))));
  grid.append(scoreCard, detCard);
  wrap.append(grid);
  el.evaluation.replaceChildren(wrap);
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
  // Show the start of a new answer, so a long answer is read from the top.
  el.chat.scrollTo({ top: msg.offsetTop - el.chat.offsetTop - 4, behavior: "smooth" });
  return msg;
}

// Inline Markdown: **bold** and `code`, built as DOM nodes (never innerHTML).
function inlineMarkdown(text) {
  const frag = document.createDocumentFragment();
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) frag.append(document.createTextNode(text.slice(last, m.index)));
    const t = m[0];
    frag.append(t.startsWith("**") ? node("strong", "", t.slice(2, -2)) : node("code", "inline-code", t.slice(1, -1)));
    last = m.index + t.length;
  }
  if (last < text.length) frag.append(document.createTextNode(text.slice(last)));
  return frag;
}

// A small, safe Markdown renderer for assistant answers:
// paragraphs, bold labels, bullet and numbered lists, and fenced code blocks.
function renderMarkdown(text) {
  const out = node("div", "md");
  const lines = String(text || "").replace(/\r/g, "").split("\n");
  let list = null, para = [];
  const flushPara = () => {
    if (para.length) { const p = node("p", ""); p.append(inlineMarkdown(para.join(" "))); out.append(p); para = []; }
  };
  const closeList = () => { list = null; };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const fence = line.match(/^\s*```(\w*)/);
    if (fence) {
      flushPara(); closeList();
      const body = [];
      for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) body.push(lines[i]);
      out.append(codeBlock(body.join("\n"), fence[1]));
      continue;
    }
    const bullet = line.match(/^\s*[-*•]\s+(.*)/);
    const number = line.match(/^\s*(\d+)[.)]\s+(.*)/);
    const label = line.match(/^\s*\*\*([^*]+)\*\*:?\s*$/) || line.match(/^\s*#{1,4}\s+(.*)/);
    if (label) { flushPara(); closeList(); out.append(node("div", "md-label", label[1].replace(/:$/, ""))); continue; }
    if (bullet || number) {
      flushPara();
      const tag = bullet ? "ul" : "ol";
      if (!list || list.tagName.toLowerCase() !== tag) { list = node(tag, "md-list"); out.append(list); }
      const li = node("li", "");
      li.append(inlineMarkdown(bullet ? bullet[1] : number[2]));
      list.append(li);
      continue;
    }
    if (!line.trim()) { flushPara(); closeList(); continue; }
    closeList();
    para.push(line.trim());
  }
  flushPara();
  return out;
}

function codeBlock(code, language) {
  const box = node("div", "md-code");
  const head = node("div", "md-code-head");
  const copy = node("button", "md-copy", "Copy");
  copy.type = "button";
  copy.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(code); copy.textContent = "Copied"; } catch (e) { copy.textContent = "Copy failed"; }
    setTimeout(() => (copy.textContent = "Copy"), 1500);
  });
  head.append(node("span", "", language || "code"), copy);
  box.append(head, node("pre", "", code));
  return box;
}

function assistantContent(data) {
  const parts = [renderMarkdown(data.answer || "No answer was found.")];
  if (data.note) parts.push(node("p", "muted small-note", data.note));
  return parts;
}

// Suggested questions, built from the review, shown as buttons under the chat.
function showSuggestions(report) {
  const findings = report.findings || [];
  const questions = [];
  const top = findings.find((f) => sectionOf(f) !== "suggestions") || findings[0];
  if (top) questions.push(`How do I fix "${top.title}"${top.line ? ` on line ${top.line}` : ""}?`);
  const sec = findings.find((f) => sectionOf(f) === "security");
  if (sec && sec !== top) questions.push(`Why is the ${sec.category} on line ${sec.line || "?"} dangerous?`);
  questions.push(findings.some((f) => sectionOf(f) === "security") ? "Is this code safe to deploy?" : "What should I improve first?");
  if (report.fix && report.fix.corrected_code) questions.push("Explain the main changes in the corrected code.");
  el.suggestions.replaceChildren(...questions.slice(0, 4).map((q) => {
    const b = node("button", "chip", q);
    b.type = "button";
    b.addEventListener("click", () => { el.question.value = q; el.chatForm.requestSubmit(); });
    return b;
  }));
  el.suggestions.hidden = questions.length === 0;
}

async function onAsk(event) {
  event.preventDefault();
  const question = el.question.value.trim();
  if (question.length < 3) return;
  el.question.value = "";
  el.ask.disabled = true;
  el.chat.querySelector(".chat-hint")?.remove();
  appendChat("user", node("p", "", question));
  const pending = appendChat("bot", node("p", "muted typing", "Thinking"));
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
