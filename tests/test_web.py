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

    def complete_sample_seminar(self):
        con = connect(self.db_path)
        organization = con.execute(
            "SELECT organization_id FROM users WHERE email=?",
            ("organizer01@example.com",),
        ).fetchone()
        seminar = con.execute(
            "SELECT id FROM seminars WHERE organization_id=? ORDER BY id LIMIT 1",
            (organization["organization_id"],),
        ).fetchone()
        con.execute(
            "UPDATE seminars SET completed=1,active=0 WHERE id=?",
            (seminar["id"],),
        )
        con.commit()
        con.close()
        return seminar["id"]

    def add_delivery(
        self, code, status="Failed", reason="Connection timed out", organization_id=None
    ):
        con = connect(self.db_path)
        if organization_id is None:
            organization_id = con.execute(
                "SELECT organization_id FROM users WHERE email=?",
                ("organizer01@example.com",),
            ).fetchone()["organization_id"]
        seminar_id = con.execute(
            """INSERT INTO seminars(title,date,organization_id)
            VALUES(?,?,?)""",
            (f"Delivery test {code}", "2026-12-10", organization_id),
        ).lastrowid
        certificate_id = con.execute(
            "INSERT INTO certificates(code,user_id,seminar_id) VALUES(?,?,?)",
            (code, 21, seminar_id),
        ).lastrowid
        delivery_id = con.execute(
            "INSERT INTO deliveries(certificate_id,status,reason) VALUES(?,?,?)",
            (certificate_id, status, reason),
        ).lastrowid
        con.commit()
        con.close()
        return delivery_id, seminar_id, certificate_id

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
        self.assertIn("student_member_id", participants.get_json()[0])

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
            b"Organization",
            b"seminar_applications",
            b"Organization hosts and completes a seminar",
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
        self.add_delivery("CERT-ORG-RETRY-ALL")
        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        with patch.dict(os.environ, {"BREVO_API_KEY": ""}):
            with patch("routes.organization.deliver") as deliver_mock:
                self.assertEqual(self.client.post("/organization/resend").status_code, 302)
        deliver_mock.assert_called_once()
        self.assertEqual(self.client.get("/organization/logs").status_code, 200)
        self.assertEqual(self.client.get("/admin/logs").status_code, 403)

    def test_create_seminar_form_is_embedded_on_events_page(self):
        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        dashboard = self.client.get("/organization/dashboard")
        self.assertIn(b'id="seminar-creation"', dashboard.data)
        self.assertIn(b'action="/organization/seminars/new"', dashboard.data)
        self.assertIn(b'href="#seminar-creation"', dashboard.data)
        self.assertNotIn(b'href="/organization/seminars/new"', dashboard.data)

        old_create_page = self.client.get("/organization/seminars/new")
        self.assertEqual(
            old_create_page.location,
            "/organization/dashboard#seminar-creation",
        )
        created = self.client.post(
            "/organization/seminars/new",
            data={
                "title": "Events page seminar",
                "date": "2099-01-02",
                "start_time": "14:00",
                "hours": "2",
            },
        )
        self.assertEqual(created.location, "/organization/dashboard")
        con = connect(self.db_path)
        seminar = con.execute(
            """SELECT organization_id FROM seminars
            WHERE title='Events page seminar'"""
        ).fetchone()
        organizer = con.execute(
            "SELECT organization_id FROM users WHERE email=?",
            ("organizer01@example.com",),
        ).fetchone()
        con.close()
        self.assertEqual(seminar["organization_id"], organizer["organization_id"])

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
        delivery_id, _, _ = self.add_delivery("CERT-ORG-RESEND")

        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        page = self.client.get("/organization/logs")
        details_modal = page.data.split(
            f'id="delivery-details-{delivery_id}"'.encode(), 1
        )[1].split(b"</dialog>", 1)[0]
        self.assertIn(b'class="delivery-modal-resend"', details_modal)
        self.assertIn(f'name="id" value="{delivery_id}"'.encode(), details_modal)
        self.assertIn(b"return confirm(", details_modal)
        self.assertIn(b"recipient may receive a duplicate", details_modal)
        self.assertEqual(page.data.count(b'class="delivery-modal-resend"'), 1)

        with patch("routes.organization.deliver") as deliver_mock:
            response = self.client.post(
                "/organization/resend", data={"id": str(delivery_id)}
            )
        self.assertEqual(response.status_code, 302)
        deliver_mock.assert_called_once()

        con = connect(self.db_path)
        con.execute("UPDATE deliveries SET status='Simulated'")
        con.commit()
        con.close()

        page = self.client.get("/organization/logs")
        self.assertNotIn(b'class="delivery-modal-resend"', page.data)
        with patch("routes.organization.deliver") as deliver_mock:
            self.client.post(
                "/organization/resend", data={"id": str(delivery_id)}
            )
        deliver_mock.assert_not_called()

    def test_delivery_logs_have_search_filters_and_resend_modal(self):
        delivery_ids = [
            self.add_delivery(f"CERT-ORG-LOG-{number}")[0]
            for number in range(1, 5)
        ]
        con = connect(self.db_path)
        other_organization_id = con.execute(
            """INSERT INTO organizations(name,status)
            VALUES('Other Delivery Organization','verified')"""
        ).lastrowid
        con.commit()
        con.close()
        other_delivery_id, _, _ = self.add_delivery(
            "CERT-OTHER-ORG-LOG", organization_id=other_organization_id
        )
        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        page = self.client.get("/organization/logs")

        self.assertIn(b'id="delivery-search"', page.data)
        self.assertIn(b'id="delivery-status-filter"', page.data)
        self.assertIn(b'id="delivery-seminar-filter"', page.data)
        self.assertIn(b'id="delivery-date-filter"', page.data)
        self.assertIn(b"/static/js/delivery-search.js", page.data)
        self.assertIn(b"/static/js/modal.js", page.data)
        self.assertIn(b'data-delivery-row', page.data)
        self.assertIn(b"CERT-ORG-LOG-1", page.data)
        self.assertNotIn(b"CERT-OTHER-ORG-LOG", page.data)
        with patch("routes.organization.deliver") as deliver_mock:
            blocked = self.client.post(
                "/organization/resend", data={"id": str(other_delivery_id)}
            )
        self.assertEqual(blocked.status_code, 302)
        deliver_mock.assert_not_called()
        details_modal = page.data.split(
            f'id="delivery-details-{delivery_ids[0]}"'.encode(), 1
        )[1]
        details_modal = details_modal.split(b"</dialog>", 1)[0]
        self.assertIn(b"Resend email", details_modal)

    def test_delivery_log_displays_philippines_time_and_keeps_utc_filter_value(self):
        delivery_id, _, _ = self.add_delivery("CERT-ORG-TIME", status="Sent")
        con = connect(self.db_path)
        con.execute(
            "UPDATE deliveries SET sent_at=? WHERE id=?",
            ("2026-12-10 21:11:12", delivery_id),
        )
        con.commit()
        con.close()

        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        page = self.client.get("/organization/logs")

        self.assertIn(b"Time (PHT, UTC+8)", page.data)
        self.assertIn(b"Dec 11, 2026, 5:11:12 AM PHT", page.data)
        self.assertIn(b'data-sent-at="2026-12-10 21:11:12"', page.data)

    def test_delivery_details_modal_keeps_long_values_readable(self):
        long_name = "Participant With An Exceptionally Long Display Name"
        long_email = "participant.with.a.very.long.email.address@example.com"
        long_seminar = "A Long Seminar Title For Delivery Log Modal Details"
        delivery_id, seminar_id, _ = self.add_delivery("CERT-ORG-LONG-VALUES")
        con = connect(self.db_path)
        con.execute(
            "UPDATE users SET name=?,email=? WHERE id=21",
            (long_name, long_email),
        )
        con.execute(
            "UPDATE seminars SET title=? WHERE id=?",
            (long_seminar, seminar_id),
        )
        con.commit()
        con.close()

        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        page = self.client.get("/organization/logs")

        self.assertIn(b'class="delivery-log-value"', page.data)
        self.assertIn(f'title="{long_name}"'.encode(), page.data)
        self.assertIn(f'title="{long_email}"'.encode(), page.data)
        self.assertIn(f"<dd>{long_email}</dd>".encode(), page.data)
        self.assertIn(f"<dd>{long_seminar}</dd>".encode(), page.data)
        self.assertIn(
            f'data-modal-open="delivery-details-{delivery_id}"'.encode(),
            page.data,
        )

    def test_resend_queue_includes_failures_older_than_recent_log_limit(self):
        old_delivery_id, _, _ = self.add_delivery(
            "CERT-ORG-OLD-FAILURE", reason="Old failure"
        )
        con = connect(self.db_path)
        con.execute(
            "UPDATE deliveries SET sent_at='2000-01-01 00:00:00' WHERE id=?",
            (old_delivery_id,),
        )
        organization_id = con.execute(
            "SELECT organization_id FROM users WHERE email=?",
            ("organizer01@example.com",),
        ).fetchone()["organization_id"]
        for number in range(1, 101):
            cursor = con.execute(
                """INSERT INTO seminars(title,date,organization_id)
                VALUES(?,?,?)""",
                (f"Delivery test seminar {number}", "2026-12-10", organization_id),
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
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        page = self.client.get("/organization/logs")
        log_body = page.data.split(b"<tbody>", 1)[1].split(b"</tbody>", 1)[0]

        self.assertEqual(page.data.count(b"data-delivery-row"), 100)
        self.assertNotIn(b"CERT-ORG-OLD-FAILURE", log_body)
        self.assertIn(b"CERT-ORG-OLD-FAILURE", page.data)

    def test_resend_queue_modal_shows_empty_state(self):
        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        page = self.client.get("/organization/logs")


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
        for tab in ("organizations", "pipeline", "profile"):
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
            self.assertNotIn(b"Certificate requests", response.data)
            self.assertNotIn(b"Delivery Logs", response.data)
            self.assertNotIn(b'href="/admin/participants"', response.data)
            self.assertNotIn(b'href="/admin/events"', response.data)
            self.assertNotIn(b'href="/admin/generator"', response.data)
        self.assertEqual(self.client.get("/admin/events").status_code, 404)
        self.assertEqual(self.client.get("/admin/generator").status_code, 404)
        self.assertEqual(self.client.get("/admin/logs").status_code, 404)
        self.assertEqual(
            self.client.get("/admin/certificate-requests").status_code, 404
        )
        self.assertEqual(self.client.post("/import").status_code, 404)
        self.assertEqual(self.client.post("/admin/check").status_code, 405)
        self.assertEqual(self.client.get("/admin/preview").status_code, 404)
        self.assertEqual(self.client.get("/organization/generator").status_code, 403)
        removed_page = self.client.get("/admin/participants")
        self.assertEqual(removed_page.status_code, 302)
        self.assertEqual(removed_page.location, "/admin/organizations")
        self.assertEqual(self.client.post("/participants/22/delete").status_code, 302)

    def test_admin_can_manage_organizations_and_participant_affiliations(self):
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        page = self.client.get("/admin/organizations")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Organizations", page.data)
        self.assertIn(
            b"College of Information and Communications Technology", page.data
        )
        self.assertIn(b"1 participant", page.data)

        con = connect(self.db_path)
        organization = con.execute(
            "SELECT id FROM organizations WHERE name=?",
            ("College of Information and Communications Technology",),
        ).fetchone()
        con.close()

        edited = self.client.post(
            f"/admin/organizations/{organization['id']}/edit",
            data={"name": "Pangasinan State University"},
        )
        self.assertEqual(edited.location, "/admin/organizations")
        con = connect(self.db_path)
        affiliation = con.execute(
            "SELECT college FROM users WHERE id=21"
        ).fetchone()["college"]
        con.close()
        self.assertEqual(affiliation, "Pangasinan State University")

        added = self.client.post(
            "/admin/organizations/add",
            data={
                "name": "Another Organization",
                "contact_name": "Org Contact",
                "contact_email": "org-contact@example.org",
            },
        )
        self.assertEqual(added.location, "/admin/organizations")
        duplicate = self.client.post(
            "/admin/organizations/add",
            data={
                "name": "another organization",
                "contact_name": "Org Contact",
                "contact_email": "another-contact@example.org",
            },
        )
        self.assertEqual(duplicate.location, "/admin/organizations")
        self.assertIn(b"already exists", self.client.get("/admin/organizations").data)

        deleted = self.client.post(
            f"/admin/organizations/{organization['id']}/delete"
        )
        self.assertEqual(deleted.location, "/admin/organizations")
        con = connect(self.db_path)
        affiliation = con.execute(
            "SELECT college FROM users WHERE id=21"
        ).fetchone()["college"]
        con.close()
        self.assertEqual(affiliation, "")

    def test_organization_application_needs_admin_approval_for_public_badge(self):
        response = self.client.get("/organizations/apply")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Apply for organization verification", response.data)

        invalid_website = self.client.post(
            "/organizations/apply",
            data={
                "name": "Example Cloud Organization",
                "contact_name": "Ari Applicant",
                "contact_email": "ari@example.org",
                "website": "javascript:alert(1)",
                "application": "Please review our organization.",
            },
        )
        self.assertEqual(invalid_website.location, "/organizations/apply")
        con = connect(self.db_path)
        count = con.execute(
            "SELECT COUNT(*) FROM organizations WHERE name=?",
            ("Example Cloud Organization",),
        ).fetchone()[0]
        con.execute(
            "UPDATE users SET college=? WHERE id=21",
            ("Example Cloud Organization",),
        )
        con.commit()
        con.close()
        self.assertEqual(count, 0)

        application = self.client.post(
            "/organizations/apply",
            data={
                "name": "Example Cloud Organization",
                "contact_name": "Ari Applicant",
                "contact_email": "ari@example.org",
                "website": "https://example.org",
                "application": "Please review our organization.",
                "status": "verified",
            },
        )
        self.assertEqual(application.location, "/organizations/apply")
        con = connect(self.db_path)
        organization = con.execute(
            "SELECT id,status FROM organizations WHERE name=?",
            ("Example Cloud Organization",),
        ).fetchone()
        con.close()
        self.assertEqual(organization["status"], "pending")
        self.assertEqual(
            self.client.get(f"/organizations/{organization['id']}").status_code,
            404,
        )
        self.assertNotIn(
            b"Participant organization verified",
            self.client.get("/verify?code=CERT-2026-SAMPLE01").data,
        )
        self.assertNotIn(
            b"Example Cloud Organization", self.client.get("/organizations").data
        )

        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        admin_page = self.client.get("/admin/organizations")
        self.assertIn(b"ari@example.org", admin_page.data)
        self.assertIn(b"Please review our organization.", admin_page.data)
        approved = self.client.post(
            f"/admin/organizations/{organization['id']}/approve"
        )
        self.assertEqual(approved.location, "/admin/organizations")
        directory = self.client.get("/organizations")
        self.assertIn(b"Example Cloud Organization", directory.data)
        self.assertIn(
            b'class="section-heading directory-page-heading"',
            directory.data,
        )
        self.assertIn(b'aria-label="Verified organization cards"', directory.data)
        self.assertIn(b'aria-label="Search organizations by name"', directory.data)
        self.assertNotIn(
            b"These organizations have been reviewed and approved by a SertiPy administrator.",
            directory.data,
        )
        self.assertIn(b'aria-label="Verified organization"', directory.data)
        self.assertIn(
            b'aria-label="Participant organization verified"',
            self.client.get("/verify?code=CERT-2026-SAMPLE01").data,
        )
        profile = self.client.get(f"/organizations/{organization['id']}")
        self.assertIn(b'aria-label="Verified organization"', profile.data)
        self.assertIn(b'class="verified-check"', profile.data)
        self.assertIn(b'class="organization-profile-actions"', profile.data)
        self.assertIn(b'class="btn public-seminar-back"', profile.data)
        self.assertIn(b'data-history-back', profile.data)
        self.assertIn(
            b'href="/organizations">Browse verified organizations</a>',
            profile.data,
        )
        self.assertIn(b'src="/static/project.js"', profile.data)
        self.assertLess(
            profile.data.index(b'class="organization-profile-actions"'),
            profile.data.index(b'class="verified-organization-profile"'),
        )

        self.client.post(f"/admin/organizations/{organization['id']}/unverify")
        self.assertEqual(
            self.client.get(f"/organizations/{organization['id']}").status_code,
            404,
        )

    def test_public_seminar_directory_lists_verified_organizations_and_open_status(
        self,
    ):
        con = connect(self.db_path)
        organization_id = con.execute(
            "SELECT organization_id FROM users WHERE email=?",
            ("organizer01@example.com",),
        ).fetchone()["organization_id"]
        participant_id = con.execute(
            "SELECT id FROM users WHERE email=?",
            ("participant1@example.com",),
        ).fetchone()["id"]
        open_seminar_id = con.execute(
            """INSERT INTO seminars(
                title,date,start_time,active,completed,organization_id
            ) VALUES(?,?,?,?,?,?)""",
            ("Directory Open Seminar", "2099-01-02", "14:00", 1, 0, organization_id),
        ).lastrowid
        completed_seminar_id = con.execute(
            """INSERT INTO seminars(
                title,date,start_time,active,completed,organization_id
            ) VALUES(?,?,?,?,?,?)""",
            ("Directory Completed Seminar", "2020-01-02", "14:00", 0, 1, organization_id),
        ).lastrowid
        con.execute(
            "INSERT INTO seminar_applications(seminar_id,user_id) VALUES(?,?)",
            (open_seminar_id, participant_id),
        )
        unverified_id = con.execute(
            "INSERT INTO organizations(name,status) VALUES(?,?)",
            ("Unverified Directory Organization", "pending"),
        ).lastrowid
        con.execute(
            """INSERT INTO seminars(
                title,date,start_time,active,completed,organization_id
            ) VALUES(?,?,?,?,?,?)""",
            ("Hidden Directory Seminar", "2099-01-02", "14:00", 1, 0, unverified_id),
        )
        con.commit()
        con.close()

        response = self.client.get("/seminars")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Directory Open Seminar", response.data)
        self.assertIn(b"Directory Completed Seminar", response.data)
        self.assertIn(b"2:00 PM PHT", response.data)
        self.assertNotIn(b"14:00 PHT", response.data)
        self.assertIn(
            b'class="seminar-directory-heading directory-page-heading"',
            response.data,
        )
        self.assertIn(b"Applications open", response.data)
        self.assertIn(
            f'href="/seminars/{open_seminar_id}/apply"'.encode(),
            response.data,
        )
        self.assertNotIn(
            f'href="/seminars/{completed_seminar_id}/apply"'.encode(),
            response.data,
        )
        self.assertNotIn(b"Hidden Directory Seminar", response.data)
        self.assertIn(b'href="/seminars"', response.data)
        self.assertIn(b"Seminars", response.data)
        self.assertIn(b'aria-label="Seminar cards"', response.data)
        self.assertIn(
            b'aria-label="Search seminars by title or organization"',
            response.data,
        )
        self.assertIn(
            b'aria-label="Filter seminars by application status"',
            response.data,
        )

        application_page = self.client.get(
            f"/seminars/{open_seminar_id}/apply"
        )
        self.assertIn(
            f'<p><a href="/organizations/{organization_id}">'.encode(),
            application_page.data,
        )
        self.assertIn(b'name="student_member_id"', application_page.data)
        self.assertIn(b'class="btn public-seminar-back"', application_page.data)
        self.assertIn(b"data-history-back", application_page.data)
        self.assertIn(b'src="/static/project.js"', application_page.data)
        self.assertLess(
            application_page.data.index(b'class="btn public-seminar-back"'),
            application_page.data.index(
                b'<section class="box public-seminar-application"'
            ),
        )

        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        participant_page = self.client.get("/seminars")
        self.assertIn(b'href="/seminars"', participant_page.data)
        open_seminar_position = participant_page.data.index(
            b"Directory Open Seminar"
        )
        open_card_start = participant_page.data.rfind(
            b'<article class="seminar-directory-card"',
            0,
            open_seminar_position,
        )
        open_card_end = participant_page.data.index(
            b"</article>", open_seminar_position
        )
        open_card = participant_page.data[open_card_start:open_card_end]
        self.assertIn(b"Application pending", open_card)
        self.assertIn(b">View application</a>", open_card)
        self.assertNotIn(b">Apply to seminar</a>", open_card)

        organization_profile = self.client.get(
            f"/organizations/{organization_id}"
        )
        self.assertIn(b"Application pending", organization_profile.data)
        self.assertIn(b">View application</a>", organization_profile.data)

    def test_applied_participant_can_view_application_after_seminar_closes(self):
        con = connect(self.db_path)
        participant_id = con.execute(
            "SELECT id FROM users WHERE email=?",
            ("participant1@example.com",),
        ).fetchone()["id"]
        organization_id = con.execute(
            "SELECT organization_id FROM users WHERE email=?",
            ("organizer01@example.com",),
        ).fetchone()["organization_id"]
        seminar_id = con.execute(
            """INSERT INTO seminars(
                title,date,start_time,active,organization_id
            ) VALUES(?,?,?,0,?)""",
            ("Closed Application Seminar", "2099-01-02", "14:00", organization_id),
        ).lastrowid
        con.execute(
            "INSERT INTO seminar_applications(seminar_id,user_id) VALUES(?,?)",
            (seminar_id, participant_id),
        )
        con.commit()
        con.close()

        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        response = self.client.get(f"/seminars/{seminar_id}/apply")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"Your application is pending review by the organization.",
            response.data,
        )

    def test_completed_participants_csv_download(self):
        con = connect(self.db_path)
        con.execute(
            "UPDATE users SET student_member_id=? WHERE id=21",
            ("PSU-2042",),
        )
        organization = con.execute(
            "SELECT organization_id FROM users WHERE email=?",
            ("organizer01@example.com",),
        ).fetchone()
        seminar = con.execute(
            "SELECT id FROM seminars WHERE organization_id=? ORDER BY id LIMIT 1",
            (organization["organization_id"],),
        ).fetchone()
        con.execute(
            """INSERT OR REPLACE INTO seminar_applications(
                seminar_id,user_id,status,attended
            ) VALUES(?,21,'approved',1)""",
            (seminar["id"],),
        )
        con.commit()
        con.close()

        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        response = self.client.get(
            f"/organization/seminars/{seminar['id']}/completed.csv"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/csv")
        self.assertIn(b"name,email,student_member_id,organization", response.data)
        self.assertIn(b"Juan dela Cruz", response.data)
        self.assertIn(b"PSU-2042", response.data)

    def test_certificate_request_workflow_is_retired_and_preserves_existing_rows(self):
        con = connect(self.db_path)
        organization_id = con.execute(
            "SELECT organization_id FROM users WHERE email=?",
            ("organizer01@example.com",),
        ).fetchone()["organization_id"]
        seminar_id = con.execute(
            """INSERT INTO seminars(title,date,organization_id,completed)
            VALUES(?,?,?,1)""",
            ("Archived Request Seminar", "2026-12-10", organization_id),
        ).lastrowid
        application_id = con.execute(
            """INSERT INTO seminar_applications(seminar_id,user_id,status,attended)
            VALUES(?,21,'approved',1)""",
            (seminar_id,),
        ).lastrowid
        request_id = con.execute(
            "INSERT INTO certificate_requests(application_id) VALUES(?)",
            (application_id,),
        ).lastrowid
        con.commit()
        con.close()

        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        seminar_page = self.client.get(f"/organization/seminars/{seminar_id}")
        self.assertEqual(seminar_page.status_code, 200)
        self.assertNotIn(b"Certificate requests", seminar_page.data)
        self.assertEqual(
            self.client.get("/organization/certificate-requests").status_code,
            404,
        )
        self.assertEqual(
            self.client.post(f"/organization/seminars/{seminar_id}/certificates").status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/organization/certificate-requests/{request_id}/approve"
            ).status_code,
            404,
        )

        self.assertEqual(
            self.client.post(
                f"/organization/seminars/{seminar_id}/applications/"
                f"{application_id}/attendance",
                data={"attended": "no"},
            ).status_code,
            302,
        )

        self.client.post("/logout")
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        self.assertEqual(
            self.client.get("/admin/certificate-requests").status_code, 404
        )
        self.assertEqual(
            self.client.post(
                f"/admin/certificate-requests/{request_id}/create"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/admin/certificate-requests/{request_id}/send"
            ).status_code,
            404,
        )
        con = connect(self.db_path)
        preserved_request = con.execute(
            "SELECT id,status FROM certificate_requests WHERE id=?",
            (request_id,),
        ).fetchone()
        con.close()
        self.assertEqual(preserved_request["status"], "requested")

    def test_participant_cannot_manage_organizations(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        self.assertEqual(self.client.get("/admin/organizations").status_code, 403)
        self.assertEqual(self.client.get("/organization/participants").status_code, 403)
        self.assertEqual(self.client.get("/organization/logs").status_code, 403)
        self.assertEqual(self.client.get("/organization/applications/1").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/admin/organizations/add", data={"name": "Restricted"}
            ).status_code,
            403,
        )

    def test_organization_can_view_applicant_and_only_its_delivered_certificates(self):
        con = connect(self.db_path)
        con.execute(
            "UPDATE users SET student_member_id=? WHERE id=21",
            ("PSU-2042",),
        )
        organization_id = con.execute(
            "SELECT organization_id FROM users WHERE email=?",
            ("organizer01@example.com",),
        ).fetchone()["organization_id"]
        other_organization_id = con.execute(
            """INSERT INTO organizations(name,status)
            VALUES('Applicant Details Other Org','verified')"""
        ).lastrowid
        seminar_ids = {}
        for key, title, owner_id in (
            ("first", "Owned Seminar One", organization_id),
            ("second", "Owned Seminar Two", organization_id),
            ("failed", "Owned Failed Seminar", organization_id),
            ("simulated", "Owned Simulated Seminar", organization_id),
            ("other", "Other Organization Seminar", other_organization_id),
            ("legacy", "Owned Archived Request Seminar", organization_id),
        ):
            seminar_ids[key] = con.execute(
                """INSERT INTO seminars(title,date,organization_id)
                VALUES(?,?,?)""",
                (title, "2026-12-10", owner_id),
            ).lastrowid

        application_id = con.execute(
            """INSERT INTO seminar_applications(seminar_id,user_id,status,attended)
            VALUES(?,21,'approved',1)""",
            (seminar_ids["first"],),
        ).lastrowid
        legacy_application_id = con.execute(
            """INSERT INTO seminar_applications(seminar_id,user_id,status,attended)
            VALUES(?,21,'approved',1)""",
            (seminar_ids["legacy"],),
        ).lastrowid
        certificate_statuses = (
            ("CERT-ORG-EARNED-1", "first", "Sent"),
            ("CERT-ORG-EARNED-2", "second", "Sent"),
            ("CERT-ORG-FAILED", "failed", "Failed"),
            ("CERT-ORG-SIMULATED", "simulated", "Simulated"),
            ("CERT-OTHER-ORG-EARNED", "other", "Sent"),
            ("CERT-ORG-LEGACY-PENDING", "legacy", "Sent"),
        )
        certificate_ids = {}
        for code, seminar_key, delivery_status in certificate_statuses:
            certificate_ids[code] = con.execute(
                "INSERT INTO certificates(code,user_id,seminar_id) VALUES(?,?,?)",
                (code, 21, seminar_ids[seminar_key]),
            ).lastrowid
            con.execute(
                "INSERT INTO deliveries(certificate_id,status) VALUES(?,?)",
                (certificate_ids[code], delivery_status),
            )
        con.execute(
            """INSERT INTO certificate_requests(application_id,certificate_id,status)
            VALUES(?,?,'requested')""",
            (
                legacy_application_id,
                certificate_ids["CERT-ORG-LEGACY-PENDING"],
            ),
        )
        con.commit()
        con.close()

        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        seminar_page = self.client.get(f"/organization/seminars/{seminar_ids['first']}")
        applicants_page = self.client.get("/organization/participants")
        for page in (seminar_page, applicants_page):
            self.assertIn(
                f'href="/organization/applications/{application_id}"'.encode(),
                page.data,
            )
        details = self.client.get(f"/organization/applications/{application_id}")
        self.assertEqual(details.status_code, 200)
        self.assertIn(b"Juan dela Cruz", details.data)
        self.assertIn(b"participant1@example.com", details.data)
        self.assertIn(b"PSU-2042", details.data)
        self.assertIn(b"Student/Member ID: PSU-2042", applicants_page.data)
        self.assertIn(b"Certificates earned from Pangasinan Digital Learning Hub", details.data)
        self.assertIn(b"CERT-ORG-EARNED-1", details.data)
        self.assertIn(b"CERT-ORG-EARNED-2", details.data)
        for hidden_code in (
            b"CERT-ORG-FAILED",
            b"CERT-ORG-SIMULATED",
            b"CERT-OTHER-ORG-EARNED",
            b"CERT-ORG-LEGACY-PENDING",
        ):
            self.assertNotIn(hidden_code, details.data)
        with patch("services.certificate.get_qr", return_value=None):
            preview = self.client.get(
                "/organization/certificates/CERT-ORG-EARNED-1/preview"
            )
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.mimetype, "application/pdf")
        self.assertTrue(preview.data.startswith(b"%PDF"))
        self.assertEqual(
            self.client.get(
                "/organization/certificates/CERT-OTHER-ORG-EARNED/preview"
            ).status_code,
            404,
        )

        con = connect(self.db_path)
        other_application_id = con.execute(
            "INSERT INTO seminar_applications(seminar_id,user_id) VALUES(?,21)",
            (seminar_ids["other"],),
        ).lastrowid
        con.commit()
        con.close()
        self.assertEqual(
            self.client.get(
                f"/organization/applications/{other_application_id}"
            ).status_code,
            404,
        )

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
                    "student_member_id": "PSU-2042",
                    "seminar_id": "1",
                    "sandbox": "on",
                },
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/admin/organizations")
        deliver_mock.assert_called_once()
        setup_mock.assert_called_once()

        setup_url = setup_mock.call_args[0][2]
        token = parse_qs(urlsplit(setup_url).query)["token"][0]
        con = connect(self.db_path)
        user = con.execute(
            "SELECT id,name,email,student_member_id FROM users WHERE email=?",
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
        self.assertEqual(user["student_member_id"], "PSU-2042")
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
            "If that email belongs to an active account",
            self.client.get("/password-setup").get_data(as_text=True),
        )

        with patch("routes.auth.send_password_setup") as unknown_mock:
            self.client.post(
                "/password-setup", data={"email": "missing@example.com"}
            )
        unknown_mock.assert_not_called()

    def test_batch_generator_steps_and_attendee_csv_template(self):
        seminar_id = self.complete_sample_seminar()
        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        page = self.client.get("/organization/generator")
        self.assertIn(
            b'method="post" action="/organization/generator/import"',
            page.data,
        )
        self.assertIn(b'data-check-url="/organization/generator/check"', page.data)
        self.assertIn(b'data-preview-url="/organization/generator/preview"', page.data)
        self.assertIn(b"Events", page.data)
        self.assertIn(b"Batch Generator", page.data)
        self.assertIn(f'value="{seminar_id}"'.encode(), page.data)
        self.assertNotIn(b'value="1"', page.data)
        self.assertEqual(
            self.client.post(
                "/organization/generator/import",
                data={
                    "seminar_id": "1",
                    "file": (io.BytesIO(b"name,email\nForeign,foreign@example.com\n"), "attendees.csv"),
                },
                content_type="multipart/form-data",
            ).status_code,
            404,
        )
        self.assertIn(b'name="csrf"', page.data)
        self.assertNotIn(b'Download CSV template', page.data)
        step_one = page.data.index(b'id="step-1-title"')
        step_two = page.data.index(b'id="step-2-title"')
        step_three = page.data.index(b'id="step-3-title"')
        self.assertLess(step_one, step_two)
        self.assertLess(step_two, step_three)
        self.assertIn(b'name="seminar_id" id="event"', page.data)
        self.assertNotIn(b'<select name="seminar_id"', page.data)
        self.assertNotIn(b"Choose seminar and certificate design", page.data)
        self.assertNotIn(b"No seminars available", page.data)
        self.assertIn(b'name="signatory1_name"', page.data)
        self.assertIn(b'name="signatory2_title"', page.data)
        self.assertIn(b'<button id="generate" type="submit" disabled>', page.data)
        self.assertIn(b'id="step-3-state"', page.data)
        self.assertIn(b'href="/organization/participants">View participants</a>', page.data)
        script = self.client.get("/static/js/upload.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn(b'fetch(form.dataset.checkUrl', script.data)
        self.assertIn(b'XMLHttpRequest()', script.data)
        self.assertIn(b'progress.value = 100', script.data)
        self.assertNotIn(b'progress.removeAttribute("value")', script.data)
        self.assertIn(b'template: template.value', script.data)
        self.assertIn(b'signatory2_title: signatoryInputs[3].value', script.data)
        template = self.client.get("/static/downloads/attendee-template.csv")
        self.assertEqual(template.status_code, 200)
        self.assertIn(
            b'"name","email","student_member_id","organization"', template.data
        )
        self.assertNotIn(b"student_id", template.data)
    def test_sample_pdf_preview_uses_editor_template(self):
        seminar_id = self.complete_sample_seminar()
        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        with patch("routes.organization.make_pdf", return_value=b"%PDF-preview") as make_pdf_mock:
            response = self.client.get(
                f"/organization/generator/preview?seminar_id={seminar_id}&template=Custom+wording+for+%7Bevent_title%7D"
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
        seminar_id = self.complete_sample_seminar()
        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        with patch("routes.organization.deliver") as deliver_mock:
            response = self.client.post(
                "/organization/generator/import",
                data={
                    "seminar_id": str(seminar_id),
                    "template": "for participating in {event_title}",
                    "signatory1_name": "Alex Smith",
                    "signatory1_title": "Dean",
                    "signatory2_name": "Jamie Lee",
                    "signatory2_title": "Organizer",
                    "sandbox": "on",
                    "file": (
                        io.BytesIO(
                            b"name,email,student_member_id,organization\n"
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
            FROM seminars WHERE id=?""",
            (seminar_id,),
        ).fetchone()
        certificate = con.execute(
            "SELECT code FROM certificates WHERE seminar_id=? AND user_id=("
            "SELECT id FROM users WHERE email='taylor@example.com')",
            (seminar_id,),
        ).fetchone()
        participant = con.execute(
            "SELECT student_member_id FROM users WHERE email=?",
            ("taylor@example.com",),
        ).fetchone()
        con.close()
        self.assertEqual(
            tuple(signatories),
            ("Alex Smith", "Dean", "Jamie Lee", "Organizer"),
        )
        self.assertIsNotNone(certificate)
        self.assertEqual(participant["student_member_id"], "ST-55")
        self.assertEqual(
            self.client.get(f"/api/certificates/{certificate['code']}").status_code,
            404,
        )
        con = connect(self.db_path)
        con.execute(
            "INSERT INTO deliveries(certificate_id,status) "
            "SELECT id,'Sent' FROM certificates WHERE code=?",
            (certificate["code"],),
        )
        con.commit()
        con.close()
        self.assertEqual(
            self.client.get(f"/api/certificates/{certificate['code']}").status_code,
            200,
        )

    def test_import_ajax_returns_json_and_preserves_flash_message(self):
        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        response = self.client.post(
            "/organization/generator/import",
            data={},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {"redirect": "/organization/generator", "success": False},
        )
        page = self.client.get("/organization/generator")
        self.assertIn(b"Choose a completed seminar and a CSV file.", page.data)

    def test_participant_pages(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        for url in ("/", "/applications", "/certificates", "/verify", "/profile"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"/static/landing.css", response.data)
            self.assertEqual(response.data.count(b'src="/static/landing.js"'), 1)
            header = response.data.split(b"</header>", 1)[0]
            self.assertIn(b'class="participant-menu"', header)
            self.assertIn(b"Open participant navigation", header)
            for label in (
                b"Dashboard",
                b"My Applications",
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
                self.assertIn(b'name="student_member_id"', response.data)
                self.assertIn(b'name="college"', response.data)
            if url == "/certificates":
                self.assertIn(b"My certificates", response.data)
                self.assertIn(b'href="/certificates" class="on"', response.data)
                self.assertIn(b'class="certificate-preview-trigger"', response.data)
            if url == "/applications":
                self.assertIn(b"My applications", response.data)
                self.assertIn(b'href="/applications" class="on"', response.data)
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
        self.assertIn(b"Upcoming seminars", dashboard)
        self.assertIn(b'href="/seminars">Browse all seminars</a>', dashboard)
        self.assertEqual(self.client.get("/events").status_code, 404)

    def test_public_pages_load_navigation_script_once(self):
        for url in ("/", "/seminars", "/organizations", "/organizations/apply", "/verify"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data.count(b'src="/static/landing.js"'), 1)

    def test_participant_applications_page_lists_statuses_and_view_links(self):
        con = connect(self.db_path)
        participant_id = con.execute(
            "SELECT id FROM users WHERE email=?",
            ("participant1@example.com",),
        ).fetchone()["id"]
        organization_id = con.execute(
            "SELECT organization_id FROM users WHERE email=?",
            ("organizer01@example.com",),
        ).fetchone()["organization_id"]
        seminar_ids = {}
        for title, status in (
            ("Pending Application Page Seminar", "pending"),
            ("Approved Application Page Seminar", "approved"),
        ):
            seminar_id = con.execute(
                """INSERT INTO seminars(
                    title,date,start_time,active,organization_id
                ) VALUES(?,?,?,0,?)""",
                (title, "2099-01-02", "14:00", organization_id),
            ).lastrowid
            seminar_ids[status] = seminar_id
            con.execute(
                """INSERT INTO seminar_applications(seminar_id,user_id,status)
                VALUES(?,?,?)""",
                (seminar_id, participant_id, status),
            )
        con.commit()
        con.close()

        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        response = self.client.get("/applications")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Pending Application Page Seminar", response.data)
        self.assertIn(b"Approved Application Page Seminar", response.data)
        self.assertIn(b"Application pending", response.data)
        self.assertIn(b"Application approved", response.data)
        self.assertIn(b'aria-label="Filter applications by status"', response.data)
        self.assertIn(b'value="pending"', response.data)
        self.assertIn(b'value="approved"', response.data)
        self.assertIn(b"View application", response.data)
        for seminar_id in seminar_ids.values():
            self.assertIn(
                f'href="/seminars/{seminar_id}/apply"'.encode(),
                response.data,
            )

        pending_page = self.client.get(
            f"/seminars/{seminar_ids['pending']}/apply"
        )
        self.assertIn(
            b"Your application is pending review by the organization.",
            pending_page.data,
        )
        approved_page = self.client.get(
            f"/seminars/{seminar_ids['approved']}/apply"
        )
        self.assertIn(
            b"Your application was approved.",
            approved_page.data,
        )

        self.client.post(
            "/login",
            data={"email": "organizer01@example.com", "password": "Test1234!"},
        )
        self.assertEqual(self.client.get("/applications").status_code, 403)

    def test_participant_dashboard_lists_open_seminars_not_already_applied_to(self):
        con = connect(self.db_path)
        participant_id = con.execute(
            "SELECT id FROM users WHERE email=?",
            ("participant1@example.com",),
        ).fetchone()["id"]
        organization_id = con.execute(
            "SELECT organization_id FROM users WHERE email=?",
            ("organizer01@example.com",),
        ).fetchone()["organization_id"]
        con.execute("UPDATE seminars SET active=0")
        seminar_ids = {}
        for day, title in (
            ("2099-01-01", "Dashboard applied seminar"),
            ("2099-01-02", "Dashboard seminar one"),
            ("2099-01-03", "Dashboard seminar two"),
            ("2099-01-04", "Dashboard seminar three"),
            ("2099-01-05", "Dashboard seminar four"),
        ):
            seminar_ids[title] = con.execute(
                """INSERT INTO seminars(
                    title,date,start_time,active,organization_id
                ) VALUES(?,?,?,1,?)""",
                (title, day, "14:00", organization_id),
            ).lastrowid
        con.execute(
            """INSERT INTO seminars(
                title,date,start_time,active,organization_id
            ) VALUES(?,?,?,0,?)""",
            ("Dashboard closed seminar", "2099-01-02", "10:00", organization_id),
        )
        con.execute(
            """INSERT INTO seminars(
                title,date,start_time,active,completed,organization_id
            ) VALUES(?,?,?,1,1,?)""",
            ("Dashboard completed seminar", "2099-01-02", "11:00", organization_id),
        )
        con.execute(
            "INSERT INTO seminar_applications(seminar_id,user_id) VALUES(?,?)",
            (seminar_ids["Dashboard applied seminar"], participant_id),
        )
        con.commit()
        con.close()

        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Dashboard seminar one", response.data)
        self.assertIn(b"Dashboard seminar two", response.data)
        self.assertIn(b"Dashboard seminar three", response.data)
        self.assertNotIn(b"Dashboard applied seminar", response.data)
        self.assertNotIn(b"Dashboard seminar four", response.data)
        self.assertNotIn(b"Dashboard closed seminar", response.data)
        self.assertNotIn(b"Dashboard completed seminar", response.data)
        self.assertIn(b"2:00 PM PHT", response.data)

    def test_public_registration_is_disabled(self):
        response = self.client.get("/register")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/login")
        login_page = self.client.get(response.location)
        self.assertIn(b"Create a participant account when applying", login_page.data)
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
            self.assertIn(b'data-sample-email="admin1@example.com"', local.data)
            self.assertIn(b'data-sample-email="participant1@example.com"', local.data)
            self.assertIn(b'data-sample-email="organizer01@example.com"', local.data)
            self.assertIn(b"Microsoft Azure (Demo)", local.data)
            self.assertIn(b'data-sample-password="Test1234!"', local.data)
            self.assertIn(b"/static/js/sample-login.js", local.data)
            self.assertNotIn(b'action="/login/demo"', local.data)
            organization_login = self.client.post(
                "/login",
                data={
                    "email": "organizer01@example.com",
                    "password": "Test1234!",
                },
            )
        self.assertEqual(organization_login.status_code, 302)
        self.assertEqual(organization_login.location, "/")
        self.assertEqual(self.client.get("/organization/dashboard").status_code, 200)

        with self.client.session_transaction() as browser_session:
            browser_session.clear()
        with patch.dict(os.environ, {"RENDER": "true"}):
            deployed = self.client.get("/login")
        self.assertNotIn(b"data-sample-email", deployed.data)
        self.assertNotIn(b"data-sample-password", deployed.data)
        self.assertEqual(self.client.post("/login/demo").status_code, 404)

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
            'attachment; filename="Azure_Fundamentals.pdf"',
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
            'inline; filename="Azure_Fundamentals.pdf"',
        )
        self.assertEqual(make_pdf_mock.call_args.args[3], "CERT-2026-SAMPLE01")

    def test_certificate_cards_offer_preview_and_actions(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        with patch.dict(os.environ, {"SIGNATORY": ""}):
            certificates = self.client.get("/certificates").data
        self.assertNotIn(
            b"Preview and download certificates issued for your seminars.",
            certificates,
        )
        self.assertIn(b'class="certificate-preview-trigger"', certificates)
        self.assertIn(b'class="app-modal certificate-preview-dialog"', certificates)
        self.assertIn(
            b'aria-label="Preview of the issued certificate for Cybersecurity Awareness"',
            certificates,
        )
        self.assertIn(
            b'aria-label="Search certificates by seminar, organization, or code"',
            certificates,
        )
        self.assertIn(
            b'class="certificates-heading directory-page-heading"',
            certificates,
        )
        self.assertIn(
            b'class="certificate-results-list directory-results-scroll"',
            certificates,
        )
        self.assertIn(
            b'data-lazy-src="/certificates/CERT-2026-SAMPLE03/preview#zoom=page-fit"',
            certificates,
        )
        self.assertIn(
            b'title="Issued certificate for Cybersecurity Awareness"',
            certificates,
        )
        self.assertNotIn(b"certificate-template-paper", certificates)
        self.assertIn(b'aria-label="Exit certificate preview"', certificates)
        self.assertIn(b'class="btn certificate-verify-button"', certificates)
        self.assertIn(b'download="Cybersecurity_Awareness.pdf"', certificates)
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

    def test_organization_dashboard_adds_google_calendar_links(self):
        self.client.post(
            "/login",
            data={
                "email": "organizer01@example.com",
                "password": "Test1234!",
            },
        )
        dashboard = self.client.get("/organization/dashboard?month=2027-01")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b'organization-calendar', dashboard.data)
        self.assertIn(b'organization-calendar-event', dashboard.data)

    def test_profile_is_available_in_participant_navigation(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        response = self.client.get("/profile")
        self.assertEqual(response.status_code, 200)
        participant_nav = response.data.split(b'<nav class="participant-nav"', 1)[1].split(b"</nav>", 1)[0]
        self.assertNotIn(b'href="/events"', participant_nav)
        self.assertIn(b'href="/organizations"', participant_nav)
        self.assertIn(b'href="/profile" class="on"', participant_nav)
        self.assertIn(b"Your profile", response.data)
        self.assertNotIn(
            b"View and update the details linked to your seminar certificates.",
            response.data,
        )

    def test_participant_profile_update_and_validation(self):
        self.assertEqual(self.client.get("/profile").location, "/login")
        self.client.post("/login", data={"email": "participant1@example.com", "password": "Test1234!"})

        updated = {
            "name": "Juan Updated",
            "email": "juan.updated@example.com",
            "student_member_id": "PSU-2042",
            "college": "Information Technology",
        }
        response = self.client.post("/profile", data=updated)
        self.assertEqual(response.status_code, 302)
        profile = self.client.get("/profile")
        for key in ("name", "email", "college"):
            self.assertIn(updated[key].encode(), profile.data)
        self.assertIn(b'name="student_member_id"', profile.data)
        self.assertEqual(profile.data.count(b"Your profile has been updated."), 1)
        con = connect(self.db_path)
        participant = con.execute(
            "SELECT name,email,college,student_member_id FROM users WHERE email=?",
            ("juan.updated@example.com",),
        ).fetchone()
        con.close()
        self.assertEqual(participant["name"], "Juan Updated")
        self.assertEqual(participant["college"], "Information Technology")
        self.assertEqual(participant["student_member_id"], "PSU-2042")

        response = self.client.post(
            "/profile",
            data={
                "name": "Juan Updated",
                "email": "juan.updated@example.com",
                "college": "Information Technology",
                "student_member_id": "X" * 101,
            },
        )
        self.assertEqual(response.location, "/profile")
        self.assertIn(
            b"Student/Member ID to 100",
            self.client.get("/profile").data,
        )

        response = self.client.post("/profile", data={
            "name": "Invalid",
            "email": "admin1@example.com",
            "student_member_id": "OTHER",
            "college": "Other",
        })
        self.assertEqual(response.status_code, 302)
        profile = self.client.get("/profile")
        self.assertIn(b"juan.updated@example.com", profile.data)
        self.assertIn(b"That email is already in use", profile.data)

        self.client.post("/login", data={"email": "admin1@example.com", "password": "Test1234!"})
        self.assertEqual(self.client.get("/profile").status_code, 403)

    def test_participant_signature_is_removed_and_application_needs_no_signature(self):
        con = connect(self.db_path)
        organization_id = con.execute(
            "SELECT id FROM organizations WHERE status='verified' LIMIT 1"
        ).fetchone()["id"]
        seminar_id = con.execute(
            """INSERT INTO seminars(
                title,date,hours,start_time,organization_id,active
            ) VALUES('No Signature Needed','2099-01-10',2,'14:00',?,1)""",
            (organization_id,),
        ).lastrowid
        con.commit()
        con.close()

        response = self.client.post(
            f"/seminars/{seminar_id}/apply",
            data={
                "name": "No Signature Applicant",
                "email": "no.signature@example.com",
                "password": "TestPassword123!",
                "confirm_password": "TestPassword123!",
                "student_member_id": "PSU-APPLY-22",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, f"/seminars/{seminar_id}/apply")

        profile = self.client.get("/profile")
        self.assertEqual(profile.status_code, 200)
        self.assertNotIn(b"participant signature", profile.data.lower())
        self.assertEqual(
            self.client.post(
                "/profile/signature",
                data={"signature_data": "data:image/png;base64,unused"},
            ).status_code,
            404,
        )

        con = connect(self.db_path)
        application = con.execute(
            """SELECT a.status,u.role,u.student_member_id
            FROM seminar_applications a
            JOIN users u ON u.id=a.user_id
            WHERE a.seminar_id=? AND u.email=?""",
            (seminar_id, "no.signature@example.com"),
        ).fetchone()
        con.close()
        self.assertEqual(application["status"], "pending")
        self.assertEqual(application["role"], "participant")
        self.assertEqual(application["student_member_id"], "PSU-APPLY-22")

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
        self.assertNotIn(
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
