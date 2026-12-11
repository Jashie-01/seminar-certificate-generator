import io, os, sqlite3, tempfile, unittest
from datetime import date
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import requests
from werkzeug.security import check_password_hash
from app import create_app
from db import connect
from pipeline.stages import (
    Acquire,
    Validate,
    Clean,
    Process,
    Store,
    Serve,
    PipelineError,
    InvalidRowError,
)
from pipeline.run import run_pipeline
from models import Certificate, Participant
from routes.admin import group_pipeline_runs
from routes.common import format_philippines_time
from services import certificate, mailer
from services.password_setup import (
    TOKEN_LIFETIME,
    consume_password_setup_token,
    find_password_setup_user,
    issue_password_setup_token,
)
from scripts.seed import seed

ROW = {"name": " ana  cruz ", "email": "ANA@x.com"}


class TimeFormattingTests(unittest.TestCase):
    def test_utc_timestamp_displays_in_philippines_time_with_am_pm(self):
        self.assertEqual(
            format_philippines_time("2026-12-10 21:11:12"),
            "Dec 11, 2026, 5:11:12 AM PHT",
        )

    def test_midnight_and_noon_use_the_12_hour_clock(self):
        self.assertEqual(
            format_philippines_time("2026-12-10 04:00:00"),
            "Dec 10, 2026, 12:00:00 PM PHT",
        )
        self.assertEqual(
            format_philippines_time("2026-12-10 16:00:00"),
            "Dec 11, 2026, 12:00:00 AM PHT",
        )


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
                    college TEXT DEFAULT '', created TEXT DEFAULT CURRENT_DATE
                )"""
            )
            legacy.execute(
                "INSERT INTO users(name,email,password,role,student_id,college) "
                "VALUES(?,?,?,?,?,?)",
                ("Ari Sample", "ari@example.com", "hash", "participant", "PSU-123", "PSU"),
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
        self.assertEqual(participant["name"], "Ari Sample")
        self.assertEqual(participant["college"], "PSU")
        self.assertEqual(participant["active"], 1)


class SeedTests(unittest.TestCase):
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

    def test_validate_accepts_empty_input(self):
        self.assertEqual(Validate().run([]), [])

    def test_clean_normalizes_and_removes_duplicate_emails(self):
        participants = Clean().run([ROW, ROW])
        self.assertEqual(len(participants), 1)
        self.assertEqual(
            participants[0].to_user_values(),
            ("Ana Cruz", "ana@x.com", ""),
        )
        self.assertEqual(participants[0].email_key, "ana@x.com")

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
        certificates = Process(1).run(Clean().run([ROW]))
        self.assertEqual(len(Store(con, 1).run(certificates)), 1)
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


class DomainModelTests(unittest.TestCase):
    def test_participant_normalizes_identity_and_exposes_user_values(self):
        participant = Participant("  ana   cruz ", " ANA@EXAMPLE.COM ", " PSU ")
        self.assertEqual(
            participant.to_user_values(),
            ("Ana Cruz", "ana@example.com", "PSU"),
        )
        self.assertEqual(participant.email_key, "ana@example.com")

    def test_participant_requires_name_and_email(self):
        with self.assertRaises(ValueError):
            Participant("", "ana@example.com")
        with self.assertRaises(ValueError):
            Participant("Ana", "")

    def test_certificate_code_generation_retries_collisions(self):
        participant = Participant("Ana", "ana@example.com")
        with patch(
            "models.certificate.secrets.token_hex",
            side_effect=["ABC123", "ABC123", "DEF456"],
        ) as token_hex:
            certificate = Certificate.issue(participant, 1)
        self.assertTrue(certificate.code.endswith("DEF456"))
        self.assertEqual(token_hex.call_count, 3)

    def test_process_avoids_codes_already_in_the_database(self):
        participant = Participant("Ana", "ana@example.com")
        existing = {f"CERT-{date.today().year}-ABC123"}
        with patch(
            "models.certificate.secrets.token_hex",
            side_effect=["ABC123", "DEF456"],
        ):
            certificate = Process(1, existing).run([participant])[0]
        self.assertTrue(certificate.code.endswith("DEF456"))

    def test_certificate_code_generation_stops_at_attempt_limit(self):
        participant = Participant("Ana", "ana@example.com")
        used_codes = {f"CERT-{date.today().year}-ABC123"}
        with patch("models.certificate.secrets.token_hex", return_value="ABC123"):
            with self.assertRaises(ValueError):
                Certificate.issue(participant, 1, used_codes)


class PipelineRunTests(unittest.TestCase):
    def test_acquire_counts_csv_rows_and_groups_stage_logs(self):
        con = connect(":memory:")
        seed(con)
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


class PasswordSetupTests(unittest.TestCase):
    def test_password_setup_token_expires_at_24_hours(self):
        con = connect(":memory:")
        seed(con)
        with patch("services.password_setup.time.time", return_value=1000):
            token = issue_password_setup_token(con, 21)
        with patch(
            "services.password_setup.time.time",
            return_value=1000 + TOKEN_LIFETIME,
        ):
            self.assertIsNone(find_password_setup_user(con, token))
            self.assertFalse(consume_password_setup_token(con, token, "unused"))
        con.close()


class WebTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.dir.name, "t.db")
        con = connect(self.db_path)
        seed(con)
        con.close()
        self.client = create_app(self.db_path, testing=True).test_client()

    def tearDown(self):
        self.dir.cleanup()

    def test_api(self):
        body = {"title": "T", "date": "2026-12-01"}
        self.assertEqual(self.client.get("/api/seminars").status_code, 200)
        anonymous = self.client.post("/api/seminars", json=body)
        self.assertEqual(anonymous.status_code, 401)
        self.assertEqual(set(anonymous.get_json()), {"error"})
        unsupported = self.client.post("/api/seminars/1", json=body)
        self.assertEqual(unsupported.status_code, 405)
        self.assertEqual(set(unsupported.get_json()), {"error"})
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        created = self.client.post(
            "/api/seminars",
            json={
                **body,
                "signatory1_name": "Alex Smith",
                "signatory1_title": "Dean",
            },
        )
        self.assertEqual(created.status_code, 201)
        seminar_id = created.get_json()["id"]
        seminar = self.client.get(f"/api/seminars/{seminar_id}").get_json()
        self.assertEqual(seminar["signatory1_name"], "Alex Smith")
        self.assertEqual(seminar["signatory1_title"], "Dean")
        self.assertEqual(
            self.client.put(f"/api/seminars/{seminar_id}", json=body).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(f"/api/seminars/{seminar_id}").get_json()[
                "signatory1_name"
            ],
            "Alex Smith",
        )
        invalid = self.client.post("/api/seminars", json={})
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(set(invalid.get_json()), {"error"})
        self.assertEqual(
            self.client.put(
                f"/api/seminars/{seminar_id}",
                json={**body, "signatory2_name": "No title"},
            ).status_code,
            400,
        )
        self.assertEqual(self.client.put("/api/seminars/1", json={}).status_code, 400)
        self.assertEqual(self.client.delete("/api/seminars/1").status_code, 204)
        missing = self.client.get("/api/seminars/1")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(set(missing.get_json()), {"error"})

    def test_api_rejects_non_admin_writes(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        response = self.client.post(
            "/api/seminars",
            json={"title": "Blocked", "date": "2026-12-01"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(set(response.get_json()), {"error"})

    def test_architecture_and_compare_pages_are_public(self):
        for path, marker in (
            ("/architecture", b"SertiPy architecture"),
            ("/compare", b"AI draft vs. engineered SertiPy"),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn(marker, response.data)

    def test_resend_all(self):
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        with patch.dict(os.environ, {"BREVO_API_KEY": ""}):
            self.assertEqual(self.client.post("/resend").status_code, 302)
        self.assertEqual(self.client.get("/admin/logs").status_code, 200)

    def test_pipeline_page_shows_latest_run_and_scrollable_history(self):
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        con = connect(self.db_path)
        run_pipeline(con, "name,email\nFirst,first.pipeline@example.com\n", 1)
        run_pipeline(con, "name,email\nSecond,second.pipeline@example.com\n", 1)
        con.close()

        response = self.client.get("/admin/pipeline")
        latest = response.data.split(b'id="latest-pipeline-run"', 1)[1].split(
            b"</section>", 1
        )[0]
        stage_positions = [
            latest.index(stage.encode())
            for stage in (
                b"Acquire",
                b"Validate",
                b"Clean",
                b"Process",
                b"Store",
                b"Serve",
            )
        ]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(stage_positions, sorted(stage_positions))
        self.assertIn(b'id="pipeline-history-scroll"', response.data)
        self.assertIn(
            b'class="pipeline-stage-table pipeline-history-table"',
            response.data,
        )
        self.assertIn(
            b"https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs",
            response.data,
        )
        self.assertIn(b"Serve: REST API and pages", response.data)
        self.assertIn(b" PHT", response.data)

    def test_failed_delivery_modal_can_resend_but_simulated_delivery_cannot(self):
        con = connect(self.db_path)
        con.execute("UPDATE deliveries SET status='Sent', reason=''")
        delivery_id = con.execute(
            "SELECT id FROM deliveries ORDER BY id LIMIT 1"
        ).fetchone()["id"]
        con.execute(
            "UPDATE deliveries SET status='Failed', reason=? WHERE id=?",
            ("Connection timed out", delivery_id),
        )
        con.commit()
        con.close()

        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        page = self.client.get("/admin/logs")
        details_modal = page.data.split(
            f'id="delivery-details-{delivery_id}"'.encode(), 1
        )[1].split(b"</dialog>", 1)[0]
        self.assertIn(b'class="delivery-modal-resend"', details_modal)
        self.assertIn(f'name="id" value="{delivery_id}"'.encode(), details_modal)
        self.assertIn(b"return confirm(", details_modal)
        self.assertIn(b"recipient may receive a duplicate", details_modal)
        self.assertEqual(page.data.count(b'class="delivery-modal-resend"'), 1)

        with patch("routes.admin.deliver") as deliver_mock:
            response = self.client.post(
                "/resend", data={"id": str(delivery_id)}
            )
        self.assertEqual(response.status_code, 302)
        deliver_mock.assert_called_once()

        con = connect(self.db_path)
        con.execute("UPDATE deliveries SET status='Simulated'")
        con.commit()
        con.close()

        page = self.client.get("/admin/logs")
        self.assertNotIn(b'class="delivery-modal-resend"', page.data)
        with patch("routes.admin.deliver") as deliver_mock:
            self.client.post("/resend", data={"id": str(delivery_id)})
        deliver_mock.assert_not_called()

    def test_delivery_logs_have_search_filters_and_resend_modal(self):
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        page = self.client.get("/admin/logs")

        self.assertIn(b'id="delivery-search"', page.data)
        self.assertIn(b'id="delivery-status-filter"', page.data)
        self.assertIn(b'id="delivery-seminar-filter"', page.data)
        self.assertIn(b'id="delivery-date-filter"', page.data)
        self.assertIn(b'id="resend-queue-modal"', page.data)
        self.assertIn(b"Resend queue (4)", page.data)
        self.assertIn(b"/static/js/delivery-search.js", page.data)
        self.assertIn(b"/static/js/modal.js", page.data)
        self.assertIn(b'data-delivery-row', page.data)
        self.assertIn(
            b'class="btn delivery-certificate-link"',
            page.data,
        )
        self.assertIn(
            b'href="/certificates/CERT-2026-SAMPLE01/preview" target="_blank" rel="noopener"',
            page.data,
        )
        self.assertNotIn(b'delivery-certificate-button', page.data)
        details_modal = page.data.split(b'id="delivery-details-1"', 1)[1]
        details_modal = details_modal.split(b"</dialog>", 1)[0]
        self.assertIn(b'class="btn delivery-certificate-link"', details_modal)

    def test_delivery_log_displays_philippines_time_and_keeps_utc_filter_value(self):
        con = connect(self.db_path)
        con.execute(
            "UPDATE deliveries SET sent_at=? WHERE id=1",
            ("2026-12-10 21:11:12",),
        )
        con.commit()
        con.close()

        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        page = self.client.get("/admin/logs")

        self.assertIn(b"Time (PHT, UTC+8)", page.data)
        self.assertIn(b"Dec 11, 2026, 5:11:12 AM PHT", page.data)
        self.assertIn(b'data-sent-at="2026-12-10 21:11:12"', page.data)

    def test_delivery_details_modal_keeps_long_values_readable(self):
        long_name = "Participant With An Exceptionally Long Display Name"
        long_email = "participant.with.a.very.long.email.address@example.com"
        long_seminar = "A Long Seminar Title For Delivery Log Modal Details"
        con = connect(self.db_path)
        con.execute(
            "UPDATE users SET name=?,email=? WHERE id=21",
            (long_name, long_email),
        )
        con.execute(
            "UPDATE seminars SET title=? WHERE id=1",
            (long_seminar,),
        )
        con.commit()
        con.close()

        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        page = self.client.get("/admin/logs")

        self.assertIn(b'class="delivery-log-value"', page.data)
        self.assertIn(f'title="{long_name}"'.encode(), page.data)
        self.assertIn(f'title="{long_email}"'.encode(), page.data)
        self.assertIn(f"<dd>{long_email}</dd>".encode(), page.data)
        self.assertIn(f"<dd>{long_seminar}</dd>".encode(), page.data)
        self.assertIn(b'data-modal-open="delivery-details-1"', page.data)

    def test_resend_queue_includes_failures_older_than_recent_log_limit(self):
        con = connect(self.db_path)
        con.execute(
            "UPDATE deliveries SET status='Failed', reason='Old failure', "
            "sent_at='2000-01-01 00:00:00' WHERE id=1"
        )
        for number in range(21, 121):
            cursor = con.execute(
                "INSERT INTO seminars(title,date) VALUES(?,?)",
                (f"Delivery test seminar {number}", "2026-12-10"),
            )
            seminar_id = cursor.lastrowid
            certificate = con.execute(
                "INSERT INTO certificates(code,user_id,seminar_id) VALUES(?,?,?)",
                (f"CERT-DELIVERY-TEST-{number}", 21, seminar_id),
            )
            con.execute(
                "INSERT INTO deliveries(certificate_id,status) VALUES(?,?)",
                (certificate.lastrowid, "Sent"),
            )
        con.commit()
        con.close()

        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        page = self.client.get("/admin/logs")
        log_body = page.data.split(b"<tbody>", 1)[1].split(b"</tbody>", 1)[0]

        self.assertEqual(page.data.count(b"data-delivery-row"), 100)
        self.assertNotIn(b"CERT-2026-SAMPLE01", log_body)
        self.assertIn(b"CERT-2026-SAMPLE01", page.data)
        self.assertIn(b"Resend queue (5)", page.data)
        self.assertIn(b"Retry all failed deliveries across the full delivery history.", page.data)

    def test_resend_queue_modal_shows_empty_state(self):
        con = connect(self.db_path)
        con.execute("UPDATE deliveries SET status='Sent'")
        con.commit()
        con.close()

        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        page = self.client.get("/admin/logs")

        self.assertIn(b"Resend queue (0)", page.data)
        self.assertIn(b"No failed deliveries.", page.data)
        self.assertNotIn(b"Retry all failures", page.data)

    def test_landing_has_no_nav(self):
        home = self.client.get("/")
        self.assertNotIn(b"<nav>", home.data)
        self.assertIn(b"/static/landing.css", home.data)
        self.assertIn(b'href="/verify"', home.data)
        self.assertNotIn(b'class="verification-form"', home.data)
        landing_nav = home.data.split(b'<nav id="landing-nav"', 1)[1].split(
            b"</nav>", 1
        )[0]
        self.assertLess(
            landing_nav.index(b"Contact"),
            landing_nav.index(b"Verify a certificate"),
        )
        self.assertIn(b'<span class="brand-name">SertiPy</span>', home.data)
        self.assertNotIn(b'class="brand-context"', home.data)
        self.assertIn(b'class="landing-footer"', home.data)
        for url in ("/login", "/password-setup", "/verify"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"/static/landing.css", response.data)
            if url == "/login":
                self.assertNotIn(b'class="landing-footer"', response.data)
            else:
                self.assertIn(b'class="landing-footer"', response.data)
                self.assertIn(b'class="footer-grid"', response.data)
        self.assertNotIn(b'href="/register"', home.data)
        registration = self.client.get("/register")
        self.assertEqual(registration.status_code, 302)
        self.assertEqual(registration.location, "/login")

    def test_admin_profile_updates_own_details(self):
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        page = self.client.get("/admin/profile")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Admin profile", page.data)
        self.assertIn(b'action="/admin/profile/password"', page.data)
        self.assertIn(b'href="/admin/profile" class="on"', page.data)

        response = self.client.post(
            "/admin/profile",
            data={
                "name": "Admin Updated",
                "email": "admin.updated@example.com",
                "college": "PSU CICT",
            },
        )
        self.assertEqual(response.status_code, 302)
        con = connect(self.db_path)
        admin = con.execute(
            "SELECT name,email,college FROM users WHERE id=1"
        ).fetchone()
        con.close()
        self.assertEqual(
            tuple(admin), ("Admin Updated", "admin.updated@example.com", "PSU CICT")
        )

        duplicate = self.client.post(
            "/admin/profile",
            data={
                "name": "Admin Updated",
                "email": "participant1@example.com",
                "college": "PSU CICT",
            },
        )
        self.assertEqual(duplicate.status_code, 302)
        con = connect(self.db_path)
        email = con.execute("SELECT email FROM users WHERE id=1").fetchone()["email"]
        con.close()
        self.assertEqual(email, "admin.updated@example.com")

    def test_admin_password_change_checks_current_and_confirmation(self):
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        wrong_current = self.client.post(
            "/admin/profile/password",
            data={
                "current_password": "wrong-password",
                "password": "UpdatedPassword123!",
                "confirm_password": "UpdatedPassword123!",
            },
        )
        self.assertEqual(wrong_current.status_code, 302)
        con = connect(self.db_path)
        password_hash = con.execute(
            "SELECT password FROM users WHERE id=1"
        ).fetchone()["password"]
        con.close()
        self.assertTrue(check_password_hash(password_hash, "Test1234!"))

        mismatch = self.client.post(
            "/admin/profile/password",
            data={
                "current_password": "Test1234!",
                "password": "UpdatedPassword123!",
                "confirm_password": "DifferentPassword123!",
            },
        )
        self.assertEqual(mismatch.status_code, 302)
        changed = self.client.post(
            "/admin/profile/password",
            data={
                "current_password": "Test1234!",
                "password": "UpdatedPassword123!",
                "confirm_password": "UpdatedPassword123!",
            },
        )
        self.assertEqual(changed.status_code, 302)
        con = connect(self.db_path)
        password_hash = con.execute(
            "SELECT password FROM users WHERE id=1"
        ).fetchone()["password"]
        con.close()
        self.assertTrue(check_password_hash(password_hash, "UpdatedPassword123!"))
        self.assertFalse(check_password_hash(password_hash, "Test1234!"))

    def test_participant_cannot_open_admin_profile(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        self.assertEqual(self.client.get("/admin/profile").status_code, 403)
        self.assertEqual(
            self.client.post("/admin/profile/password").status_code, 403
        )

    def test_admin_pages_edit_delete(self):
        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        events_page = self.client.get("/admin/events")
        self.assertEqual(events_page.status_code, 200)
        for field in ("event-title", "event-date", "event-hours", "edit-title-1", "edit-date-1", "edit-hours-1"):
            self.assertIn(f'for="{field}"'.encode(), events_page.data)
        self.assertIn(b'<div class="event-form-actions"><button type="submit">Save event</button></div>', events_page.data)
        self.assertIn(b'data-modal-open="edit-event-1"', events_page.data)
        self.assertIn(b'<dialog class="app-modal" id="edit-event-1"', events_page.data)
        self.assertIn(b'action="/seminars/1/edit"', events_page.data)
        self.assertIn(b'class="event-action-buttons"', events_page.data)
        self.assertIn(b'/static/js/modal.js', events_page.data)
        self.assertNotIn(b"<details>", events_page.data)
        for tab in ("events", "participants", "generator", "logs", "pipeline", "profile"):
            response = self.client.get(f"/admin/{tab}")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(b"/static/landing.css", response.data)
            self.assertIn(b'class="admin-nav"', response.data)
            self.assertIn(b'class="admin-nav-desktop"', response.data)
            self.assertIn(b'class="admin-nav-mobile"', response.data)
            self.assertIn(b'aria-controls="admin-nav-mobile-links"', response.data)
            header = response.data.split(b"</header>", 1)[0]
            self.assertNotIn(b"<details>", header)
            self.assertIn(b'action="/logout"', header)
            self.assertNotIn(b'class="landing-footer"', response.data)
            self.assertNotIn(b'class="participant-footer"', response.data)
        participants_page = self.client.get("/admin/participants")
        self.assertIn(b'class="upload-heading participants-heading"', participants_page.data)
        self.assertIn(b"Total participants", participants_page.data)
        self.assertIn(b"Organizations", participants_page.data)
        self.assertNotIn(b"Missing student IDs", participants_page.data)
        self.assertNotIn(b'name="student_id"', participants_page.data)
        self.assertNotIn(b"<th>ID</th>", participants_page.data)
        self.assertIn(b'<a class="btn" href="/admin/generator">Upload a CSV</a>', participants_page.data)
        self.assertIn(b'data-modal-open="add-participant"', participants_page.data)
        self.assertIn(b'action="/participants/add"', participants_page.data)
        self.assertIn(b'id="organization-filter"', participants_page.data)
        self.assertIn(b'data-participant-row', participants_page.data)
        self.assertIn(b'class="event-action-buttons"', participants_page.data)
        self.assertIn(b'<dialog class="app-modal" id="edit-participant-', participants_page.data)
        self.assertIn(b'participants-scrollable', participants_page.data)
        self.assertIn(b'/static/js/participants-search.js', participants_page.data)
        self.assertEqual(self.client.post("/seminars/1/delete").status_code, 302)
        self.assertEqual(self.client.post("/participants/22/delete").status_code, 302)

    def test_add_participant_creates_certificate_and_password_setup(self):
        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        with patch("routes.admin.deliver", return_value="Simulated") as deliver_mock, patch(
            "routes.admin.send_password_setup", return_value=("Simulated", "")
        ) as setup_mock:
            response = self.client.post(
                "/participants/add",
                data={
                    "name": "  Alex Sample ",
                    "email": "ALEX@example.com",
                    "college": "PSU",
                    "seminar_id": "1",
                    "sandbox": "on",
                },
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/admin/participants")
        deliver_mock.assert_called_once()
        setup_mock.assert_called_once()

        setup_url = setup_mock.call_args[0][2]
        token = parse_qs(urlsplit(setup_url).query)["token"][0]
        con = connect(self.db_path)
        user = con.execute(
            "SELECT id,name,email FROM users WHERE email=?",
            ("alex@example.com",),
        ).fetchone()
        certificate = con.execute(
            "SELECT id FROM certificates WHERE user_id=? AND seminar_id=1",
            (user["id"],),
        ).fetchone()
        stored_token = con.execute(
            "SELECT token_hash FROM password_setup_tokens WHERE user_id=?",
            (user["id"],),
        ).fetchone()
        self.assertIsNotNone(certificate)
        self.assertIsNotNone(stored_token)
        self.assertNotEqual(stored_token["token_hash"], token)
        con.close()

        setup_page = self.client.get(f"/set-password?token={token}")
        self.assertEqual(setup_page.status_code, 200)
        self.assertIn(b"Set your password", setup_page.data)
        self.assertEqual(
            self.client.post(
                "/set-password",
                data={"token": token, "password": "NewPassword123!"},
            ).location,
            "/login",
        )
        self.assertEqual(
            self.client.post(
                "/login",
                data={"email": "alex@example.com", "password": "NewPassword123!"},
            ).location,
            "/",
        )
        self.assertEqual(
            self.client.post(
                "/set-password",
                data={"token": token, "password": "AnotherPassword123!"},
            ).location,
            "/password-setup",
        )

    def test_add_participant_rejects_existing_email(self):
        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        with patch("routes.admin.deliver") as deliver_mock, patch(
            "routes.admin.send_password_setup"
        ) as setup_mock:
            response = self.client.post(
                "/participants/add",
                data={
                    "name": "Duplicate Participant",
                    "email": "participant1@example.com",
                    "seminar_id": "1",
                },
            )
        self.assertEqual(response.status_code, 302)
        deliver_mock.assert_not_called()
        setup_mock.assert_not_called()
        con = connect(self.db_path)
        self.assertEqual(
            con.execute(
                "SELECT COUNT(*) FROM users WHERE email='participant1@example.com'"
            ).fetchone()[0],
            1,
        )
        con.close()

    def test_add_participant_rejects_invalid_email(self):
        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        with patch("routes.admin.deliver") as deliver_mock, patch(
            "routes.admin.send_password_setup"
        ) as setup_mock:
            response = self.client.post(
                "/participants/add",
                data={
                    "name": "Invalid Email",
                    "email": "not-an-email",
                    "seminar_id": "1",
                },
            )
        self.assertEqual(response.status_code, 302)
        deliver_mock.assert_not_called()
        setup_mock.assert_not_called()
        con = connect(self.db_path)
        self.assertEqual(
            con.execute(
                "SELECT COUNT(*) FROM users WHERE email='not-an-email'"
            ).fetchone()[0],
            0,
        )
        con.close()

    def test_password_setup_request_sends_generic_response(self):
        with patch(
            "routes.auth.send_password_setup", return_value=("Sent", "")
        ) as setup_mock:
            response = self.client.post(
                "/password-setup", data={"email": "participant1@example.com"}
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/password-setup")
        setup_mock.assert_called_once()
        self.client.post(
            "/password-setup", data={"email": "participant1@example.com"}
        )
        setup_mock.assert_called_once()
        self.assertIn(
            "If that email belongs to a participant",
            self.client.get("/password-setup").get_data(as_text=True),
        )

        with patch("routes.auth.send_password_setup") as unknown_mock:
            self.client.post(
                "/password-setup", data={"email": "missing@example.com"}
            )
        unknown_mock.assert_not_called()

    def test_events_scroll_after_eight_rows(self):
        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        con = connect(self.db_path)
        con.execute("DELETE FROM seminars WHERE id > 8")
        con.commit()
        con.close()

        page = self.client.get("/admin/events")
        self.assertNotIn(b"events-scrollable", page.data)
        self.assertNotIn(b'tabindex="0"', page.data)

        self.client.post("/seminars", data={"title": "Seminar 9", "date": "2026-12-10", "hours": "4"})
        page = self.client.get("/admin/events")
        self.assertIn(b"events-scrollable", page.data)
        self.assertIn(b'tabindex="0" aria-label="Scrollable events list"', page.data)

    def test_events_live_search_markup(self):
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        page = self.client.get("/admin/events")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(b'<label class="field-label" for="event-search">', page.data)
        self.assertIn(b'aria-label="Search events by title"', page.data)
        self.assertIn(b'type="search" placeholder="Search by event title"', page.data)
        self.assertIn(b'data-search="Python Seminar 1"', page.data)
        self.assertNotIn(b'data-search="Python Seminar 1 2026-11-01 4"', page.data)
        self.assertIn(b'data-event-date="2026-11-01"', page.data)
        self.assertIn(b'id="event-date-filter"', page.data)
        self.assertIn(b'<option value="upcoming">Upcoming</option>', page.data)
        self.assertIn(b'<option value="past">Past</option>', page.data)
        self.assertIn(b'data-no-results', page.data)
        self.assertIn(b'/static/js/events-search.js', page.data)
        script = self.client.get("/static/js/events-search.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn(b'addEventListener("input"', script.data)
        self.assertIn(b'addEventListener("change"', script.data)

    def test_batch_generator_steps_and_attendee_csv_template(self):
        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        page = self.client.get("/admin/generator")
        self.assertIn(b'method="post" action="/import" enctype="multipart/form-data"', page.data)
        self.assertIn(b'name="csrf"', page.data)
        self.assertIn(b'href="/static/downloads/attendee-template.csv" download="sertipy-attendee-template.csv"', page.data)
        step_one = page.data.index(b'id="step-1-title"')
        step_two = page.data.index(b'id="step-2-title"')
        step_three = page.data.index(b'id="step-3-title"')
        self.assertLess(step_one, step_two)
        self.assertLess(step_two, step_three)
        self.assertIn(b'<select name="seminar_id" id="event" required>', page.data)
        self.assertIn(b'data-signatory-one-name=""', page.data)
        self.assertIn(b'name="signatory1_name"', page.data)
        self.assertIn(b'name="signatory2_title"', page.data)
        self.assertIn(b'<button id="generate" type="submit" disabled>', page.data)
        self.assertIn(b'id="step-3-state"', page.data)
        self.assertIn(b'href="/admin/logs">View delivery logs</a>', page.data)
        self.assertNotIn(b"Delivery log", page.data)
        self.assertNotIn(b"Resend queue", page.data)
        script = self.client.get("/static/js/upload.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn(b'fetch("/admin/check"', script.data)
        self.assertIn(b'XMLHttpRequest()', script.data)
        self.assertIn(b'progress.value = 100', script.data)
        self.assertNotIn(b'progress.removeAttribute("value")', script.data)
        self.assertIn(b'template: template.value', script.data)
        self.assertIn(b'signatory2_title: signatoryInputs[3].value', script.data)
        template = self.client.get("/static/downloads/attendee-template.csv")
        self.assertEqual(template.status_code, 200)
        self.assertIn(b"name,email,organization", template.data)
        self.assertNotIn(b"student_id", template.data)
        logs_page = self.client.get("/admin/logs")
        self.assertIn(b"Delivery log", logs_page.data)
        self.assertIn(b"Resend queue", logs_page.data)

    def test_sample_pdf_preview_uses_editor_template(self):
        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        with patch("routes.admin.make_pdf", return_value=b"%PDF-preview") as make_pdf_mock:
            response = self.client.get(
                "/admin/preview?seminar_id=1&template=Custom+wording+for+%7Bevent_title%7D"
                "&signatory1_name=Alex+Smith&signatory1_title=Dean"
                "&signatory2_name=Jamie+Lee&signatory2_title=Organizer"
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertEqual(
            make_pdf_mock.call_args[0][5],
            "Custom wording for {event_title}",
        )
        self.assertEqual(
            make_pdf_mock.call_args[1]["signatories"],
            [
                {"name": "Alex Smith", "title": "Dean"},
                {"name": "Jamie Lee", "title": "Organizer"},
            ],
        )

    def test_import_saves_signatories_for_selected_seminar(self):
        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        with patch("routes.admin.deliver") as deliver_mock:
            response = self.client.post(
                "/import",
                data={
                    "seminar_id": "1",
                    "template": "for participating in {event_title}",
                    "signatory1_name": "Alex Smith",
                    "signatory1_title": "Dean",
                    "signatory2_name": "Jamie Lee",
                    "signatory2_title": "Organizer",
                    "sandbox": "on",
                    "file": (
                        io.BytesIO(
                            b"name,email,student_id,organization\n"
                            b"Taylor Example,taylor@example.com,ST-55,PSU\n"
                        ),
                        "attendees.csv",
                    ),
                },
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 302)
        deliver_mock.assert_called_once()

        con = connect(self.db_path)
        signatories = con.execute(
            """SELECT signatory1_name,signatory1_title,signatory2_name,signatory2_title
            FROM seminars WHERE id=1"""
        ).fetchone()
        con.close()
        self.assertEqual(
            tuple(signatories),
            ("Alex Smith", "Dean", "Jamie Lee", "Organizer"),
        )

    def test_import_ajax_returns_json_and_preserves_flash_message(self):
        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        response = self.client.post(
            "/import",
            data={},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {"redirect": "/admin/generator", "success": False},
        )
        page = self.client.get("/admin/generator")
        self.assertIn(b"Choose an event and a CSV file.", page.data)

    def test_participant_pages(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        for url in ("/", "/certificates", "/verify", "/profile"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"/static/landing.css", response.data)
            header = response.data.split(b"</header>", 1)[0]
            self.assertIn(b'class="participant-menu"', header)
            self.assertIn(b"Open participant navigation", header)
            for label in (b"Dashboard", b"My Certificates", b"Verify Code"):
                self.assertIn(label, header)
            self.assertIn(b'href="/certificates"', header)
            self.assertIn(b'href="/verify"', header)
            self.assertIn(b'action="/logout"', header)
            self.assertNotIn(b'class="user-identity"', header)
            self.assertIn(b'class="participant-footer"', response.data)
            self.assertNotIn(b'class="landing-footer"', response.data)
            self.assertIn(
                "© 2026 SertiPy. All rights reserved.".encode("utf-8"),
                response.data,
            )
            self.assertNotIn(b'class="footer-grid"', response.data)
            self.assertNotIn(b"Contact support", response.data)
            if url == "/profile":
                self.assertIn(b"Your profile", response.data)
                self.assertIn(b'href="/profile" class="on"', response.data)
                self.assertNotIn(b'name="student_id"', response.data)
                self.assertIn(b'name="college"', response.data)
            if url == "/certificates":
                self.assertIn(b"My certificates", response.data)
                self.assertIn(b'href="/certificates" class="on"', response.data)
                self.assertIn(b'class="certificate-preview-trigger"', response.data)
            if url == "/verify":
                self.assertIn(b'href="/verify" class="on"', response.data)
                self.assertIn(b'class="verification-controls"', response.data)
                self.assertIn(b"participant-verification-card", response.data)
                self.assertNotIn(b'class="landing-section verify-section"', response.data)
            if url == "/":
                dashboard = response.data
        profile_start = dashboard.index(b'class="profile-banner"')
        summary_start = dashboard.index(b'class="box dashboard-summary"')
        recent_start = dashboard.index(b'class="box dashboard-recent"')
        self.assertIn(b'<div class="dashboard-overview">', dashboard)
        self.assertLess(profile_start, summary_start)
        self.assertLess(summary_start, recent_start)
        self.assertIn(b"Recent certificates", dashboard)
        self.assertIn(b'href="/certificates">View all certificates</a>', dashboard)
        self.assertIn(b'href="/verify">Verify a code</a>', dashboard)
        self.assertNotIn(b'class="certificate-preview-dialog"', dashboard)
        self.assertNotIn(b'class="dashboard-verify"', dashboard)
        self.assertNotIn(b'class="avatar"', dashboard)
        self.assertIn(b"Juan dela Cruz", dashboard)
        self.assertNotIn(b"2023-0412", dashboard)
        self.assertIn(b"Seminars attended", dashboard)
        self.assertIn(b"Verified certificates", dashboard)
        self.assertIn(b"Training hours", dashboard)
        self.assertEqual(self.client.get("/events").status_code, 404)

    def test_public_registration_is_disabled(self):
        response = self.client.get("/register")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")
        login_page = self.client.get(response.location)
        self.assertIn(b"Participant accounts are created by seminar organizers.", login_page.data)
        self.assertIn(b'href="/password-setup"', login_page.data)
        self.assertNotIn(b'href="/register"', login_page.data)
        self.assertIn(b'action="/login"', login_page.data)

        response = self.client.post(
            "/register",
            data={
                "name": "New Participant",
                "email": "new.participant@example.com",
                "password": "Secure123!",
                "confirm_password": "Secure123!",
            },
        )
        self.assertEqual(response.status_code, 405)
        con = connect(self.db_path)
        participant = con.execute(
            "SELECT id FROM users WHERE email=?",
            ("new.participant@example.com",),
        ).fetchone()
        con.close()
        self.assertIsNone(participant)

    def test_verify_code_navigation_targets_dedicated_page(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        dashboard = self.client.get("/").data
        self.assertIn(b'href="/verify">Verify a code</a>', dashboard)
        self.assertIn(b'href="/certificates">View all certificates</a>', dashboard)
        self.assertNotIn(b'<form id="verify"', dashboard)

        verify_page = self.client.get("/verify")
        self.assertEqual(verify_page.status_code, 200)
        self.assertIn(b'href="/verify" class="on"', verify_page.data)
        self.assertIn(b'class="verification-controls"', verify_page.data)
        self.assertIn(b"participant-verification-card", verify_page.data)
        self.assertNotIn(b'class="landing-section verify-section"', verify_page.data)

    def test_certificate_list_requires_a_participant(self):
        response = self.client.get("/certificates")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")

        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        self.assertEqual(self.client.get("/certificates").status_code, 403)

    def test_certificate_pdf_download_header(self):
        con = connect(self.db_path)
        con.execute(
            """UPDATE seminars SET signatory1_name=?,signatory1_title=?
            WHERE id=1""",
            ("Alex Smith", "Dean"),
        )
        con.commit()
        con.close()
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        with patch(
            "routes.participant.make_pdf", return_value=b"%PDF-test"
        ) as make_pdf_mock:
            download = self.client.get("/certificates/CERT-2026-SAMPLE01.pdf")
        self.assertEqual(download.mimetype, "application/pdf")
        self.assertEqual(
            download.headers["Content-Disposition"],
            'attachment; filename="Python_Seminar_1.pdf"',
        )
        self.assertEqual(
            make_pdf_mock.call_args[1]["signatories"],
            [{"name": "Alex Smith", "title": "Dean"}],
        )
        verify_link = urlsplit(make_pdf_mock.call_args.args[4])
        self.assertEqual(verify_link.path, "/verify")
        self.assertEqual(
            parse_qs(verify_link.query),
            {"code": ["CERT-2026-SAMPLE01"]},
        )

    def test_certificate_preview_is_inline_and_accessible_to_owner(self):
        preview_url = "/certificates/CERT-2026-SAMPLE01/preview"
        self.assertEqual(self.client.get(preview_url).status_code, 403)

        self.client.post(
            "/login",
            data={"email": "participant2@example.com", "password": "Test1234!"},
        )
        self.assertEqual(self.client.get(preview_url).status_code, 403)

        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        with patch(
            "routes.participant.make_pdf", return_value=b"%PDF-preview"
        ) as make_pdf_mock:
            preview = self.client.get(preview_url)

        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.mimetype, "application/pdf")
        self.assertEqual(
            preview.headers["Content-Disposition"],
            'inline; filename="Python_Seminar_1.pdf"',
        )
        self.assertEqual(make_pdf_mock.call_args.args[3], "CERT-2026-SAMPLE01")

    def test_certificate_cards_offer_preview_and_actions(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        with patch.dict(os.environ, {"SIGNATORY": ""}):
            certificates = self.client.get("/certificates").data
        self.assertIn(b'class="certificate-preview-trigger"', certificates)
        self.assertIn(b'class="app-modal certificate-preview-dialog"', certificates)
        self.assertIn(
            b'aria-label="Preview of the issued certificate for Python Seminar 3"',
            certificates,
        )
        self.assertIn(
            b'data-lazy-src="/certificates/CERT-2026-SAMPLE03/preview#zoom=page-fit"',
            certificates,
        )
        self.assertIn(
            b'title="Issued certificate for Python Seminar 3"',
            certificates,
        )
        self.assertNotIn(b"certificate-template-paper", certificates)
        self.assertIn(b'aria-label="Exit certificate preview"', certificates)
        self.assertIn(b'class="btn certificate-verify-button"', certificates)
        self.assertIn(b'download="Python_Seminar_3.pdf"', certificates)
        self.assertIn(
            b'href="/verify?code=CERT-2026-SAMPLE03#verify"', certificates
        )
        self.assertIn(b'/static/js/modal.js', certificates)
        self.assertLess(
            certificates.index(b'class="certificate-details"'),
            certificates.index(b'class="certificate-actions"'),
        )

    def test_participant_preview_shows_seminar_signatories(self):
        con = connect(self.db_path)
        con.execute(
            """UPDATE seminars SET signatory1_name=?,signatory1_title=?
            WHERE id=1""",
            ("Alex Smith", "Dean"),
        )
        con.execute(
            """UPDATE seminars SET signatory1_name=?,signatory1_title=?,
            signatory2_name=?,signatory2_title=? WHERE id=2""",
            ("Jamie Lee", "Organizer", "Sam Patel", "Director"),
        )
        con.commit()
        con.close()
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )

        certificates = self.client.get("/certificates").data
        self.assertIn(b'data-count="1"', certificates)
        self.assertIn(b'data-count="2"', certificates)
        self.assertIn(b"Alex Smith", certificates)
        self.assertIn(b"Jamie Lee", certificates)
        self.assertIn(b"Sam Patel", certificates)

    def test_profile_is_available_in_participant_navigation(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        response = self.client.get("/profile")
        self.assertEqual(response.status_code, 200)
        participant_nav = response.data.split(b'<nav class="participant-nav"', 1)[1].split(b"</nav>", 1)[0]
        self.assertNotIn(b'href="/events"', participant_nav)
        self.assertIn(b'href="/profile" class="on"', participant_nav)
        self.assertIn(b"Your profile", response.data)

    def test_participant_profile_update_and_validation(self):
        self.assertEqual(self.client.get("/profile").location, "/login")
        self.client.post("/login", data={"email": "participant1@example.com", "password": "Test1234!"})

        updated = {
            "name": "Juan Updated",
            "email": "juan.updated@example.com",
            "student_id": "PSU-2042",
            "college": "Information Technology",
        }
        response = self.client.post("/profile", data=updated)
        self.assertEqual(response.status_code, 302)
        profile = self.client.get("/profile")
        for key in ("name", "email", "college"):
            self.assertIn(updated[key].encode(), profile.data)
        self.assertNotIn(b'name="student_id"', profile.data)
        self.assertEqual(profile.data.count(b"Your profile has been updated."), 1)
        con = connect(self.db_path)
        participant = con.execute(
            "SELECT name,email,college FROM users WHERE email=?",
            ("juan.updated@example.com",),
        ).fetchone()
        con.close()
        self.assertEqual(participant["name"], "Juan Updated")
        self.assertEqual(participant["college"], "Information Technology")

        response = self.client.post("/profile", data={
            "name": "Invalid",
            "email": "admin1@example.com",
            "student_id": "OTHER",
            "college": "Other",
        })
        self.assertEqual(response.status_code, 302)
        profile = self.client.get("/profile")
        self.assertIn(b"juan.updated@example.com", profile.data)
        self.assertIn(b"That email is already in use", profile.data)

        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        self.assertEqual(self.client.get("/profile").status_code, 403)

    def test_participant_password_change_requires_current_and_matching_password(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        page = self.client.get("/profile")
        self.assertIn(b'action="/profile/password"', page.data)
        self.assertNotIn(b"Deactivate account", page.data)
        self.assertNotIn(b'action="/profile/deactivate"', page.data)
        self.assertEqual(self.client.post("/profile/deactivate").status_code, 404)

        rejected = self.client.post(
            "/profile/password",
            data={
                "current_password": "wrong-password",
                "password": "UpdatedPassword123!",
                "confirm_password": "UpdatedPassword123!",
            },
        )
        self.assertEqual(rejected.status_code, 302)
        con = connect(self.db_path)
        password_hash = con.execute(
            "SELECT password FROM users WHERE email='participant1@example.com'"
        ).fetchone()["password"]
        con.close()
        self.assertTrue(check_password_hash(password_hash, "Test1234!"))

        for password, confirm_password in (
            ("short", "short"),
            ("UpdatedPassword123!", "DifferentPassword123!"),
        ):
            response = self.client.post(
                "/profile/password",
                data={
                    "current_password": "Test1234!",
                    "password": password,
                    "confirm_password": confirm_password,
                },
            )
            self.assertEqual(response.status_code, 302)

        changed = self.client.post(
            "/profile/password",
            data={
                "current_password": "Test1234!",
                "password": "UpdatedPassword123!",
                "confirm_password": "UpdatedPassword123!",
            },
        )
        self.assertEqual(changed.status_code, 302)
        con = connect(self.db_path)
        password_hash = con.execute(
            "SELECT password FROM users WHERE email='participant1@example.com'"
        ).fetchone()["password"]
        con.close()
        self.assertTrue(check_password_hash(password_hash, "UpdatedPassword123!"))
        self.assertFalse(check_password_hash(password_hash, "Test1234!"))

    def test_verify(self):
        public_home = self.client.get("/")
        self.assertIn(b'href="/verify"', public_home.data)
        self.assertNotIn(b'class="verification-form"', public_home.data)

        valid = self.client.get("/verify?code=CERT-2026-SAMPLE01")
        self.assertIn(b'data-view="verify"', valid.data)
        self.assertIn(b'id="landing-nav" class="landing-nav public-nav"', valid.data)
        self.assertIn(b'id="landing-menu-toggle"', valid.data)
        self.assertIn(b'aria-controls="landing-nav"', valid.data)
        self.assertIn(
            b"Enter the unique certificate code to check its validity.",
            valid.data,
        )
        self.assertIn(b'action="/verify"', valid.data)
        self.assertIn(b'class="verification-controls"', valid.data)
        self.assertIn(b'class="verification-result-icon"', valid.data)
        self.assertIn(b"visually-hidden", valid.data)
        self.assertIn(b"Juan dela Cruz", valid.data)
        self.assertNotIn(b"Your seminar certificates", valid.data)

        invalid = self.client.get("/verify?code=CERT-2026-UNKNOWN")
        self.assertIn(b"verification-result--invalid", invalid.data)
        self.assertIn(b"CERT-2026-UNKNOWN", invalid.data)
        self.assertIn(b"No certificate has the code", invalid.data)
        self.assertIn(b'role="alert"', invalid.data)

        lowercase = self.client.get("/verify?code=cert-2026-sample01")
        self.assertIn(b"Certificate verified.", lowercase.data)

        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        participant_verify = self.client.get(
            "/verify?code=CERT-2026-SAMPLE01"
        )
        self.assertEqual(participant_verify.status_code, 200)
        self.assertIn(b"participant-verification-card", participant_verify.data)
        self.assertIn(b"Certificate verified.", participant_verify.data)

    def test_admin_verification_lookup_uses_admin_card_layout(self):
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        response = self.client.get("/verify")
        form_start = response.data.index(b'<form class="box verification-form"')
        form_end = response.data.index(b"</form>", form_start)
        form = response.data[form_start:form_end]

        self.assertIn(b"<h2>Verify a certificate</h2>", form)
        self.assertNotIn(b"Enter the unique certificate code to check its validity.", response.data)


class ExternalApiTests(unittest.TestCase):
    def test_certificate_dates_use_readable_month_names(self):
        self.assertEqual(
            certificate.format_event_date("2026-12-12"),
            "December 12, 2026",
        )
        self.assertEqual(
            certificate.format_event_date("not-a-date"),
            "not-a-date",
        )

    def test_qr_failure_still_makes_pdf(self):
        certificate._fetch_qr.cache_clear()
        with patch(
            "services.certificate.requests.get", side_effect=requests.Timeout
        ) as qr_request:
            pdf = certificate.make_pdf(
                "A " * 60,
                "T",
                "2026-12-01",
                "CT-1",
                "http://x/v",
                signatories=[
                    {"name": "Alex Smith", "title": "Dean"},
                    {"name": "Jamie Lee", "title": "Organizer"},
                ],
            )
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertEqual(
            qr_request.call_args.kwargs["params"]["data"],
            "http://x/v",
        )

    def test_certificate_footer_uses_qr_or_short_manual_fallback(self):
        link = "https://seminar-certificate-generator.onrender.com/verify?code=CERT-2026-43E286"

        def render_footer(qr):
            with patch("services.certificate.FPDF") as pdf_class, patch(
                "services.certificate.get_qr", return_value=qr
            ):
                pdf_mock = pdf_class.return_value
                pdf_mock.get_string_width.return_value = 0
                pdf_mock.get_y.return_value = 150
                pdf_mock.output.return_value = b"%PDF-test"
                pdf = certificate.make_pdf(
                    "Juan dela Cruz",
                    "Python Seminar",
                    "2026-12-01",
                    "CERT-2026-43E286",
                    link,
                )
                cell_texts = [
                    call.args[2]
                    for call in pdf_mock.cell.call_args_list
                    if len(call.args) > 2
                ]
            self.assertTrue(pdf.startswith(b"%PDF"))
            return cell_texts

        qr_footer = render_footer(b"mock QR image")
        self.assertIn("Code CERT-2026-43E286. Scan QR to verify.", qr_footer)
        self.assertFalse(any(link in text for text in qr_footer))

        fallback_footer = render_footer(None)
        self.assertIn(
            "Code CERT-2026-43E286. Enter this code on SertiPy's Verify page.",
            fallback_footer,
        )

    def test_delivery_email_includes_account_setup_link_and_certificate(self):
        con = connect(":memory:")
        seed(con)
        con.execute(
            """UPDATE seminars SET signatory1_name=?,signatory1_title=?,
            signatory2_name=?,signatory2_title=? WHERE id=1""",
            ("Alex Smith", "Dean", "Jamie Lee", "Organizer"),
        )
        con.commit()
        with patch("services.mailer.make_pdf", return_value=b"%PDF-test") as pdf_mock, patch(
            "services.mailer.requests.post"
        ) as request_mock:
            status = mailer.deliver(con, 1, False, "http://example.test/")
        con.close()

        self.assertEqual(status, "Sent")
        self.assertEqual(
            pdf_mock.call_args[1]["signatories"],
            [
                {"name": "Alex Smith", "title": "Dean"},
                {"name": "Jamie Lee", "title": "Organizer"},
            ],
        )
        request_mock.assert_called_once()
        email_payload = request_mock.call_args.kwargs["json"]
        self.assertIn(
            "http://example.test/password-setup",
            email_payload["textContent"],
        )
        self.assertIn(
            "Enter this email address to receive a secure, one-time "
            "password setup link.",
            email_payload["textContent"],
        )
        self.assertIn("http://example.test/login", email_payload["textContent"])
        self.assertEqual(
            email_payload["attachment"][0]["name"], "CERT-2026-SAMPLE01.pdf"
        )


if __name__ == "__main__":
    unittest.main()
