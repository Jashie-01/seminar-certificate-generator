"""SQLite helpers."""

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
 password TEXT NOT NULL, role TEXT NOT NULL, student_member_id TEXT NOT NULL DEFAULT '',
 college TEXT DEFAULT '', created TEXT DEFAULT CURRENT_DATE, active INTEGER NOT NULL DEFAULT 1,
 organization_id INTEGER REFERENCES organizations(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS organizations(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
 status TEXT NOT NULL DEFAULT 'unverified',
 contact_name TEXT NOT NULL DEFAULT '', contact_email TEXT NOT NULL DEFAULT '',
 website TEXT NOT NULL DEFAULT '', application TEXT NOT NULL DEFAULT '',
 created TEXT DEFAULT CURRENT_DATE);
CREATE TABLE IF NOT EXISTS password_setup_tokens(
 token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS password_setup_limits(
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, last_sent_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS seminars(id INTEGER PRIMARY KEY, title TEXT NOT NULL, date TEXT NOT NULL, hours REAL DEFAULT 4,
 template TEXT DEFAULT 'for actively participating in {event_title}, held on {event_date}',
 signatory1_name TEXT NOT NULL DEFAULT '', signatory1_title TEXT NOT NULL DEFAULT '',
 signatory2_name TEXT NOT NULL DEFAULT '', signatory2_title TEXT NOT NULL DEFAULT '',
 organization_id INTEGER REFERENCES organizations(id) ON DELETE RESTRICT,
 start_time TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 0,
 completed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS deliveries(id INTEGER PRIMARY KEY, certificate_id INTEGER UNIQUE REFERENCES certificates(id) ON DELETE CASCADE,
 status TEXT, reason TEXT, sent_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS certificates(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL,
 user_id INTEGER REFERENCES users(id), seminar_id INTEGER REFERENCES seminars(id) ON DELETE CASCADE,
 UNIQUE(user_id, seminar_id));
CREATE TABLE IF NOT EXISTS seminar_applications(
 id INTEGER PRIMARY KEY,
 seminar_id INTEGER NOT NULL REFERENCES seminars(id) ON DELETE CASCADE,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 status TEXT NOT NULL DEFAULT 'pending',
 attended INTEGER NOT NULL DEFAULT 0,
 applied_at TEXT DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(seminar_id,user_id));
CREATE TABLE IF NOT EXISTS certificate_requests(
 id INTEGER PRIMARY KEY,
 application_id INTEGER NOT NULL UNIQUE REFERENCES seminar_applications(id) ON DELETE CASCADE,
 status TEXT NOT NULL DEFAULT 'requested'
   CHECK(status IN ('requested','awaiting_organization','approved','sent')),
 certificate_id INTEGER UNIQUE REFERENCES certificates(id) ON DELETE SET NULL,
 requested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 reviewed_at TEXT,
 sent_at TEXT);
CREATE INDEX IF NOT EXISTS idx_certificate_requests_status
 ON certificate_requests(status,requested_at);
CREATE TABLE IF NOT EXISTS pipeline_runs(id INTEGER PRIMARY KEY, stage TEXT, records_in INTEGER,
 records_out INTEGER, errors TEXT, seconds REAL, status TEXT, ran_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    user_columns = {row["name"] for row in con.execute("PRAGMA table_info(users)")}
    if "student_member_id" not in user_columns:
        con.execute(
            "ALTER TABLE users ADD COLUMN student_member_id TEXT NOT NULL DEFAULT ''"
        )
    if "student_id" in user_columns:
        con.execute(
            """UPDATE users SET student_member_id=trim(student_id)
            WHERE trim(coalesce(student_member_id,''))=''
                AND trim(coalesce(student_id,''))<>''"""
        )
        con.execute("ALTER TABLE users DROP COLUMN student_id")
    if "signature_data" in user_columns:
        con.execute("ALTER TABLE users DROP COLUMN signature_data")
    if "active" not in user_columns:
        con.execute("ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
    if "organization_id" not in user_columns:
        con.execute(
            "ALTER TABLE users ADD COLUMN organization_id "
            "INTEGER REFERENCES organizations(id) ON DELETE CASCADE"
        )
    con.execute(
        """CREATE UNIQUE INDEX IF NOT EXISTS idx_organization_user
        ON users(organization_id)
        WHERE role='organization' AND organization_id IS NOT NULL"""
    )
    organization_columns = {
        row["name"] for row in con.execute("PRAGMA table_info(organizations)")
    }
    for column in (
        ("status", "TEXT NOT NULL DEFAULT 'unverified'"),
        ("contact_name", "TEXT NOT NULL DEFAULT ''"),
        ("contact_email", "TEXT NOT NULL DEFAULT ''"),
        ("website", "TEXT NOT NULL DEFAULT ''"),
        ("application", "TEXT NOT NULL DEFAULT ''"),
    ):
        if column[0] not in organization_columns:
            con.execute(f"ALTER TABLE organizations ADD COLUMN {column[0]} {column[1]}")
    columns = {row["name"] for row in con.execute("PRAGMA table_info(seminars)")}
    seminar_column_definitions = {
        "organization_id": "INTEGER REFERENCES organizations(id) ON DELETE RESTRICT",
        "start_time": "TEXT NOT NULL DEFAULT ''",
        "active": "INTEGER NOT NULL DEFAULT 0",
        "completed": "INTEGER NOT NULL DEFAULT 0",
    }
    for column in (
        "signatory1_name",
        "signatory1_title",
        "signatory2_name",
        "signatory2_title",
        "organization_id",
        "start_time",
        "active",
        "completed",
    ):
        if column not in columns:
            definition = seminar_column_definitions.get(
                column, "TEXT NOT NULL DEFAULT ''"
            )
            con.execute(
                f"ALTER TABLE seminars ADD COLUMN {column} {definition}"
            )
    con.commit()
    return con
