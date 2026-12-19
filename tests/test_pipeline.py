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

class StageTests(unittest.TestCase):
    def test_acquire_accepts_valid_csv(self):
        self.assertEqual(len(Acquire().run("name,email\nA,a@x.com\n")), 1)

    def test_acquire_rejects_missing_columns(self):
        with self.assertRaises(PipelineError):
            Acquire().run("wrong\n1\n")

    def test_acquire_accepts_header_only_csv(self):
        self.assertEqual(Acquire().run("name,email\n"), [])

    def test_validate_accepts_valid_rows(self):
        stage = Validate()
        self.assertEqual(stage.run([ROW]), [ROW])

    def test_validate_rejects_invalid_rows(self):
        stage = Validate()
        self.assertEqual(stage.run([{"name": "", "email": "bad"}]), [])
        self.assertEqual(len(stage.errors), 1)
        with self.assertRaises(InvalidRowError):
            stage.check({"name": "A", "email": "bad"})

    def test_validate_rejects_student_member_ids_over_limit(self):
        stage = Validate()
        self.assertEqual(
            stage.run(
                [
                    {
                        "name": "Member",
                        "email": "member@example.com",
                        "student_member_id": "X" * 101,
                    }
                ]
            ),
            [],
        )
        self.assertIn("student/member ID is too long", stage.errors[0])

    def test_validate_accepts_empty_input(self):
        self.assertEqual(Validate().run([]), [])

    def test_clean_normalizes_and_removes_duplicate_emails(self):
        participants = Clean().run([ROW, ROW])
        self.assertEqual(len(participants), 1)
        self.assertEqual(
            participants[0].to_user_values(),
            ("Ana Cruz", "ana@x.com", "", ""),
        )
        self.assertEqual(participants[0].email_key, "ana@x.com")
        imported = Clean().run(
            [{"name": "Member", "email": "member@example.com", "student_id": "M-12"}]
        )[0]
        self.assertEqual(imported.student_member_id, "M-12")

    def test_clean_rejects_malformed_rows(self):
        with self.assertRaises(InvalidRowError):
            Clean().run([{"email": "missing.name@example.com"}])

    def test_clean_accepts_empty_input(self):
        self.assertEqual(Clean().run([]), [])

    def test_process_issues_certificate_models(self):
        participant = Clean().run([ROW])[0]
        certificates = Process(1).run([participant])
        self.assertEqual(len(certificates), 1)
        self.assertTrue(certificates[0].code.startswith("CERT-"))
        self.assertTrue(certificates[0].matches_code(certificates[0].code.lower()))

    def test_process_rejects_unprocessed_rows(self):
        with self.assertRaises(InvalidRowError):
            Process(1).run([ROW])

    def test_process_accepts_empty_input(self):
        self.assertEqual(Process(1).run([]), [])

    def test_store_persists_certificate_models(self):
        con = connect(":memory:")
        seed(con)
        participant = dict(ROW, student_member_id="PSU-2042")
        certificates = Process(1).run(Clean().run([participant]))
        self.assertEqual(len(Store(con, 1).run(certificates)), 1)
        stored = con.execute(
            "SELECT student_member_id FROM users WHERE email=?",
            ("ana@x.com",),
        ).fetchone()
        self.assertEqual(stored["student_member_id"], "PSU-2042")
        con.close()

    def test_store_rejects_unprocessed_records(self):
        con = connect(":memory:")
        seed(con)
        with self.assertRaises(InvalidRowError):
            Store(con, 1).run([ROW])
        con.close()

    def test_store_accepts_empty_input(self):
        con = connect(":memory:")
        seed(con)
        self.assertEqual(Store(con, 1).run([]), [])
        con.close()

    def test_store_skips_existing_certificates(self):
        con = connect(":memory:")
        seed(con)
        certificates = Process(1).run(Clean().run([ROW]))
        store = Store(con, 1)
        self.assertEqual(len(store.run(certificates)), 1)
        self.assertEqual(store.run(certificates), [])
        con.close()

    def test_serve_returns_stored_certificate_records(self):
        con = connect(":memory:")
        seed(con)
        certificates = Process(1).run(Clean().run([ROW]))
        stored = Store(con, 1).run(certificates)
        served = Serve(con, 1).run(stored)
        self.assertEqual(served[0]["code"], certificates[0].code)
        self.assertEqual(served[0]["email"], "ana@x.com")
        con.close()

    def test_serve_rejects_missing_stored_certificates(self):
        con = connect(":memory:")
        seed(con)
        certificates = Process(1).run(Clean().run([ROW]))
        with self.assertRaises(PipelineError):
            Serve(con, 1).run(certificates)
        con.close()

    def test_serve_accepts_empty_input(self):
        con = connect(":memory:")
        seed(con)
        self.assertEqual(Serve(con, 1).run([]), [])
        con.close()

class PipelineRunTests(unittest.TestCase):
    def test_acquire_counts_csv_rows_and_groups_stage_logs(self):
        con = connect(":memory:")
        seed(con)
        con.execute("DELETE FROM pipeline_runs")
        csv_text = (
            "name,email,college\n"
            "Ana,ana.pipeline@example.com,PSU\n"
            "Bad,bad-email,PSU\n"
            "Ben,ben.pipeline@example.com,PSU\n"
        )

        run_pipeline(con, csv_text, 1)
        rows = con.execute("SELECT * FROM pipeline_runs ORDER BY id ASC").fetchall()
        runs = group_pipeline_runs(rows)

        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["records_in"], 3)
        self.assertEqual(
            [stage["stage"] for stage in runs[0]["stages"]],
            ["Acquire", "Validate", "Clean", "Process", "Store", "Serve"],
        )
        self.assertEqual(runs[0]["stages"][0]["records_in"], 3)
        self.assertEqual(runs[0]["stages"][1]["records_out"], 2)
        self.assertEqual(runs[0]["records_out"], 2)
        self.assertEqual(len({stage["ran_at"] for stage in rows}), 1)
        con.close()

    def test_legacy_logs_split_at_repeated_acquire_and_sort_newest_first(self):
        stages = ["Acquire", "Validate", "Clean", "Process", "Store"]
        rows = []
        for run_number in (1, 2):
            for stage in stages:
                rows.append(
                    {
                        "id": len(rows) + 1,
                        "stage": stage,
                        "ran_at": "2026-04-20 12:00:00",
                        "records_in": run_number,
                        "records_out": run_number,
                        "errors": "",
                        "seconds": 0.1,
                        "status": "done",
                    }
                )

        runs = group_pipeline_runs(rows)

        self.assertEqual(len(runs), 2)
        self.assertEqual([run["records_in"] for run in runs], [2, 1])
        self.assertEqual(
            [stage["stage"] for stage in runs[0]["stages"]],
            stages,
        )

class PipelineFailureTests(unittest.TestCase):
    def test_unexpected_stage_errors_are_logged_and_reraised(self):
        con = connect(":memory:")
        seed(con)
        with patch("pipeline.run.Process.run", side_effect=RuntimeError("boom")):
            with self.assertRaisesRegex(RuntimeError, "boom"):
                run_pipeline(con, "name,email\nAna,ana@example.com\n", 1)
        failed = con.execute(
            "SELECT stage,errors,status FROM pipeline_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        self.assertEqual(failed["stage"], "Process")
        self.assertEqual(failed["errors"], "boom")
        self.assertEqual(failed["status"], "failed")
        con.close()
