"""The "Fixed code" lines shown under each finding."""

from app.agents.fix_mapping import attach_fix_snippets, fix_snippet

CODE = """import sqlite3

def save(conn, username, pwd_hash):
    # store the user
    query = f"INSERT INTO users VALUES ('{username}', '{pwd_hash}')"
    conn.execute(query)
    conn.commit()
"""

FIXED = """import sqlite3

def save(conn, username, pwd_hash):
    # store the user
    conn.execute("INSERT INTO users VALUES (?, ?)", (username, pwd_hash))
    conn.commit()
"""


def test_changed_line_maps_to_the_fixed_line_with_context():
    s = fix_snippet(CODE, FIXED, 5)
    assert s["changed"] == [5]
    assert 'VALUES (?, ?)' in s["lines"][s["changed"][0] - s["start"]]
    assert s["start"] == 3 and s["note"] == ""


def test_line_next_to_a_change_uses_that_change():
    s = fix_snippet(CODE, FIXED, 6)  # conn.execute(query) was removed with line 5
    assert s["changed"] == [5]


def test_lines_added_above_shift_the_mapping():
    fixed = "import os\nimport logging\n" + FIXED
    s = fix_snippet(CODE, fixed, 5)
    assert s["changed"] == [7]


def test_unchanged_line_far_from_changes_says_so():
    s = fix_snippet(CODE, FIXED, 1)
    assert s["changed"] == [] and "unchanged" in s["note"]
    assert s["lines"][0] == "import sqlite3"


def test_no_corrected_code_or_no_line_gives_none():
    findings = [{"line": 5}, {"line": None}]
    attach_fix_snippets(findings, CODE, None)
    assert findings[0]["fixed"] is None
    attach_fix_snippets(findings, CODE, {"corrected_code": FIXED})
    assert findings[0]["fixed"]["changed"] == [5] and findings[1]["fixed"] is None


ORIGINAL_CLASS = """class Store:
    def __init__(self, db_path):
        self.conn = sqlite3.connect(db_path)

    def ping(self, host):
        try:
            return run(host)
        except ValueError:
            return None
"""

REWRITTEN_CLASS = """class Store:
    def __init__(self, db_path):
        self._conn = sqlite3.connect(validate(db_path))

    def close(self):
        self._conn.close()

    def register_user(self, username, password):
        pwd_hash = hashpw(password)
        self._conn.execute("INSERT INTO users VALUES (?, ?)", (username, pwd_hash))
        self._conn.commit()

    def ping(self, host):
        try:
            return run(host)
        except (ValueError, OSError):
            return None
"""


def test_large_added_method_is_not_shown_as_the_fix():
    s = fix_snippet(ORIGINAL_CLASS, REWRITTEN_CLASS, 3)
    changed = [s["lines"][n - s["start"]] for n in s["changed"]]
    assert changed == ["        self._conn = sqlite3.connect(validate(db_path))"]


def test_unchanged_line_next_to_a_large_insert_stays_unchanged():
    s = fix_snippet(ORIGINAL_CLASS, REWRITTEN_CLASS, 6)  # "try:" in ping
    shown = "\n".join(s["lines"])
    assert "register_user" not in shown and "try:" in shown
