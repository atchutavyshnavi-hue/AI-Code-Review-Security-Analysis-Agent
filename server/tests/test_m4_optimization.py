"""Milestone 4: severity consistency, OWASP context, retrieval expansion and remediation checks."""

from app.agents import orchestrator
from app.agents.remediation_agent import find_empty_handlers
from app.agents.review import Finding
from app.agents.severity import calibrate, calibrate_findings, normalise_owasp
from app.rag.context import security_context, topics_for
from app.rag.retriever import expand_query


def make(agent, category, title, severity, line=1, owasp=None):
    return Finding(id="X", agent=agent, category=category, line=line, severity=severity,
                   title=title, explanation="", suggestion="", owasp=owasp)


def test_same_vulnerability_always_gets_the_same_severity():
    a = calibrate(make("security", "SQL Injection", "Query built with string concatenation", "medium"))
    b = calibrate(make("security", "Injection", "SQL injection in login", "high"))
    assert a.severity == b.severity == "critical"
    assert a.owasp == "A05:2025 Injection"


def test_hardcoded_secret_is_high_with_owasp_category():
    f = calibrate(make("security", "Hardcoded Secret", "API key in source", "critical"))
    assert f.severity == "high"
    assert f.owasp.startswith("A04:2025")


def test_unknown_security_finding_keeps_its_severity_and_owasp_is_normalised():
    f = calibrate(make("security", "Other", "Something unusual", "low", owasp="A5"))
    assert f.severity == "low"
    assert f.owasp == "A05:2025 Injection"
    assert normalise_owasp("A01:2021 Broken Access Control") == "A01:2025 Broken Access Control"


def test_quality_severity_is_capped_by_category():
    assert calibrate(make("quality", "Naming", "Unclear name x", "high")).severity == "low"
    assert calibrate(make("quality", "Complexity", "Deep nesting", "critical")).severity == "medium"
    assert calibrate(make("quality", "Error Handling", "Bare except", "critical")).severity == "high"
    assert calibrate(make("quality", "Error Handling", "Bare except", "low")).severity == "low"


def test_quality_duplicate_of_security_finding_is_removed():
    findings = [
        make("security", "OS Command Injection", "os.system with user input", "critical", line=8),
        make("quality", "Error Handling", "Unchecked os.system command execution", "medium", line=8),
        make("quality", "Naming", "Unclear name", "low", line=3),
    ]
    kept = calibrate_findings(findings)
    assert [f.agent for f in kept] == ["security", "quality"]
    assert kept[1].line == 3


def test_topics_are_found_from_code_patterns():
    code = 'import os\npassword = "admin123"\ncursor.execute("SELECT * FROM u WHERE n=" + n)\nos.system(cmd)\n'
    topics = topics_for(code)
    assert any("SQL" in t for t in topics)
    assert any("command" in t for t in topics)
    assert any("secrets" in t for t in topics)


class FakeChunk:
    def __init__(self, cid):
        self.chunk_id, self.source, self.section, self.text = cid, "SQL Injection Prevention", "Defense", "Use prepared statements."


class FakeRetriever:
    def search(self, query, k=1):
        return [FakeChunk("cs-sql-001")]


def test_security_context_uses_the_knowledge_base_once_per_chunk():
    text = security_context('cursor.execute("SELECT 1")\nos.system(x)', retriever=FakeRetriever())
    assert text.count("Use prepared statements.") == 1


def test_security_agent_receives_owasp_context(monkeypatch):
    prompts = []

    def fake_llm(prompt):
        prompts.append(prompt)
        return {"findings": []}

    monkeypatch.setattr("app.agents.quality_agent.generate_json", fake_llm)
    monkeypatch.setattr("app.agents.security_agent.generate_json", fake_llm)
    monkeypatch.setattr(orchestrator, "security_context", lambda code: "GUIDANCE-TEXT")
    orchestrator.run_review("x = 1\n", "python", with_fix=False)
    assert any("GUIDANCE-TEXT" in p for p in prompts)
    assert all("Severity rubric" in p for p in prompts)


def test_query_expansion_adds_owasp_vocabulary():
    assert "secrets management" in expand_query("hardcoded password in Java")
    assert "error handling" in expand_query("Do not show stack traces")
    assert expand_query("hello world") == "hello world"


def test_empty_error_handlers_are_detected():
    assert find_empty_handlers("try:\n    f()\nexcept Exception:\n    pass\n", "python")
    assert not find_empty_handlers("try:\n    f()\nexcept ValueError as e:\n    log(e)\n", "python")
    assert find_empty_handlers("try { f(); } catch (Exception e) { }", "java")


def test_minor_runtime_risks_are_moved_or_dropped():
    from app.agents.severity import filter_runtime_risks
    findings = [
        make("quality", "Error Handling", "Missing OSError handling in ping_host", "medium", line=99),
        make("quality", "Error Handling", "Bare except swallows errors", "medium", line=15),
        make("quality", "Error Handling", "Database connection is never closed", "low", line=20),
        make("quality", "Error Handling", "Division by zero on an empty list", "high", line=9),
        make("security", "SQL Injection", "Query built from input", "critical", line=22),
    ]
    kept = filter_runtime_risks(findings)
    titles = {f.title: f.category for f in kept}
    assert "Missing OSError handling in ping_host" not in titles          # "what if" case dropped
    assert titles["Bare except swallows errors"] == "Code Smell"          # now a suggestion
    assert titles["Database connection is never closed"] == "Code Smell"
    assert titles["Division by zero on an empty list"] == "Error Handling"  # real crash risk stays
    assert titles["Query built from input"] == "SQL Injection"
