"""Pipeline stages: one subclass per stage, all overriding run()."""

import csv, io, re, secrets
from werkzeug.security import generate_password_hash


class PipelineError(Exception):
    """Input cannot be processed at all."""


class InvalidRowError(PipelineError):
    """A single row is rejected."""


class Stage:
    def __init__(self):
        self.errors = []

    def run(self, data):
        raise NotImplementedError


class Acquire(Stage):
    def run(self, text):
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or not {"name", "email"} <= set(reader.fieldnames):
            raise PipelineError("CSV needs 'name' and 'email' columns")
        return list(reader)


class Validate(Stage):
    def check(self, row):
        if not (row.get("name") or "").strip():
            raise InvalidRowError("missing name")
        if not re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+", (row.get("email") or "").strip()
        ):
            raise InvalidRowError("invalid email")

    def run(self, rows):
        good = []
        for number, row in enumerate(rows, start=2):
            try:
                self.check(row)
            except InvalidRowError as exc:
                self.errors.append(f"line {number}: {exc}")
                continue
            good.append(row)
        return good


class Clean(Stage):
    def run(self, rows):
        seen, result = set(), []
        for row in rows:
            email = row["email"].strip().lower()
            if email not in seen:
                seen.add(email)
                result.append(
                    {
                        "name": " ".join(row["name"].split()).title(),
                        "email": email,
                        "college": (row.get("organization") or "").strip(),
                        "student_id": (row.get("student_id") or "").strip(),
                    }
                )
        return result


class Process(Stage):
    def run(self, rows):
        return [
            {**r, "code": f"CERT-2026-{secrets.token_hex(3).upper()}"} for r in rows
        ]


class Store(Stage):
    def __init__(self, con, seminar_id):
        super().__init__()
        self.con, self.seminar_id = con, seminar_id

    def run(self, rows):
        saved = []
        for r in rows:
            self.con.execute(
                "INSERT OR IGNORE INTO users(name,email,password,role,college,student_id) VALUES(?,?,?,'participant',?,?)",
                (
                    r["name"],
                    r["email"],
                    generate_password_hash(
                        secrets.token_hex(16), method="pbkdf2:sha256:1000"
                    ),
                    r.get("college", ""),
                    r.get("student_id", ""),
                ),
            )
            user = self.con.execute(
                "SELECT id FROM users WHERE email=?", (r["email"],)
            ).fetchone()
            cur = self.con.execute(
                "INSERT OR IGNORE INTO certificates(code,user_id,seminar_id) VALUES(?,?,?)",
                (r["code"], user["id"], self.seminar_id),
            )
            if cur.rowcount:
                saved.append(r)
        return saved
