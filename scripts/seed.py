"""Sample data (made-up). Run: python -m scripts.seed"""

from werkzeug.security import generate_password_hash
from db import connect

PASSWORD = "Test1234!"  # test accounts only


def seed(con):
    if con.execute("SELECT 1 FROM users").fetchone():
        return
    hashed = generate_password_hash(PASSWORD)
    for role in ("admin", "participant"):
        for i in range(1, 21):
            con.execute(
                "INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)",
                (f"Sample {role.title()} {i}", f"{role}{i}@example.com", hashed, role),
            )
    con.execute(
        "UPDATE users SET name='Juan dela Cruz', student_id='2023-0412', "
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
    seed(connect("certitrack.db"))
