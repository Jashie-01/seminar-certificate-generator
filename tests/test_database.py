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

    def test_existing_user_tables_drop_student_id_and_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "legacy.db")
            legacy = sqlite3.connect(path)
            legacy.execute(
                """CREATE TABLE users(
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
                    password TEXT NOT NULL, role TEXT NOT NULL, student_id TEXT DEFAULT '',
                    college TEXT DEFAULT '', created TEXT DEFAULT CURRENT_DATE,
                    signature_png BLOB
                )"""
            )
            legacy.execute(
                "INSERT INTO users(name,email,password,role,student_id,college,signature_png) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    "Ari Sample",
                    "ari@example.com",
                    "hash",
                    "participant",
                    "PSU-123",
                    "PSU",
                    b"old-participant-signature",
                ),
            )
            legacy.commit()
            legacy.close()

            con = connect(path)
            columns = {row["name"] for row in con.execute("PRAGMA table_info(users)")}
            participant = con.execute(
                "SELECT id,name,email,college,active FROM users WHERE email=?",
                ("ari@example.com",),
            ).fetchone()
            con.close()

        self.assertNotIn("student_id", columns)
        self.assertNotIn("signature_png", columns)
        self.assertEqual(participant["name"], "Ari Sample")
        self.assertEqual(participant["college"], "PSU")
        self.assertEqual(participant["active"], 1)

    def test_database_stores_signatory_signatures_separately_from_users(self):
        con = connect(":memory:")
        user_columns = {row["name"] for row in con.execute("PRAGMA table_info(users)")}
        signature_columns = {
            row["name"]
            for row in con.execute("PRAGMA table_info(signatory_signatures)")
        }
        con.close()

        self.assertNotIn("signature_png", user_columns)
        self.assertIn("name", signature_columns)
        self.assertIn("signature_png", signature_columns)

class SeedTests(unittest.TestCase):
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
