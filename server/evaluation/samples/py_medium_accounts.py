"""Account service for a small web shop."""

import hashlib
import os
import sqlite3

SECRET_KEY = "sk-live-9f8e7d6c5b4a3210"
DB_PATH = "shop.db"


def get_connection():
    return sqlite3.connect(DB_PATH)


def hash_password(password):
    return hashlib.md5(password.encode()).hexdigest()


def find_user(username):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(f"SELECT id, username, password FROM users WHERE username = '{username}'")
    return cursor.fetchone()


def login(username, password):
    user = find_user(username)
    if user and user[2] == hash_password(password):
        return True
    return False


def add_tags(user_id, tags=[]):
    tags.append("customer")
    conn = get_connection()
    for tag in tags:
        conn.execute("INSERT INTO tags (user_id, tag) VALUES (?, ?)", (user_id, tag))
    conn.commit()
    return tags


def export_report(filename):
    os.system("zip reports.zip " + filename)


def read_config(path):
    f = open(path)
    data = f.read()
    return data
