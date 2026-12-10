import os, tempfile, unittest
from unittest.mock import patch
import requests
from app import create_app
from db import connect
from pipeline.stages import (
    Acquire,
    Validate,
    Clean,
    Process,
    Store,
    PipelineError,
    InvalidRowError,
)
from services import certificate
from scripts.seed import seed

ROW = {"name": " ana  cruz ", "email": "ANA@x.com"}


class StageTests(unittest.TestCase):
    def test_acquire(self):
        self.assertEqual(len(Acquire().run("name,email\nA,a@x.com\n")), 1)
        self.assertEqual(Acquire().run("name,email\n"), [])
        with self.assertRaises(PipelineError):
            Acquire().run("wrong\n1\n")

    def test_validate(self):
        stage = Validate()
        self.assertEqual(len(stage.run([ROW, {"name": "", "email": "bad"}])), 1)
        self.assertEqual(stage.run([]), [])
        with self.assertRaises(InvalidRowError):
            stage.check({"name": "A", "email": "bad"})

    def test_clean_and_process(self):
        rows = Clean().run([ROW, ROW])
        self.assertEqual(
            rows,
            [
                {
                    "name": "Ana Cruz",
                    "email": "ana@x.com",
                    "college": "",
                    "student_id": "",
                }
            ],
        )
        self.assertEqual(Clean().run([]), [])
        self.assertTrue(Process().run(rows)[0]["code"].startswith("CERT-"))
        self.assertEqual(Process().run([]), [])

    def test_store_skips_duplicates(self):
        con = connect(":memory:")
        seed(con)
        rows = Process().run(Clean().run([ROW]))
        self.assertEqual(len(Store(con, 1).run(rows)), 1)
        self.assertEqual(Store(con, 1).run(rows), [])
        self.assertEqual(Store(con, 1).run([]), [])
        con.close()


class WebTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        path = os.path.join(self.dir.name, "t.db")
        con = connect(path)
        seed(con)
        con.close()
        self.client = create_app(path, testing=True).test_client()

    def tearDown(self):
        self.dir.cleanup()

    def test_api(self):
        body = {"title": "T", "date": "2026-12-01"}
        self.assertEqual(self.client.get("/api/seminars").status_code, 200)
        self.assertEqual(self.client.post("/api/seminars", json=body).status_code, 403)
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        self.assertEqual(self.client.post("/api/seminars", json=body).status_code, 201)
        self.assertEqual(self.client.put("/api/seminars/1", json={}).status_code, 400)
        self.assertEqual(self.client.delete("/api/seminars/1").status_code, 204)
        self.assertEqual(self.client.get("/api/seminars/1").status_code, 404)

    def test_resend_all(self):
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        with patch.dict(os.environ, {"BREVO_API_KEY": ""}):
            self.assertEqual(self.client.post("/resend").status_code, 302)
        self.assertEqual(self.client.get("/admin/logs").status_code, 200)

    def test_landing_has_no_nav(self):
        home = self.client.get("/")
        self.assertNotIn(b"<nav>", home.data)
        self.assertIn(b"/static/landing.css", home.data)
        self.assertIn(b'<span class="brand-name">SertiPy</span></a>', home.data)
        self.assertNotIn(b'class="brand-context"', home.data)
        self.assertIn(b'class="landing-footer"', home.data)
        for url in ("/login", "/register", "/verify"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"/static/landing.css", response.data)
            if url in ("/login", "/register"):
                self.assertNotIn(b'class="landing-footer"', response.data)
            else:
                self.assertIn(b'class="landing-footer"', response.data)

    def test_admin_pages_edit_delete(self):
        self.client.post(
            "/login", data={"email": "admin1@example.com", "password": "Test1234!"}
        )
        for tab in ("events", "participants", "generator", "logs", "pipeline"):
            response = self.client.get(f"/admin/{tab}")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(b"/static/landing.css", response.data)
            header = response.data.split(b"</header>", 1)[0]
            self.assertNotIn(b"<details>", header)
            self.assertIn(b'action="/logout"', header)
        self.assertEqual(self.client.post("/seminars/1/delete").status_code, 302)
        self.assertEqual(self.client.post("/participants/22/delete").status_code, 302)

    def test_participant_pages(self):
        self.client.post(
            "/login",
            data={"email": "participant1@example.com", "password": "Test1234!"},
        )
        for url in ("/", "/events", "/verify"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"/static/landing.css", response.data)
            header = response.data.split(b"</header>", 1)[0]
            self.assertIn(b'class="participant-menu"', header)
            self.assertIn(b"Open participant navigation", header)
            for label in (b"Dashboard", b"My Certificates", b"Verify Code", b"Events"):
                self.assertIn(label, header)
            self.assertIn(b'action="/logout"', header)

    def test_verify(self):
        valid = self.client.get("/verify?code=CERT-2026-SAMPLE01")
        self.assertIn(b'data-view="landing"', valid.data)
        self.assertIn(b'action="/verify#verify"', valid.data)
        self.assertIn(b'class="verification-controls"', valid.data)
        self.assertIn(b'class="verification-result-icon"', valid.data)
        self.assertIn(b"visually-hidden", valid.data)
        self.assertIn(b"Juan dela Cruz", valid.data)

        invalid = self.client.get("/verify?code=CERT-2026-UNKNOWN")
        self.assertIn(b"verification-result--invalid", invalid.data)
        self.assertIn(b"CERT-2026-UNKNOWN", invalid.data)
        self.assertIn(b"No certificate has the code", invalid.data)
        self.assertIn(b'role="alert"', invalid.data)

        lowercase = self.client.get("/verify?code=cert-2026-sample01")
        self.assertIn(b"Certificate verified.", lowercase.data)


class ExternalApiTests(unittest.TestCase):
    def test_qr_failure_still_makes_pdf(self):
        certificate._fetch_qr.cache_clear()
        with patch("services.certificate.requests.get", side_effect=requests.Timeout):
            pdf = certificate.make_pdf(
                "A " * 60, "T", "2026-12-01", "CT-1", "http://x/v"
            )
        self.assertTrue(pdf.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
