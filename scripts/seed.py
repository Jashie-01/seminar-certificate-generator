"""Sample data (made-up). Run: python -m scripts.seed"""

import os
from werkzeug.security import generate_password_hash
from db import connect

PASSWORD = "Test1234!"  # test accounts only


def seed(con, admin_password=None, participant_password=None):
    if con.execute("SELECT 1 FROM users").fetchone():
        return
    if os.getenv("RENDER") == "true":
        admin_password = admin_password or os.getenv("SEED_ADMIN_PASSWORD")
        participant_password = (
            participant_password or os.getenv("SEED_PARTICIPANT_PASSWORD")
        )
        if not admin_password or not participant_password:
            raise RuntimeError(
                "Set SEED_ADMIN_PASSWORD and SEED_PARTICIPANT_PASSWORD on Render."
            )
    passwords = {
        "admin": admin_password or PASSWORD,
        "participant": participant_password or PASSWORD,
    }
    for role, password in passwords.items():
        hashed = generate_password_hash(password)
        for i in range(1, 21):
            con.execute(
                "INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)",
                (f"Sample {role.title()} {i}", f"{role}{i}@example.com", hashed, role),
            )
    con.execute(
        "UPDATE users SET name='Juan dela Cruz', "
        "college='College of Information and Communications Technology' WHERE id=21"
    )
    for i in range(1, 21):
        con.execute(
            "INSERT INTO seminars(title,date) VALUES(?,?)",
            (f"Python Seminar {i}", f"2026-11-{i:02d}"),
        )
        con.execute(
            "INSERT INTO certificates(code,user_id,seminar_id) VALUES(?,?,?)",
            (f"CERT-2026-SAMPLE{i:02d}", 21 if i <= 3 else 20 + i, i),
        )
        failed = i % 5 == 0
        con.execute(
            "INSERT INTO deliveries(certificate_id,status,reason) VALUES(?,?,?)",
            (
                i,
                "Failed" if failed else "Simulated",
                "Connection timed out" if failed else "",
            ),
        )
        con.execute(
            "INSERT INTO pipeline_runs(stage,records_in,records_out,errors,seconds,status) "
            "VALUES('Seed',1,1,'',0,'done')"
        )
    con.commit()


if __name__ == "__main__":
    con = connect("sertipy.db")
    seed(
        con,
        admin_password=os.getenv("SEED_ADMIN_PASSWORD"),
        participant_password=os.getenv("SEED_PARTICIPANT_PASSWORD"),
    )
    con.close()
