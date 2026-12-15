"""SQLite helpers."""

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
 password TEXT NOT NULL, role TEXT NOT NULL,
 college TEXT DEFAULT '', created TEXT DEFAULT CURRENT_DATE, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS signatory_signatures(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
 signature_png BLOB NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS password_setup_tokens(
 token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS password_setup_limits(
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, last_sent_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS seminars(id INTEGER PRIMARY KEY, title TEXT NOT NULL, date TEXT NOT NULL, hours REAL DEFAULT 4,
 template TEXT DEFAULT 'for actively participating in {event_title}, held on {event_date}',
 signatory1_name TEXT NOT NULL DEFAULT '', signatory1_title TEXT NOT NULL DEFAULT '',
 signatory2_name TEXT NOT NULL DEFAULT '', signatory2_title TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS deliveries(id INTEGER PRIMARY KEY, certificate_id INTEGER UNIQUE REFERENCES certificates(id) ON DELETE CASCADE,
 status TEXT, reason TEXT, sent_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS certificates(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL,
 user_id INTEGER REFERENCES users(id), seminar_id INTEGER REFERENCES seminars(id) ON DELETE CASCADE,
 UNIQUE(user_id, seminar_id));
CREATE TABLE IF NOT EXISTS pipeline_runs(id INTEGER PRIMARY KEY, stage TEXT, records_in INTEGER,
 records_out INTEGER, errors TEXT, seconds REAL, status TEXT, ran_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    user_columns = {row["name"] for row in con.execute("PRAGMA table_info(users)")}
    if "student_id" in user_columns:
        con.execute("ALTER TABLE users DROP COLUMN student_id")
    if "active" not in user_columns:
        con.execute("ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
    if "signature_png" in user_columns:
        con.execute("ALTER TABLE users DROP COLUMN signature_png")
    columns = {row["name"] for row in con.execute("PRAGMA table_info(seminars)")}
    for column in (
        "signatory1_name",
        "signatory1_title",
        "signatory2_name",
        "signatory2_title",
    ):
        if column not in columns:
            con.execute(
                f"ALTER TABLE seminars ADD COLUMN {column} TEXT NOT NULL DEFAULT ''"
            )
    con.commit()
    return con
