"""Pipeline stages: one subclass per stage, all overriding run()."""

import csv, io, re, secrets
from werkzeug.security import generate_password_hash
from models import Certificate, Participant


class PipelineError(Exception):
    """Input cannot be processed at all."""


class InvalidRowError(PipelineError):
    """A single row is rejected."""


class PipelineStage:
    def __init__(self):
        self._errors = []

    @property
    def errors(self):
        return self._errors

    def run(self, _data):
        raise NotImplementedError(
            f"{type(self).__name__} cannot process {type(_data).__name__}; "
            "it must implement the run method."
        )


class Acquire(PipelineStage):
    def run(self, text):
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or not {"name", "email"} <= set(reader.fieldnames):
            raise PipelineError("CSV needs 'name' and 'email' columns")
        return list(reader)


class Validate(PipelineStage):
    def check(self, row):
        if not (row.get("name") or "").strip():
            raise InvalidRowError("missing name")
        if not re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+", (row.get("email") or "").strip()
        ):
            raise InvalidRowError("invalid email")
        student_member_id = (
            row.get("student_member_id")
            or row.get("student_id")
            or row.get("member_id")
            or ""
        )
        if len(str(student_member_id).strip()) > 100:
            raise InvalidRowError("student/member ID is too long")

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


class Clean(PipelineStage):
    def run(self, rows):
        seen, result = set(), []
        for row in rows:
            try:
                participant = Participant(
                    row.get("name"),
                    row.get("email"),
                    row.get("organization") or row.get("college") or "",
                    row.get("student_member_id")
                    or row.get("student_id")
                    or row.get("member_id")
                    or "",
                )
            except (AttributeError, TypeError, ValueError) as exc:
                raise InvalidRowError(f"invalid participant row: {exc}") from exc
            if participant.email_key in seen:
                continue
            seen.add(participant.email_key)
            result.append(participant)
        return result


class Process(PipelineStage):
    def __init__(self, seminar_id, used_codes=None):
        super().__init__()
        self.seminar_id = int(seminar_id)
        self.used_codes = set(used_codes or ())

    def run(self, rows):
        certificates = []
        for participant in rows:
            if not isinstance(participant, Participant):
                raise InvalidRowError("Process requires cleaned participant records.")
            try:
                certificate = Certificate.issue(
                    participant,
                    self.seminar_id,
                    self.used_codes,
                )
            except ValueError as exc:
                raise PipelineError(str(exc)) from exc
            certificates.append(certificate)
        return certificates


class Store(PipelineStage):
    def __init__(self, con, seminar_id):
        super().__init__()
        self.con, self.seminar_id = con, seminar_id

    def run(self, certificates):
        saved = []
        for certificate in certificates:
            if not isinstance(certificate, Certificate):
                raise InvalidRowError("Store requires processed certificate records.")
            record = certificate.to_record()
            if record["seminar_id"] != self.seminar_id:
                raise InvalidRowError("Certificate belongs to a different seminar.")
            participant = record["participant"]
            name, email, college, student_member_id = participant.to_user_values()
            self.con.execute(
                """INSERT OR IGNORE INTO users(
                    name,email,password,role,college,student_member_id
                ) VALUES(?,?,?,'participant',?,?)""",
                (
                    name,
                    email,
                    generate_password_hash(
                        secrets.token_hex(16), method="pbkdf2:sha256:1000"
                    ),
                    college,
                    student_member_id,
                ),
            )
            user = self.con.execute(
                "SELECT id FROM users WHERE email=?", (email,)
            ).fetchone()
            if not user:
                raise PipelineError("Could not find the saved participant.")
            if student_member_id:
                self.con.execute(
                    """UPDATE users SET student_member_id=?
                    WHERE id=? AND role='participant'
                        AND trim(coalesce(student_member_id,''))=''""",
                    (student_member_id, user["id"]),
                )
            cur = self.con.execute(
                "INSERT OR IGNORE INTO certificates(code,user_id,seminar_id) VALUES(?,?,?)",
                (record["code"], user["id"], record["seminar_id"]),
            )
            if cur.rowcount:
                saved.append(certificate)
        return saved


class Serve(PipelineStage):
    def __init__(self, con, seminar_id):
        super().__init__()
        self.con, self.seminar_id = con, seminar_id

    def run(self, certificates):
        served = []
        for certificate in certificates:
            row = self.con.execute(
                """SELECT c.code,u.name,u.email,s.title,s.date,s.hours
                FROM certificates c
                JOIN users u ON u.id=c.user_id
                JOIN seminars s ON s.id=c.seminar_id
                WHERE c.code=? AND c.seminar_id=?""",
                (certificate.code, self.seminar_id),
            ).fetchone()
            if not row:
                raise PipelineError(
                    f"Stored certificate {certificate.code} could not be served."
                )
            served.append(dict(row))
        return served
