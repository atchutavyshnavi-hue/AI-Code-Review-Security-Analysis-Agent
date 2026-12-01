# Sample for testing: valid Python syntax, but deliberately insecure.
# Later sprints use it to check that the Security Agent finds the
# SQL injection (line 12) and the hardcoded secret (line 6).
import sqlite3

SECRET_KEY = "sk-test-1234567890"  # hardcoded secret


def login(username, password):
    conn = sqlite3.connect("users.db")
    cursor = conn.cursor()
    query = "SELECT * FROM users WHERE name = '" + username + "' AND password = '" + password + "'"
    cursor.execute(query)  # SQL injection
    return cursor.fetchone() is not None
