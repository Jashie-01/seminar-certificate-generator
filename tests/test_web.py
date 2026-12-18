import base64, io, os, sqlite3, tempfile, unittest
from datetime import date
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import requests
from PIL import Image, ImageDraw
from openpyxl import load_workbook, Workbook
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


def make_attendee_xlsx(headers=None, rows=(), sheet_name="Attendees"):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_name
    sheet.append(["SertiPy Seminar Attendees"])
    sheet.append(["Fill in the blue cells. Name and email are required."])
    if headers is not None:
        sheet.append([])
        sheet.append(list(headers))
        for row in rows:
            sheet.append(list(row))
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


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

    def test_certificate_api_is_public_and_participant_api_is_admin_only(self):
        certificates = self.client.get("/api/certificates")
        self.assertEqual(certificates.status_code, 401)
        self.assertEqual(set(certificates.get_json()), {"error"})

        certificate = self.client.get("/api/certificates/CERT-2026-SAMPLE01")
        self.assertEqual(certificate.status_code, 200)
        self.assertEqual(certificate.get_json()["name"], "Juan dela Cruz")
        self.assertEqual(
            set(certificate.get_json()),
            {"code", "name", "title", "date", "hours"},
        )

        missing = self.client.get("/api/certificates/NOT-A-CERTIFICATE")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(set(missing.get_json()), {"error"})

        anonymous = self.client.get("/api/participants")
        self.assertEqual(anonymous.status_code, 401)
        self.assertEqual(set(anonymous.get_json()), {"error"})

        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        forbidden = self.client.get("/api/participants")
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(set(forbidden.get_json()), {"error"})
        forbidden_certificates = self.client.get("/api/certificates")
        self.assertEqual(forbidden_certificates.status_code, 403)
        self.assertEqual(set(forbidden_certificates.get_json()), {"error"})

        self.client.post(
            "/login",
            data={"email": "admin1@example.com", "password": "Test1234!"},
        )
        certificates = self.client.get("/api/certificates")
        self.assertEqual(certificates.status_code, 200)
        self.assertGreaterEqual(len(certificates.get_json()), 20)
        participants = self.client.get("/api/participants")
        self.assertEqual(participants.status_code, 200)
        self.assertGreaterEqual(len(participants.get_json()), 20)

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
            ("/architecture", b"SertiPy system architecture"),
            ("/compare", b"AI draft vs. engineered SertiPy"),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn(marker, response.data)
            self.assertIn(b'data-theme-toggle', response.data)
            self.assertIn(b'project-back', response.data)
            self.assertIn(b'href="#page-top"', response.data)
            self.assertIn(b'aria-label="Back to top"', response.data)
            self.assertNotIn(b'public-header', response.data)
            self.assertNotIn(b'landing-footer', response.data)

    def test_architecture_page_describes_required_layers_and_workflows(self):
        response = self.client.get("/architecture")
        self.assertEqual(response.status_code, 200)
        for marker in (
            b"Users",
            b"Hosting and delivery",
            b"Frontend",
            b"Backend",
            b"Data",
            b"External APIs",
            b"Brevo email API",
            b"Real email delivery has been tested on the deployed app",
            b"SertiPy is deployed and live on Render",
            b"Acquire",
            b"Validate",
            b"Clean",
            b"Process",
            b"Store",
            b"Serve",
            b"Participant signs in and downloads a certificate",
            b"Public visitor verifies a certificate",
            b"Not built yet",
            b"Source repository for the deployed SertiPy application",
            b"Connected",
            b"Live service",
        ):
            self.assertIn(marker, response.data)
        self.assertNotIn(b"payment", response.data.lower())
        self.assertNotIn(b"Recent changes in this workspace", response.data)
        self.assertNotIn(b"Pending for current changes", response.data)
        self.assertNotIn(b"Push to deploy", response.data)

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
            latest.index(stage)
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
        self.assertIn(b'href="#page-top"', home.data)
        self.assertIn(b'aria-label="Back to top"', home.data)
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

    def test_batch_generator_steps_and_attendee_template_link(self):
        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        page = self.client.get("/admin/generator")
        self.assertIn(b'method="post" action="/import" enctype="multipart/form-data"', page.data)
        self.assertIn(b'name="csrf"', page.data)
        self.assertIn(
            b'href="/admin/attendee-template.xlsx" '
            b'download="SertiPy_Seminar_Attendees_Template.xlsx"',
            page.data,
        )
        self.assertIn(b'accept=".csv,.xlsx"', page.data)
        self.assertIn(b"Drop your CSV or Excel file here, or browse", page.data)
        self.assertIn(b"Columns: name, email, organization. Max 1 MB", page.data)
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
        logs_page = self.client.get("/admin/logs")
        self.assertIn(b"Delivery log", logs_page.data)
        self.assertIn(b"Resend queue", logs_page.data)

    def test_styled_attendee_template_download_requires_admin(self):
        anonymous = self.client.get("/admin/attendee-template.xlsx")
        self.assertEqual(anonymous.status_code, 403)

        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        forbidden = self.client.get("/admin/attendee-template.xlsx")
        self.assertEqual(forbidden.status_code, 403)

        self.client.post(
            "/login",
            data={"email": "admin1@example.com", "password": "Test1234!"},
        )
        response = self.client.get("/admin/attendee-template.xlsx")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.mimetype,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn(
            "attachment; filename=SertiPy_Seminar_Attendees_Template.xlsx",
            response.headers["Content-Disposition"],
        )

        workbook = load_workbook(io.BytesIO(response.data))
        sheet = workbook["Attendees"]
        self.assertEqual(sheet["A1"].value, "SertiPy Seminar Attendees")
        self.assertTrue(sheet["A2"].value.startswith("Fill in the blue cells."))
        merged_ranges = {str(area) for area in sheet.merged_cells.ranges}
        self.assertIn("A1:E1", merged_ranges)
        self.assertIn("A2:E2", merged_ranges)
        self.assertEqual(
            [sheet.cell(row=4, column=column).value for column in range(1, 6)],
            ["No.", "Name", "Email", "Organization", "Student ID"],
        )
        self.assertEqual(
            [sheet.cell(row=row, column=1).value for row in range(5, 25)],
            list(range(1, 21)),
        )
        self.assertEqual(sheet["A4"].fill.fgColor.rgb[-6:], "203864")
        self.assertEqual(sheet["A4"].font.color.rgb[-6:], "FFFFFF")
        self.assertEqual(sheet["B5"].fill.fgColor.rgb[-6:], "DDEBF7")
        self.assertEqual(sheet["B5"].border.left.style, "thin")
        self.assertIsNone(sheet.auto_filter.ref)
        workbook.close()

    def test_admin_check_and_import_accept_filled_xlsx(self):
        self.client.post(
            "/login",
            data={"email": "admin1@example.com", "password": "Test1234!"},
        )
        workbook_data = make_attendee_xlsx(
            headers=("Student ID", "Email", "No.", "Name", "Organization"),
            rows=(
                ("ST-55", "taylor@example.com", 1, "  Taylor Example  ", " PSU "),
                (None, None, 2, None, None),
            ),
            sheet_name="Roster",
        )
        checked = self.client.post(
            "/admin/check",
            data={"file": (io.BytesIO(workbook_data), "attendees.xlsx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(checked.status_code, 200)
        self.assertEqual(checked.get_json(), {"total": 1, "invalid": 0})

        with patch("routes.admin.deliver") as deliver_mock:
            imported = self.client.post(
                "/import",
                data={
                    "seminar_id": "1",
                    "sandbox": "on",
                    "file": (io.BytesIO(workbook_data), "attendees.xlsx"),
                },
                content_type="multipart/form-data",
            )
        self.assertEqual(imported.status_code, 302)
        deliver_mock.assert_called_once()

        con = connect(self.db_path)
        user = con.execute(
            "SELECT name, email, college FROM users WHERE email=?",
            ("taylor@example.com",),
        ).fetchone()
        con.close()
        self.assertEqual(tuple(user), ("Taylor Example", "taylor@example.com", "PSU"))

    def test_admin_check_skips_blank_rows_in_excel_template(self):
        self.client.post(
            "/login",
            data={"email": "admin1@example.com", "password": "Test1234!"},
        )
        template = self.client.get("/admin/attendee-template.xlsx")
        checked = self.client.post(
            "/admin/check",
            data={
                "file": (
                    io.BytesIO(template.data),
                    "SertiPy_Seminar_Attendees_Template.xlsx",
                )
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(checked.status_code, 200)
        self.assertEqual(checked.get_json(), {"total": 0, "invalid": 0})

    def test_admin_check_reports_missing_excel_header(self):
        self.client.post(
            "/login",
            data={"email": "admin1@example.com", "password": "Test1234!"},
        )
        response = self.client.post(
            "/admin/check",
            data={
                "file": (
                    io.BytesIO(
                        make_attendee_xlsx(
                            headers=("Full Name", "Contact"),
                            rows=(("Taylor Example", "taylor@example.com"),),
                        )
                    ),
                    "attendees.xlsx",
                )
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json(),
            {"error": "Header row not found. Expected Name and Email columns."},
        )

    def test_admin_check_accepts_normal_csv_with_bom(self):
        self.client.post(
            "/login",
            data={"email": "admin1@example.com", "password": "Test1234!"},
        )
        response = self.client.post(
            "/admin/check",
            data={
                "file": (
                    io.BytesIO(
                        b"\xef\xbb\xbfname,email,organization\n"
                        b"Taylor Example,taylor@example.com,PSU\n"
                    ),
                    "attendees.csv",
                )
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"total": 1, "invalid": 0})

    def test_admin_check_accepts_csv_with_extra_columns(self):
        self.client.post(
            "/login",
            data={"email": "admin1@example.com", "password": "Test1234!"},
        )
        response = self.client.post(
            "/admin/check",
            data={
                "file": (
                    io.BytesIO(
                        b"name,email,organization,No.,student_id\n"
                        b"Taylor Example,taylor@example.com,PSU,1,ST-55\n"
                    ),
                    "attendees.csv",
                )
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"total": 1, "invalid": 0})

    def test_admin_check_enforces_one_megabyte_upload_limit(self):
        self.client.post(
            "/login",
            data={"email": "admin1@example.com", "password": "Test1234!"},
        )
        response = self.client.post(
            "/admin/check",
            data={
                "file": (
                    io.BytesIO(b"name,email\n" + b"x" * 1_000_000),
                    "attendees.csv",
                )
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 413)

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
        self.assertIn(b"Choose an event and a CSV or Excel file.", page.data)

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
            for label in (
                b"Dashboard",
                b"My Certificates",
                b"Verify Code",
            ):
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
        self.assertNotIn(b"/signature", dashboard)
        self.assertEqual(self.client.get("/events").status_code, 404)
        self.assertEqual(self.client.get("/signature").status_code, 404)

    def test_public_registration_is_disabled(self):
        response = self.client.get("/register")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")
        login_page = self.client.get(response.location)
        self.assertIn(b"Participant accounts are created by seminar organizers.", login_page.data)
        self.assertIn(b'href="/password-setup"', login_page.data)
        self.assertNotIn(b'href="/register"', login_page.data)
        self.assertIn(b'action="/login"', login_page.data)
        self.assertIn(b'class="login-layout"', login_page.data)
        self.assertIn(b'name="email"', login_page.data)
        self.assertIn(b'name="password"', login_page.data)
        self.assertIn(b'href="/architecture"', login_page.data)
        self.assertIn(b'href="/compare"', login_page.data)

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

    def test_sample_login_buttons_are_local_debug_only(self):
        self.client.application.config["DEBUG"] = True
        with patch.dict(
            os.environ,
            {
                "RENDER": "",
                "SEED_ADMIN_PASSWORD": "",
                "SEED_PARTICIPANT_PASSWORD": "",
            },
        ):
            local = self.client.get("/login")
            self.assertIn(b'action="/login/demo"', local.data)
            self.assertIn(b'name="role"', local.data)
            self.assertNotIn(b'Test1234!', local.data)
            response = self.client.post("/login/demo", data={"role": "admin"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/")

        with self.client.session_transaction() as browser_session:
            browser_session.clear()
        with patch.dict(os.environ, {"RENDER": "true"}):
            deployed = self.client.get("/login")
            blocked = self.client.post("/login/demo", data={"role": "admin"})
        self.assertNotIn(b'action="/login/demo"', deployed.data)
        self.assertEqual(blocked.status_code, 404)

    def test_login_error_message_stays_in_form_panel(self):
        self.client.post(
            "/login", data={"email": "missing@example.com", "password": "wrong"}
        )
        response = self.client.get("/login")
        page = response.data
        layout_position = page.index(b'class="login-layout"')
        stack_position = page.index(b'class="login-form-stack"')
        message_position = page.index(b"Wrong email or password.")
        form_position = page.index(b'class="box auth"')

        self.assertEqual(response.status_code, 200)
        self.assertLess(layout_position, stack_position)
        self.assertLess(stack_position, message_position)
        self.assertLess(message_position, form_position)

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

    def test_certificate_of_appearance_download_is_owner_only(self):
        path = "/certificates/CERT-2026-SAMPLE01/appearance.pdf"
        self.assertEqual(self.client.get(path).status_code, 403)

        self.client.post(
            "/login",
            data={"email": "participant2@example.com", "password": "Test1234!"},
        )
        self.assertEqual(self.client.get(path).status_code, 403)

        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        with patch(
            "routes.participant.make_pdf", return_value=b"%PDF-appearance"
        ) as make_pdf_mock:
            response = self.client.get(path)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertEqual(
            response.headers["Content-Disposition"],
            'attachment; filename="Python_Seminar_1_Certificate_of_Appearance.pdf"',
        )
        self.assertEqual(
            make_pdf_mock.call_args.kwargs["certificate_type"],
            "appearance",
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

    def test_admin_signatures_persist_and_match_names_in_certificate_preview(self):
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        image = Image.new("RGBA", (160, 48), (0, 0, 0, 0))
        ImageDraw.Draw(image).line((8, 36, 152, 8), fill=(15, 23, 42, 255), width=5)
        image_buffer = io.BytesIO()
        image.save(image_buffer, format="PNG")
        signature_png = image_buffer.getvalue()
        signature_data = base64.b64encode(signature_png).decode("ascii")

        for name in ("Alex Smith", "Jamie Lee"):
            saved = self.client.post(
                "/admin/signatures",
                data={
                    "signatory_name": name,
                    "signature_data": f"data:image/png;base64,{signature_data}",
                },
            )
            self.assertEqual(saved.status_code, 302)
            self.assertEqual(saved.location, "/admin/signatures")

        updated_signature = Image.new("RGBA", (160, 48), (0, 0, 0, 0))
        ImageDraw.Draw(updated_signature).line(
            (8, 24, 152, 24), fill=(15, 23, 42, 255), width=5
        )
        updated_buffer = io.BytesIO()
        updated_signature.save(updated_buffer, format="PNG")
        updated_png = updated_buffer.getvalue()
        updated = self.client.post(
            "/admin/signatures",
            data={
                "signatory_name": "alex smith",
                "signature_data": (
                    "data:image/png;base64,"
                    + base64.b64encode(updated_png).decode("ascii")
                ),
            },
        )
        self.assertEqual(updated.status_code, 302)

        con = connect(self.db_path)
        stored_signatures = {
            row["name"].casefold(): row["signature_png"]
            for row in con.execute(
                "SELECT name,signature_png FROM signatory_signatures"
            )
        }
        con.close()
        self.assertEqual(len(stored_signatures), 2)
        self.assertEqual(stored_signatures["alex smith"], updated_png)
        self.assertEqual(stored_signatures["jamie lee"], signature_png)

        self.client.post("/logout")
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        signature_page = self.client.get("/admin/signatures")
        self.assertEqual(signature_page.status_code, 200)
        self.assertIn(b"Manage certificate signatures", signature_page.data)
        self.assertIn(b'href="/admin/signatures" class="on"', signature_page.data)
        self.assertIn(b"Preview sample PDF", signature_page.data)
        self.assertIn(signature_data.encode("ascii"), signature_page.data)

        con = connect(self.db_path)
        con.execute(
            """UPDATE seminars SET signatory1_name=?,signatory1_title=?,
            signatory2_name=?,signatory2_title=? WHERE id=1""",
            ("Alex Smith", "Dean", "Jamie Lee", "Organizer"),
        )
        con.commit()
        con.close()

        with patch(
            "routes.admin.make_pdf", return_value=b"%PDF-preview"
        ) as make_pdf_mock:
            preview = self.client.get(
                "/admin/preview?seminar_id=1&signatory1_name=Alex+Smith"
                "&signatory1_title=Dean&signatory2_name=Jamie+Lee"
                "&signatory2_title=Organizer"
            )
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(
            make_pdf_mock.call_args.kwargs["signature_pngs"],
            {
                "alex smith": updated_png,
                "jamie lee": signature_png,
            },
        )
        self.client.post("/logout")
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        with patch(
            "routes.participant.make_pdf", return_value=b"%PDF-preview"
        ) as participant_pdf_mock:
            participant_preview = self.client.get(
                "/certificates/CERT-2026-SAMPLE01/preview"
            )
            participant_download = self.client.get(
                "/certificates/CERT-2026-SAMPLE01.pdf"
            )
        self.assertEqual(participant_preview.status_code, 200)
        self.assertEqual(participant_download.status_code, 200)
        self.assertEqual(len(participant_pdf_mock.call_args_list), 2)
        for pdf_call in participant_pdf_mock.call_args_list:
            self.assertEqual(
                pdf_call.kwargs["signature_pngs"],
                {
                    "alex smith": updated_png,
                    "jamie lee": signature_png,
                },
            )

    def test_signature_management_is_admin_only(self):
        self.assertEqual(self.client.get("/admin/signatures").status_code, 403)
        self.client.post(
            "/login", data={"email": "participant1@example.com", "password": "Test1234!"}
        )
        self.assertEqual(self.client.get("/admin/signatures").status_code, 403)
        participant_page = self.client.get("/certificates")
        self.assertNotIn(b"signature-canvas", participant_page.data)
        self.assertNotIn(b"/admin/signatures", participant_page.data)
        self.assertEqual(self.client.get("/signature").status_code, 404)

    def test_signature_management_rejects_empty_or_invalid_png(self):
        self.client.post(
            "/login",
            data={"email": "admin1@example.com", "password": "Test1234!"},
        )
        empty_image = Image.new("RGBA", (160, 48), (0, 0, 0, 0))
        empty_buffer = io.BytesIO()
        empty_image.save(empty_buffer, format="PNG")
        empty_data = base64.b64encode(empty_buffer.getvalue()).decode("ascii")
        drawn_image = Image.new("RGBA", (160, 48), (0, 0, 0, 0))
        ImageDraw.Draw(drawn_image).line(
            (8, 36, 152, 8), fill=(15, 23, 42, 255), width=5
        )
        drawn_buffer = io.BytesIO()
        drawn_image.save(drawn_buffer, format="PNG")
        drawn_data = base64.b64encode(drawn_buffer.getvalue()).decode("ascii")

        for name in ("", "A" * 61):
            response = self.client.post(
                "/admin/signatures",
                data={
                    "signatory_name": name,
                    "signature_data": f"data:image/png;base64,{drawn_data}",
                },
            )
            self.assertEqual(response.status_code, 302)

        for signature_data in (
            "",
            "data:image/png;base64,invalid",
            f"data:image/png;base64,{empty_data}",
        ):
            response = self.client.post(
                "/admin/signatures",
                data={
                    "signatory_name": "Alex Smith",
                    "signature_data": signature_data,
                },
            )
            self.assertEqual(response.status_code, 302)

        page = self.client.get("/admin/signatures")
        self.assertIn(b"not a valid, non-empty PNG", page.data)
        con = connect(self.db_path)
        stored_signatures = con.execute(
            "SELECT COUNT(*) FROM signatory_signatures"
        ).fetchone()[0]
        con.close()
        self.assertEqual(stored_signatures, 0)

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
            b'href="/certificates/CERT-2026-SAMPLE03/appearance.pdf"',
            certificates,
        )
        self.assertIn(
            b'download="Python_Seminar_3_Certificate_of_Appearance.pdf"',
            certificates,
        )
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
        self.assertIn(b"Certificate of Appearance", certificates)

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
        card_start = participant_verify.data.index(
            b'<section class="box participant-verification-card"'
        )
        card_end = participant_verify.data.index(b"</section>", card_start)
        result_position = participant_verify.data.index(
            b'data-verification-result', card_start
        )
        self.assertGreater(result_position, card_end)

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
