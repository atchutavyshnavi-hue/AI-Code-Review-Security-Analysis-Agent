const API = "http://127.0.0.1:8000";

const form = document.getElementById("composer");
const fileInput = document.getElementById("file");
const codeBox = document.getElementById("code");
const languageSelect = document.getElementById("language");
const result = document.getElementById("result");
const sendButton = form.querySelector("button[type='submit']");
const menuToggle = document.getElementById("menu-toggle");
const appLayout = document.querySelector(".app");

let selectedFile = null;
let pending = null; // the "Checking..." bubble while a request runs

// ---------- chat bubbles ----------

function clearWelcome() {
  const welcome = result.querySelector("h1");
  if (welcome) welcome.remove();
}

function addBubble(role, ...nodes) {
  clearWelcome();
  const bubble = document.createElement("div");
  bubble.className = `bubble ${role}`;
  bubble.append(...nodes);
  result.appendChild(bubble);
  bubble.scrollIntoView({ behavior: "smooth", block: "end" });
  return bubble;
}

function clearPending() {
  if (pending) {
    pending.remove();
    pending = null;
  }
}

function textLine(text, kind = "") {
  const p = document.createElement("p");
  p.className = kind;
  p.textContent = text; // textContent keeps user text from being read as HTML
  return p;
}

function codeBlock(code) {
  const pre = document.createElement("pre");
  pre.textContent = code;
  return pre;
}

// Show the error line and three lines of code on each side.
function buildSnippet(code, errorLine) {
  const lines = code.split("\n");
  const center = errorLine || 1;
  const pre = document.createElement("pre");
  for (let n = Math.max(1, center - 3); n <= Math.min(lines.length, center + 3); n++) {
    const row = document.createElement("div");
    row.textContent = `${n === center ? ">>" : "  "} ${String(n).padStart(4)} | ${lines[n - 1]}`;
    if (n === center) row.className = "error-line";
    pre.appendChild(row);
  }
  return pre;
}

function showSyntaxError(data, code, note) {
  const err = data.syntax_error;
  const title = document.createElement("h2");
  title.textContent = "Syntax error";
  const info = textLine(`Line ${err.line ?? "?"}, column ${err.column ?? "?"}: ${err.message}`, "warning");
  const nodes = note ? [textLine(note, "info"), title, info] : [title, info];
  addBubble("assistant", ...nodes, buildSnippet(code, err.line));
}

// ---------- AI review ----------

function findingCard(f) {
  const box = document.createElement("div");
  box.className = `finding ${f.severity}`;
  const owasp = f.owasp ? ` · ${f.owasp}` : "";
  const head = textLine(`${f.severity.toUpperCase()} · ${f.category}${owasp} · line ${f.line ?? "?"}`, "finding-head");
  const title = document.createElement("strong");
  title.textContent = f.title;
  box.append(head, title, textLine(f.explanation), textLine(`Fix: ${f.suggestion}`));
  return box;
}

function scoreLine(score) {
  return score === null
    ? textLine("Score unavailable: the analysis did not finish.", "warning")
    : textLine(`Review score: ${score} / 100 (estimate based on the findings)`, "info");
}

function fixSection(fix, language, scoreText) {
  const wrap = document.createElement("div");
  const heading = document.createElement("h3");
  heading.textContent = "Corrected code";
  const status = fix.verified
    ? textLine("Checked: the corrected code has no syntax errors.", "success")
    : textLine(`Warning: the corrected code has a syntax error: ${fix.verify_message}`, "warning");
  wrap.append(heading, status);
  if (fix.changes && fix.changes.length) {
    const list = document.createElement("ul");
    for (const change of fix.changes) {
      const item = document.createElement("li");
      item.textContent = change;
      list.appendChild(item);
    }
    wrap.appendChild(list);
  }
  wrap.appendChild(codeBlock(fix.corrected_code));

  const button = document.createElement("button");
  button.className = "check-fixed";
  button.textContent = "Review corrected code";
  button.disabled = !fix.verified;
  button.addEventListener("click", () => {
    button.disabled = true;
    reviewCode(fix.corrected_code, language, false, "Corrected code review", scoreText);
  });
  wrap.appendChild(button);
  return wrap;
}
// function showReview(data, title = "AI review") {
//   const nodes = [];
//   const heading = document.createElement("h2");
//   heading.textContent = title;
//   nodes.push(heading);

//   // Code that does not parse cannot be scored until it is fixed.
//   if (data.syntax_error) {
//     nodes.push(textLine("The code does not parse yet, so no score is given. The corrected code below fixes the syntax.", "warning"));
//   } else {
//     nodes.push(scoreLine(data.score));
//   }

//   const c = data.counts;
//   nodes.push(textLine(`Critical ${c.critical} · High ${c.high} · Medium ${c.medium} · Low ${c.low}`, "info"));
//   if (data.findings.length === 0 && Object.keys(data.errors || {}).length === 0) {
//     nodes.push(textLine("No issues found.", "success"));
//   } else if (data.findings.length === 0) {
//     nodes.push(textLine("The review did not finish, so no findings are available. See the messages below.", "warning"));
//   }
//   for (const f of data.findings) nodes.push(findingCard(f));

//   for (const [step, message] of Object.entries(data.errors || {})) {
//     nodes.push(textLine(`${step} step: ${message}`, "warning"));
//   }
//   if (data.fix) nodes.push(fixSection(data.fix, data.language));
//   addBubble("assistant", ...nodes);
// }

async function reviewCode(code, language, withFix = true, title = "AI review", beforeText = null) {
  pending = addBubble("assistant", textLine("Reviewing with AI...", "info"));
  try {
    const response = await fetch(`${API}/api/reviews`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, language, with_fix: withFix }),
    });
    const data = await response.json();
    clearPending();
    if (!response.ok) {
      addBubble("assistant", textLine(data.detail || "The AI review failed.", "warning"));
      return;
    }
    showReview(data, title, beforeText);
  } catch (error) {
    clearPending();
    addBubble("assistant", textLine("Cannot reach the AI review. Is the backend running?", "warning"));
  }
}
// function showReview(data, title = "AI review", beforeText = null) {
//   const nodes = [];
//   const heading = document.createElement("h2");
//   heading.textContent = title;
//   nodes.push(heading);

//   const scoreText = data.syntax_error
//     ? "not scored (it did not parse)"
//     : data.score === null
//       ? "unavailable (the analysis did not finish)"
//       : `${data.score} / 100`;

//   if (beforeText) {
//     // This is the corrected code: show the score before and after the fix.
//     nodes.push(textLine(`Score before fix: ${beforeText} · Score after fix: ${scoreText}`, "info"));
//   } else if (data.syntax_error) {
//     nodes.push(textLine("The code does not parse yet, so no score is given. The corrected code below fixes the syntax.", "warning"));
//   } else {
//     nodes.push(scoreLine(data.score));
//   }

//   const c = data.counts;
//   nodes.push(textLine(`Critical ${c.critical} · High ${c.high} · Medium ${c.medium} · Low ${c.low}`, "info"));
//   if (data.findings.length === 0 && Object.keys(data.errors || {}).length === 0) {
//     nodes.push(textLine("No issues found.", "success"));
//   } else if (data.findings.length === 0) {
//     nodes.push(textLine("The review did not finish, so no findings are available. See the messages below.", "warning"));
//   }
//   for (const f of data.findings) nodes.push(findingCard(f));

//   for (const [step, message] of Object.entries(data.errors || {})) {
//     nodes.push(textLine(`${step} step: ${message}`, "warning"));
//   }
//   if (data.fix) nodes.push(fixSection(data.fix, data.language));
//   addBubble("assistant", ...nodes);

//   // Check the corrected code automatically, so the portal can compare the two scores.
//   // The corrected review has no fix of its own, so this does not loop.
//   if (data.fix && data.fix.verified) {
//     reviewCode(data.fix.corrected_code, data.language, false, "Corrected code review", scoreText);
//   }
// }
const FINDING_SECTIONS = [
  { key: "errors", title: "Errors (the code will not run)", hint: "Found by the parser or compiler." },
  { key: "security", title: "Security", hint: "Found by the Security agent (OWASP categories)." },
  { key: "runtime", title: "Runtime risks", hint: "The code runs, but can fail on some inputs, such as a negative size or text typed where a number is expected." },
  { key: "suggestions", title: "Suggestions", hint: "Style, naming and design. These do not stop the code from running." },
];

// Decide which section a finding belongs to.
function sectionOf(f) {
  if (f.agent === "syntax" || f.agent === "compile") return "errors";
  if (f.agent === "security") return "security";
  if (f.category === "Error Handling") return "runtime";
  return "suggestions";
}

function findingSection(title, hint, findings) {
  const wrap = document.createElement("div");
  wrap.className = "finding-section";
  const heading = document.createElement("h3");
  heading.textContent = `${title} (${findings.length})`;
  wrap.append(heading, textLine(hint, "info"));
  for (const f of findings) wrap.appendChild(findingCard(f));
  return wrap;
}

function showReview(data, title = "AI review", beforeText = null) {
  const nodes = [];
  const heading = document.createElement("h2");
  heading.textContent = title;
  nodes.push(heading);

  const scoreText = data.syntax_error
    ? "not scored (it did not parse)"
    : data.score === null
      ? "unavailable (the analysis did not finish)"
      : `${data.score} / 100`;

  // beforeText is set only for the corrected-code review.
  const isCorrected = beforeText !== null;

  if (isCorrected) {
    nodes.push(textLine(`Score before fix: ${beforeText} · Score after fix: ${scoreText}`, "info"));
  } else if (data.syntax_error) {
    nodes.push(textLine("The code does not parse yet, so no score is given. The corrected code below fixes the syntax.", "warning"));
  } else {
    nodes.push(scoreLine(data.score));
  }

  // The severity counts are shown only for the original review.
  if (!isCorrected) {
    const c = data.counts;
    nodes.push(textLine(`Critical ${c.critical} · High ${c.high} · Medium ${c.medium} · Low ${c.low}`, "info"));
  }

  if (data.findings.length === 0 && Object.keys(data.errors || {}).length === 0) {
    nodes.push(textLine("No issues found.", "success"));
  } else if (data.findings.length === 0) {
    nodes.push(textLine("The review did not finish, so no findings are available. See the messages below.", "warning"));
  }

  // Group the findings into sections. Empty sections are not shown.
  // The corrected-code review shows only errors and security findings.
  const hiddenInCorrected = ["runtime", "suggestions"];
  for (const section of FINDING_SECTIONS) {
    if (isCorrected && hiddenInCorrected.includes(section.key)) continue;
    const items = data.findings.filter((f) => sectionOf(f) === section.key);
    if (items.length) nodes.push(findingSection(section.title, section.hint, items));
  }

  for (const [step, message] of Object.entries(data.errors || {})) {
    nodes.push(textLine(`${step} step: ${message}`, "warning"));
  }
  if (data.fix) nodes.push(fixSection(data.fix, data.language, scoreText));
  addBubble("assistant", ...nodes);
}
// ---------- syntax check ----------

async function detectLanguage(code) {
  const response = await fetch(`${API}/api/detect`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
  });
  return response.json(); // { language, confidence, note }
}

async function runCheck() {
  let code;
  let language;
  let response;
  let detection = null;

  if (selectedFile) {
    const file = selectedFile;
    code = await file.text();
    language = file.name.toLowerCase().endsWith(".py") ? "python" : "java";
    addBubble("user", textLine(`Uploaded ${file.name}`), codeBlock(code));
    selectedFile = null;
    fileInput.value = "";
    codeBox.placeholder = "Enter code or upload a file";
    pending = addBubble("assistant", textLine("Checking...", "info"));

    const body = new FormData();
    body.append("file", file); // the backend picks the language from the file name
    response = await fetch(`${API}/api/submissions/upload`, { method: "POST", body });
  } else {
    code = codeBox.value;
    if (!code.trim()) {
      addBubble("assistant", textLine("Paste some code or upload a file first.", "warning"));
      return;
    }
    codeBox.value = "";
    addBubble("user", codeBlock(code));
    pending = addBubble("assistant", textLine("Checking...", "info"));

    language = languageSelect.value;
    if (language === "auto") {
      detection = await detectLanguage(code);
      if (!detection.language) {
        clearPending();
        addBubble("assistant", textLine(`${detection.note} Choose Python or Java in the dropdown.`, "warning"));
        return;
      }
      language = detection.language;
    }
    response = await fetch(`${API}/api/submissions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language, code }),
    });
  }

  clearPending();
  const data = await response.json();
  const note = detection ? `Detected ${detection.language} (${detection.confidence} confidence).` : "";

  if (response.status === 422) {
    // Show where the syntax error is, then still ask the backend for the corrected code.
    showSyntaxError(data, code, note);
    await reviewCode(code, language);
    return;
  }
  if (!response.ok) {
    addBubble("assistant", textLine(data.detail || "Something went wrong.", "warning"));
    return;
  }

  const success = `${note ? note + " " : ""}No syntax errors found in your ${data.language} code.`;
  addBubble("assistant", textLine(success, "success"));
  await reviewCode(code, data.language); // the syntax check passed, so run the AI review
}

// ---------- events ----------

fileInput.addEventListener("change", () => {
  selectedFile = fileInput.files[0] || null;
  codeBox.placeholder = selectedFile ? `Ready to check ${selectedFile.name}` : "Enter code or upload a file";
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  sendButton.disabled = true;
  try {
    await runCheck();
  } catch (error) {
    clearPending();
    addBubble("assistant", textLine("Cannot reach the backend. Is it running at http://127.0.0.1:8000?", "warning"));
  } finally {
    sendButton.disabled = false;
  }
});

// Hamburger button: show or hide the sidebar.
menuToggle.addEventListener("click", () => {
  const closed = appLayout.classList.toggle("sidebar-closed");
  menuToggle.setAttribute("aria-expanded", String(!closed));
});

// On phones, start with the sidebar closed.
if (window.matchMedia("(max-width: 700px)").matches) {
  appLayout.classList.add("sidebar-closed");
  menuToggle.setAttribute("aria-expanded", "false");
}