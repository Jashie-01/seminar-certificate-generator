import io, os, sqlite3, tempfile, unittest
from datetime import date
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import requests
from werkzeug.security import check_password_hash
from app import create_app
from db import connect
from pipeline.stages import Acquire, Validate, Clean, Process, Store, Serve, PipelineError, InvalidRowError
from pipeline.run import run_pipeline
from models import Certificate, Participant
from routes.admin import group_pipeline_runs
from routes.common import format_philippines_time
from services import certificate, mailer
from services.password_setup import TOKEN_LIFETIME, consume_password_setup_token, find_password_setup_user, issue_password_setup_token
from scripts.seed import seed

ROW = {"name": " ana  cruz ", "email": "ANA@x.com"}

class DatabaseMigrationTests(unittest.TestCase):
    def test_existing_organizations_gain_application_and_trust_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "legacy.db")
            legacy = sqlite3.connect(path)
            legacy.execute(
                """CREATE TABLE organizations(
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
                    created TEXT DEFAULT CURRENT_DATE
                )"""
            )
            legacy.execute(
                "INSERT INTO organizations(name) VALUES(?)", ("Existing Group",)
            )
            legacy.commit()
            legacy.close()

            con = connect(path)
            organization = con.execute(
                "SELECT name,status,contact_name,application FROM organizations"
            ).fetchone()
            con.close()

        self.assertEqual(organization["name"], "Existing Group")
        self.assertEqual(organization["status"], "unverified")
        self.assertEqual(organization["contact_name"], "")
        self.assertEqual(organization["application"], "")

    def test_existing_seminar_tables_gain_signatory_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "legacy.db")
            legacy = sqlite3.connect(path)
            legacy.execute(
                """CREATE TABLE seminars(
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, date TEXT NOT NULL,
                    hours REAL DEFAULT 4, template TEXT DEFAULT ''
                )"""
            )
            legacy.commit()
            legacy.close()

            con = connect(path)
            columns = {
                row["name"] for row in con.execute("PRAGMA table_info(seminars)")
            }
            con.close()

        self.assertTrue(
            {
                "signatory1_name",
                "signatory1_title",
                "signatory2_name",
                "signatory2_title",
            }.issubset(columns)
        )

    def test_existing_user_tables_migrate_student_id_and_drop_signatures(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "legacy.db")
            legacy = sqlite3.connect(path)
            legacy.execute(
                """CREATE TABLE users(
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
                    password TEXT NOT NULL, role TEXT NOT NULL, student_id TEXT DEFAULT '',
                    college TEXT DEFAULT '', created TEXT DEFAULT CURRENT_DATE,
                    signature_data TEXT NOT NULL DEFAULT ''
                )"""
            )
            legacy.execute(
                """INSERT INTO users(
                    name,email,password,role,student_id,college,signature_data
                ) VALUES(?,?,?,?,?,?,?)""",
                (
                    "Ari Sample",
                    "ari@example.com",
                    "hash",
                    "participant",
                    "PSU-123",
                    "PSU",
                    "old-signature-data",
                ),
            )
            legacy.commit()
            legacy.close()

            con = connect(path)
            columns = {row["name"] for row in con.execute("PRAGMA table_info(users)")}
            participant = con.execute(
                "SELECT id,name,email,college,active,student_member_id "
                "FROM users WHERE email=?",
                ("ari@example.com",),
            ).fetchone()
            con.close()

        self.assertNotIn("student_id", columns)
        self.assertNotIn("signature_data", columns)
        self.assertEqual(participant["name"], "Ari Sample")
        self.assertEqual(participant["college"], "PSU")
        self.assertEqual(participant["active"], 1)
        self.assertEqual(participant["student_member_id"], "PSU-123")

class SeedTests(unittest.TestCase):
    def test_seed_includes_a_future_microsoft_azure_seminar(self):
        con = connect(":memory:")
        with patch.dict(
            os.environ,
            {
                "RENDER": "",
                "SEED_ADMIN_PASSWORD": "",
                "SEED_PARTICIPANT_PASSWORD": "",
            },
        ):
            seed(con)
        seminar = con.execute(
            """SELECT s.date,s.active,o.status,o.name,o.contact_email
            FROM seminars s JOIN organizations o ON o.id=s.organization_id
            WHERE o.contact_email='microsoft.azure@example.com'
                AND s.active=1 AND s.date>=?
            ORDER BY s.date LIMIT 1""",
            (date.today().isoformat(),),
        ).fetchone()
        con.close()

        self.assertIsNotNone(seminar)
        self.assertGreaterEqual(seminar["date"], date.today().isoformat())
        self.assertEqual(seminar["active"], 1)
        self.assertEqual(seminar["status"], "verified")
        self.assertEqual(seminar["name"], "Microsoft Azure (Demo)")
        self.assertEqual(seminar["contact_email"], "microsoft.azure@example.com")

    def test_seed_assigns_sample_participants_certificates_and_deliveries_to_azure(self):
        con = connect(":memory:")
        seed(con)
        organization_id = con.execute(
            "SELECT id FROM organizations WHERE contact_email=?",
            ("microsoft.azure@example.com",),
        ).fetchone()["id"]
        counts = con.execute(
            """SELECT
                (SELECT COUNT(*) FROM seminar_applications a
                 JOIN seminars s ON s.id=a.seminar_id
                 WHERE s.organization_id=?) AS applications,
                (SELECT COUNT(DISTINCT a.user_id) FROM seminar_applications a
                 JOIN seminars s ON s.id=a.seminar_id
                 WHERE s.organization_id=?) AS participants,
                (SELECT COUNT(*) FROM certificates c
                 JOIN seminars s ON s.id=c.seminar_id
                 WHERE s.organization_id=?) AS certificates,
                (SELECT COUNT(*) FROM deliveries d
                 JOIN certificates c ON c.id=d.certificate_id
                 JOIN seminars s ON s.id=c.seminar_id
                 WHERE s.organization_id=?) AS deliveries""",
            (organization_id,) * 4,
        ).fetchone()
        con.close()

        self.assertGreaterEqual(counts["applications"], 20)
        self.assertEqual(counts["participants"], 20)
        self.assertEqual(counts["certificates"], 20)
        self.assertEqual(counts["deliveries"], 20)

    def test_seed_creates_repeatable_sample_organizations_and_hosted_seminars(self):
        con = connect(":memory:")
        with patch.dict(
            os.environ,
            {
                "RENDER": "",
                "SEED_ADMIN_PASSWORD": "",
                "SEED_PARTICIPANT_PASSWORD": "",
            },
        ):
            seed(con)

            organizations = con.execute(
                """SELECT COUNT(*) FROM organizations
                WHERE contact_email LIKE 'organizer%@example.com'"""
            ).fetchone()[0]
            organizer_accounts = con.execute(
                """SELECT COUNT(*) FROM users u
                JOIN organizations o ON o.id=u.organization_id
                WHERE u.role='organization'
                AND u.email LIKE 'organizer%@example.com'
                AND o.contact_email=u.email"""
            ).fetchone()[0]
            hosted_seminars = con.execute(
                """SELECT COUNT(*) FROM seminars s
                JOIN organizations o ON o.id=s.organization_id
                WHERE o.contact_email LIKE 'organizer%@example.com'"""
            ).fetchone()[0]
            future_open_seminars = con.execute(
                """SELECT COUNT(*) FROM seminars s
                JOIN organizations o ON o.id=s.organization_id
                WHERE o.contact_email LIKE 'organizer%@example.com'
                AND s.active=1 AND s.date>=?""",
                (date.today().isoformat(),),
            ).fetchone()[0]
            organization_password = con.execute(
                "SELECT password FROM users WHERE email='organizer01@example.com'"
            ).fetchone()["password"]
            seed(con)
            repeat_count = con.execute(
                """SELECT COUNT(*) FROM seminars s
                JOIN organizations o ON o.id=s.organization_id
                WHERE o.contact_email LIKE 'organizer%@example.com'"""
            ).fetchone()[0]
        con.close()

        self.assertEqual(organizations, 20)
        self.assertEqual(organizer_accounts, 20)
        self.assertEqual(hosted_seminars, 40)
        self.assertEqual(future_open_seminars, hosted_seminars)
        self.assertEqual(repeat_count, hosted_seminars)
        self.assertTrue(check_password_hash(organization_password, "Test1234!"))

    def test_seed_renames_the_legacy_local_demo_organization_and_account(self):
        con = connect(":memory:")
        cursor = con.execute(
            """INSERT INTO organizations(name,status,contact_name,contact_email)
            VALUES(?,?,?,?)""",
            (
                "Local Demo Organization",
                "verified",
                "Sample Organization",
                "organization1@example.com",
            ),
        )
        organization_id = cursor.lastrowid
        con.execute(
            """INSERT INTO users(name,email,password,role,organization_id)
            VALUES(?,?,?,?,?)""",
            (
                "Local Demo Organization",
                "organization1@example.com",
                "Test1234!",
                "organization",
                organization_id,
            ),
        )
        con.execute(
            """INSERT INTO seminars(
                title,date,hours,organization_id,start_time,active
            ) VALUES(?,?,?,?,?,1)""",
            (
                "Local Demo Seminar",
                "2099-12-01",
                2,
                organization_id,
                "14:00",
            ),
        )
        con.commit()

        with patch.dict(
            os.environ,
            {
                "RENDER": "",
                "SEED_ADMIN_PASSWORD": "",
                "SEED_PARTICIPANT_PASSWORD": "",
            },
        ):
            seed(con)
            seed(con)
        organization = con.execute(
            "SELECT id,name,contact_email FROM organizations WHERE id=?",
            (organization_id,),
        ).fetchone()
        account = con.execute(
            """SELECT name,email,organization_id FROM users
            WHERE role='organization' AND email='microsoft.azure@example.com'"""
        ).fetchone()
        seminar_count = con.execute(
            "SELECT COUNT(*) FROM seminars WHERE organization_id=?",
            (organization_id,),
        ).fetchone()[0]
        con.close()

        self.assertEqual(organization["name"], "Microsoft Azure (Demo)")
        self.assertEqual(organization["contact_email"], "microsoft.azure@example.com")
        self.assertEqual(account["name"], "Microsoft Azure (Demo)")
        self.assertEqual(account["email"], "microsoft.azure@example.com")
        self.assertEqual(account["organization_id"], organization_id)
        self.assertEqual(seminar_count, 3)

    def test_seed_creates_azure_organization_on_render(self):
        con = connect(":memory:")
        with patch.dict(
            os.environ,
            {
                "RENDER": "true",
                "SEED_ADMIN_PASSWORD": "private-admin-password",
                "SEED_PARTICIPANT_PASSWORD": "private-participant-password",
            },
        ):
            seed(con)
        demo_account = con.execute(
            "SELECT password FROM users WHERE email='microsoft.azure@example.com'"
        ).fetchone()
        sample_organizers = con.execute(
            """SELECT COUNT(*) FROM users
            WHERE role='organization' AND email LIKE 'organizer%@example.com'"""
        ).fetchone()
        con.close()

        self.assertIsNotNone(demo_account)
        self.assertTrue(
            check_password_hash(
                demo_account["password"],
                "private-participant-password",
            )
        )
        self.assertEqual(sample_organizers[0], 20)

    def test_seed_adds_source_labeled_philippines_event_references(self):
        con = connect(":memory:")
        seed(con)
        examples = con.execute(
            """SELECT title,date,start_time,hours,active,organization_id
            FROM seminars WHERE title LIKE 'Reference sample - %'
            ORDER BY date"""
        ).fetchall()
        applications = con.execute(
            """SELECT COUNT(*) FROM seminar_applications a
            JOIN seminars s ON s.id=a.seminar_id
            WHERE s.title LIKE 'Reference sample - %'"""
        ).fetchone()[0]
        con.close()

        self.assertEqual(len(examples), 2)
        self.assertEqual(examples[0]["date"], "2027-01-23")
        self.assertEqual(examples[1]["date"], "2027-02-20")
        self.assertTrue(all(not row["active"] for row in examples))
        self.assertTrue(all(row["organization_id"] is None for row in examples))
        self.assertEqual(applications, 0)

    def test_seed_replaces_only_untouched_generic_participant_names(self):
        con = connect(":memory:")
        seed(con)
        con.execute(
            """UPDATE users SET name='Custom Profile Name'
            WHERE email='participant2@example.com'"""
        )
        con.commit()
        seed(con)
        sample_names = con.execute(
            """SELECT email,name FROM users
            WHERE email IN ('participant1@example.com','participant2@example.com')
            ORDER BY email"""
        ).fetchall()
        con.close()

        self.assertEqual(sample_names[0]["name"], "Juan dela Cruz")
        self.assertEqual(sample_names[1]["name"], "Custom Profile Name")

    def test_seed_creates_repeatable_pipeline_history(self):
        con = connect(":memory:")
        seed(
            con,
            admin_password="seed-admin-password",
            participant_password="seed-participant-password",
        )
        first_count = con.execute(
            "SELECT COUNT(*) FROM pipeline_runs"
        ).fetchone()[0]
        run_groups = con.execute(
            "SELECT COUNT(DISTINCT ran_at) FROM pipeline_runs"
        ).fetchone()[0]
        seed(
            con,
            admin_password="seed-admin-password",
            participant_password="seed-participant-password",
        )
        second_count = con.execute(
            "SELECT COUNT(*) FROM pipeline_runs"
        ).fetchone()[0]
        con.close()

        self.assertEqual(first_count, 24)
        self.assertEqual(run_groups, 4)
        self.assertEqual(second_count, first_count)

    def test_seed_accepts_separate_admin_and_participant_passwords(self):
        con = connect(":memory:")
        seed(
            con,
            admin_password="private-admin-password",
            participant_password="private-participant-password",
        )
        admin = con.execute(
            "SELECT password FROM users WHERE email='admin1@example.com'"
        ).fetchone()
        participant = con.execute(
            "SELECT password FROM users WHERE email='participant1@example.com'"
        ).fetchone()
        con.close()

        self.assertTrue(
            check_password_hash(admin["password"], "private-admin-password")
        )
        self.assertFalse(
            check_password_hash(admin["password"], "private-participant-password")
        )
        self.assertTrue(
            check_password_hash(
                participant["password"], "private-participant-password"
            )
        )

    def test_render_startup_requires_secret_and_seed_passwords(self):
        with patch.dict(
            os.environ,
            {
                "RENDER": "true",
                "SECRET_KEY": "",
                "SEED_ADMIN_PASSWORD": "",
                "SEED_PARTICIPANT_PASSWORD": "",
            },
        ):
            with self.assertRaisesRegex(
                RuntimeError, "required Render environment variables"
            ):
                create_app(testing=False)
