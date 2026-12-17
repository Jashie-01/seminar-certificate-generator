"""Sample data (made-up). Run: python -m scripts.seed"""

import os
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
from werkzeug.security import generate_password_hash
from db import connect

PASSWORD = "Test1234!"  # test accounts only
DEMO_ORGANIZATION_NAME = "Microsoft Azure (Demo)"
DEMO_ORGANIZATION_EMAIL = "microsoft.azure@example.com"
LEGACY_DEMO_ORGANIZATION_NAME = "Local Demo Organization"
LEGACY_DEMO_ORGANIZATION_EMAIL = "organization1@example.com"
DEMO_SEMINAR_TITLE = "Local Demo Seminar"
SAMPLE_PARTICIPANT_NAMES = (
    "Juan dela Cruz",
    "Maria Santos",
    "Gabriel Reyes",
    "Sofia Mendoza",
    "Miguel Bautista",
    "Angela Cruz",
    "Joshua Garcia",
    "Andrea Flores",
    "Carlos Dizon",
    "Patricia Ramos",
    "Jose Villanueva",
    "Bianca Navarro",
    "Daniel Castillo",
    "Camille Torres",
    "Mark Aquino",
    "Ysabel Lim",
    "Rafael Domingo",
    "Nicole Valdez",
    "Luis Manalo",
    "Trisha Fernandez",
)


def seed_local_demo_organization(con):
    if os.getenv("RENDER") == "true" or any(
        (os.getenv(name) or PASSWORD) != PASSWORD
        for name in ("SEED_ADMIN_PASSWORD", "SEED_PARTICIPANT_PASSWORD")
    ):
        return

    legacy_organization = con.execute(
        """SELECT id FROM organizations
        WHERE name=? AND contact_email=?""",
        (LEGACY_DEMO_ORGANIZATION_NAME, LEGACY_DEMO_ORGANIZATION_EMAIL),
    ).fetchone()
    existing_organization = con.execute(
        "SELECT id FROM organizations WHERE name=? COLLATE NOCASE",
        (DEMO_ORGANIZATION_NAME,),
    ).fetchone()
    if legacy_organization and not existing_organization:
        con.execute(
            """UPDATE organizations SET name=?,contact_email=?
            WHERE id=?""",
            (
                DEMO_ORGANIZATION_NAME,
                DEMO_ORGANIZATION_EMAIL,
                legacy_organization["id"],
            ),
        )
        con.execute(
            """UPDATE users SET name=?,email=?
            WHERE role='organization' AND organization_id=? AND email=?""",
            (
                DEMO_ORGANIZATION_NAME,
                DEMO_ORGANIZATION_EMAIL,
                legacy_organization["id"],
                LEGACY_DEMO_ORGANIZATION_EMAIL,
            ),
        )

    con.execute(
        """INSERT OR IGNORE INTO organizations(
            name,status,contact_name,contact_email
        ) VALUES(?,?,?,?)""",
        (
            DEMO_ORGANIZATION_NAME,
            "verified",
            "Demo Contact",
            DEMO_ORGANIZATION_EMAIL,
        ),
    )
    organization = con.execute(
        """SELECT id,status FROM organizations
        WHERE name=? AND contact_email=?""",
        (DEMO_ORGANIZATION_NAME, DEMO_ORGANIZATION_EMAIL),
    ).fetchone()
    if not organization or organization["status"] != "verified":
        return

    con.execute(
        """INSERT OR IGNORE INTO users(name,email,password,role,organization_id)
        VALUES(?,?,?,?,?)""",
        (
            DEMO_ORGANIZATION_NAME,
            DEMO_ORGANIZATION_EMAIL,
            generate_password_hash(PASSWORD),
            "organization",
            organization["id"],
        ),
    )
    demo_user = con.execute(
        """SELECT id FROM users
        WHERE email=? AND role='organization' AND organization_id=?""",
        (DEMO_ORGANIZATION_EMAIL, organization["id"]),
    ).fetchone()
    if not demo_user:
        return

    seminar = con.execute(
        "SELECT id FROM seminars WHERE organization_id=? AND title=?",
        (organization["id"], DEMO_SEMINAR_TITLE),
    ).fetchone()
    if not seminar:
        seminar_date = (
            datetime.now(timezone.utc).date() + timedelta(days=30)
        ).isoformat()
        con.execute(
            """INSERT INTO seminars(
                title,date,hours,organization_id,start_time,active
            ) VALUES(?,?,?,?,?,1)""",
            (
                DEMO_SEMINAR_TITLE,
                seminar_date,
                2,
                organization["id"],
                "14:00",
            ),
        )


def seed_philippines_reference_seminars(con):
    examples_path = (
        Path(__file__).resolve().parents[1]
        / "data"
        / "philippines_seminar_references.csv"
    )
    with examples_path.open(encoding="utf-8", newline="") as sample_file:
        for event in csv.DictReader(sample_file):
            title = f"Reference sample - {event['title']}"
            exists = con.execute(
                "SELECT 1 FROM seminars WHERE title=?",
                (title,),
            ).fetchone()
            if exists:
                continue
            con.execute(
                """INSERT INTO seminars(
                    title,date,hours,start_time,active,organization_id
                ) VALUES(?,?,?,?,0,NULL)""",
                (
                    title,
                    event["date"],
                    float(event["hours"]),
                    event["start_time"],
                ),
            )


def seed(con, admin_password=None, participant_password=None):
    has_users = con.execute("SELECT 1 FROM users").fetchone()
    if not has_users:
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
                name = (
                    SAMPLE_PARTICIPANT_NAMES[i - 1]
                    if role == "participant"
                    else f"Sample {role.title()} {i}"
                )
                con.execute(
                    "INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)",
                    (
                        name,
                        f"{role}{i}@example.com",
                        hashed,
                        role,
                    ),
                )
        con.execute(
            "UPDATE users SET name='Juan dela Cruz', "
            "college='College of Information and Communications Technology' "
            "WHERE id=21"
        )
        seminar_titles = (
            "Azure Fundamentals",
            "Cloud Computing Essentials",
            "Cybersecurity Awareness",
            "Data Analytics Fundamentals",
            "Digital Transformation",
            "IT Project Management",
            "Microsoft 365 Fundamentals",
            "Networking Essentials",
            "Software Development Basics",
            "Web Development Fundamentals",
            "Database Design",
            "Information Security",
            "Cloud Architecture",
            "Business Intelligence",
            "Artificial Intelligence Basics",
            "Systems Analysis",
            "Technical Support Fundamentals",
            "Programming Logic",
            "Enterprise Collaboration",
            "Modern Workplace",
        )
        for i in range(1, 21):
            con.execute(
                "INSERT INTO seminars(title,date) VALUES(?,?)",
                (seminar_titles[i - 1], f"2026-11-{i:02d}"),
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

    for participant_number, name in enumerate(SAMPLE_PARTICIPANT_NAMES, 1):
        con.execute(
            """UPDATE users SET name=?
            WHERE email=? AND role='participant' AND name=?""",
            (
                name,
                f"participant{participant_number}@example.com",
                f"Sample Participant {participant_number}",
            ),
        )
    seed_local_demo_organization(con)
    seed_philippines_reference_seminars(con)
    pipeline_count = con.execute("SELECT COUNT(*) FROM pipeline_runs").fetchone()[0]
    if pipeline_count < 20:
        stages = ("Acquire", "Validate", "Clean", "Process", "Store", "Serve")
        base_time = datetime.now(timezone.utc)
        for run_number in range(4):
            ran_at = (base_time - timedelta(days=3 - run_number)).strftime(
                "%Y-%m-%d %H:%M:%S.%f"
            )
            con.executemany(
                """INSERT INTO pipeline_runs
                (stage,records_in,records_out,errors,seconds,status,ran_at)
                VALUES(?,?,?,?,?,?,?)""",
                [
                    (stage, 1, 1, "", 0.001, "done", ran_at)
                    for stage in stages
                ],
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
