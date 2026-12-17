"""Short-lived password setup tokens."""

import hashlib
import secrets
import time

TOKEN_LIFETIME = 24 * 60 * 60
REQUEST_COOLDOWN = 60


def allow_password_setup_email(con, user_id):
    now = int(time.time())
    con.execute("BEGIN IMMEDIATE")
    row = con.execute(
        "SELECT last_sent_at FROM password_setup_limits WHERE user_id=?",
        (user_id,),
    ).fetchone()
    if row and now - row["last_sent_at"] < REQUEST_COOLDOWN:
        con.rollback()
        return False
    con.execute(
        """INSERT INTO password_setup_limits(user_id,last_sent_at) VALUES(?,?)
        ON CONFLICT(user_id) DO UPDATE SET last_sent_at=excluded.last_sent_at""",
        (user_id, now),
    )
    con.commit()
    return True


def issue_password_setup_token(con, user_id):
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    con.execute("DELETE FROM password_setup_tokens WHERE user_id=?", (user_id,))
    con.execute(
        "INSERT INTO password_setup_tokens(token_hash,user_id,expires_at) VALUES(?,?,?)",
        (token_hash, user_id, int(time.time()) + TOKEN_LIFETIME),
    )
    con.commit()
    return token


def find_password_setup_user(con, token):
    if not token or len(token) > 128:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    row = con.execute(
        """SELECT t.user_id FROM password_setup_tokens t
        JOIN users u ON u.id=t.user_id
        WHERE t.token_hash=? AND t.expires_at>?
        AND u.role IN ('participant','organization') AND u.active=1""",
        (token_hash, int(time.time())),
    ).fetchone()
    return row["user_id"] if row else None


def consume_password_setup_token(con, token, password_hash):
    if not token or len(token) > 128:
        return False
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    con.execute("BEGIN IMMEDIATE")
    row = con.execute(
        """SELECT t.user_id FROM password_setup_tokens t
        JOIN users u ON u.id=t.user_id
        WHERE t.token_hash=? AND t.expires_at>?
        AND u.role IN ('participant','organization') AND u.active=1""",
        (token_hash, int(time.time())),
    ).fetchone()
    if not row:
        con.rollback()
        return False
    con.execute(
        "UPDATE users SET password=? WHERE id=?",
        (password_hash, row["user_id"]),
    )
    con.execute(
        "DELETE FROM password_setup_tokens WHERE user_id=?", (row["user_id"],)
    )
    con.commit()
    return True
