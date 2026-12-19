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
SAMPLE_ORGANIZATIONS = (
    ("Pangasinan Digital Learning Hub", "Liza Ramos", "organizer01@example.com"),
    ("Northstar Skills Academy", "Ramon Santos", "organizer02@example.com"),
    ("Coastal Tech Collective", "Mia Villanueva", "organizer03@example.com"),
    ("BrightPath Training Center", "Carlo Mendoza", "organizer04@example.com"),
    ("Lingayen Innovation Lab", "Ana Bautista", "organizer05@example.com"),
    ("Northern Luzon Coding Guild", "Paolo Reyes", "organizer06@example.com"),
    ("Bluewave Data Institute", "Nina Garcia", "organizer07@example.com"),
    ("Open Horizons Learning Center", "Luis Flores", "organizer08@example.com"),
    ("Summit Cybersecurity Academy", "Ella Castillo", "organizer09@example.com"),
    ("Civic Tech Philippines", "Marco Navarro", "organizer10@example.com"),
    ("FutureReady IT Institute", "Bea Dizon", "organizer11@example.com"),
    ("CloudBridge Training Group", "Noel Aquino", "organizer12@example.com"),
    ("CodeCove Learning Studio", "Ivy Torres", "organizer13@example.com"),
    ("Digital Bayanihan Network", "Rafael Lim", "organizer14@example.com"),
    ("Insight Analytics Academy", "Camille Valdez", "organizer15@example.com"),
    ("Greenfield Systems Training", "Jose Domingo", "organizer16@example.com"),
    ("West Coast ICT Center", "Patricia Manalo", "organizer17@example.com"),
    ("SparkPoint Professional Learning", "Gabriel Cruz", "organizer18@example.com"),
    ("Nueva Ecija Tech Forum", "Sofia Fernandez", "organizer19@example.com"),
    ("Islandwide Digital Academy", "Miguel Ramos", "organizer20@example.com"),
    (DEMO_ORGANIZATION_NAME, "Demo Contact", DEMO_ORGANIZATION_EMAIL),
)
SAMPLE_CERTIFICATE_SEMINAR_TITLES = (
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
SAMPLE_SEMINAR_TOPICS = (
    "Practical Data Analytics",
    "Introduction to Cloud Computing",
    "Cybersecurity Essentials",
    "Building Accessible Websites",
    "Python Programming Fundamentals",
    "Digital Project Management",
    "AI Tools for the Workplace",
    "Network Administration Basics",
    "Database Design Workshop",
    "IT Service Management",
)


def migrate_legacy_demo_organization(con):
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


def seed_sample_organizations_and_seminars(con, organization_password):
    password_hash = generate_password_hash(organization_password)
    sample_date = datetime.now(timezone.utc).date()
    seminar_times = ("09:00", "10:00", "13:00", "14:00")
    seminar_hours = (2, 3, 4)

    for organization_index, (name, contact_name, email) in enumerate(
        SAMPLE_ORGANIZATIONS, 1
    ):
        con.execute(
            """INSERT OR IGNORE INTO organizations(
                name,status,contact_name,contact_email
            ) VALUES(?,?,?,?)""",
            (name, "verified", contact_name, email),
        )
        organization = con.execute(
            "SELECT id FROM organizations WHERE name=? COLLATE NOCASE",
            (name,),
        ).fetchone()
        if not organization:
            continue

        con.execute(
            """INSERT OR IGNORE INTO users(
                name,email,password,role,organization_id
            ) VALUES(?,?,?,'organization',?)""",
            (name, email, password_hash, organization["id"]),
        )

        for seminar_offset in range(2):
            topic_index = (
                (organization_index - 1) * 2 + seminar_offset
            ) % len(SAMPLE_SEMINAR_TOPICS)
            title = f"{SAMPLE_SEMINAR_TOPICS[topic_index]} - {name}"
            exists = con.execute(
                "SELECT 1 FROM seminars WHERE organization_id=? AND title=?",
                (organization["id"], title),
            ).fetchone()
            if exists:
                continue
            date_offset = 14 + (organization_index - 1) * 2 + seminar_offset * 7
            con.execute(
                """INSERT INTO seminars(
                    title,date,hours,organization_id,start_time,active
                ) VALUES(?,?,?,?,?,1)""",
                (
                    title,
                    (sample_date + timedelta(days=date_offset)).isoformat(),
                    seminar_hours[(organization_index + seminar_offset) % 3],
                    organization["id"],
                    seminar_times[(organization_index + seminar_offset) % 4],
                ),
            )


def seed_azure_sample_activity(con):
    organization = con.execute(
        "SELECT id FROM organizations WHERE contact_email=?",
        (DEMO_ORGANIZATION_EMAIL,),
    ).fetchone()
    if not organization:
        raise RuntimeError("Microsoft Azure sample organization was not seeded.")

    organization_id = organization["id"]
    placeholders = ",".join("?" for _ in SAMPLE_CERTIFICATE_SEMINAR_TITLES)
    con.execute(
        f"""UPDATE seminars SET organization_id=?,active=0,completed=1
        WHERE organization_id IS NULL AND title IN ({placeholders})""",
        (organization_id, *SAMPLE_CERTIFICATE_SEMINAR_TITLES),
    )

    for index, title in enumerate(SAMPLE_CERTIFICATE_SEMINAR_TITLES, 1):
        seminar = con.execute(
            """SELECT id FROM seminars
            WHERE organization_id=? AND title=?""",
            (organization_id, title),
        ).fetchone()
        participant = con.execute(
            """SELECT id FROM users
            WHERE email=? AND role='participant'""",
            (f"participant{index}@example.com",),
        ).fetchone()
        if seminar and participant:
            con.execute(
                """INSERT OR IGNORE INTO seminar_applications(
                    seminar_id,user_id,status,attended
                ) VALUES(?,?,'approved',1)""",
                (seminar["id"], participant["id"]),
            )

    con.execute(
        f"""INSERT OR IGNORE INTO seminar_applications(
            seminar_id,user_id,status,attended
        )
        SELECT c.seminar_id,c.user_id,'approved',1
        FROM certificates c
        JOIN seminars s ON s.id=c.seminar_id
        WHERE s.organization_id=? AND s.title IN ({placeholders})
            AND c.user_id IS NOT NULL""",
        (organization_id, *SAMPLE_CERTIFICATE_SEMINAR_TITLES),
    )


def seed(con, admin_password=None, participant_password=None):
    if os.getenv("RENDER") == "true":
        participant_password = (
            participant_password or os.getenv("SEED_PARTICIPANT_PASSWORD")
        )
        if not participant_password:
            raise RuntimeError(
                "Set SEED_PARTICIPANT_PASSWORD to seed organizer accounts on Render."
            )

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
        for i in range(1, 21):
            con.execute(
                "INSERT INTO seminars(title,date) VALUES(?,?)",
                (SAMPLE_CERTIFICATE_SEMINAR_TITLES[i - 1], f"2026-11-{i:02d}"),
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
    migrate_legacy_demo_organization(con)
    seed_philippines_reference_seminars(con)
    sample_organizer_password = (
        participant_password or os.getenv("SEED_PARTICIPANT_PASSWORD") or PASSWORD
    )
    seed_sample_organizations_and_seminars(
        con,
        sample_organizer_password,
    )
    seed_azure_sample_activity(con)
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
