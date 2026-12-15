import io, os, sqlite3, tempfile, unittest
from datetime import date
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import requests
from PIL import Image, ImageDraw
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

    def test_certificate_of_appearance_uses_attendance_wording(self):
        with patch("services.certificate.FPDF") as pdf_class, patch(
            "services.certificate.get_qr", return_value=None
        ):
            pdf_mock = pdf_class.return_value
            pdf_mock.get_string_width.return_value = 0
            pdf_mock.get_y.return_value = 150
            pdf_mock.output.return_value = b"%PDF-test"
            output = certificate.make_pdf(
                "Juan dela Cruz",
                "Python Seminar",
                "2026-12-01",
                "CERT-1",
                "http://example.test/verify",
                template="for actively participating in {event_title}",
                certificate_type="appearance",
            )

        cell_texts = [
            call.args[2]
            for call in pdf_mock.cell.call_args_list
            if len(call.args) > 2
        ]
        body_texts = [
            call.args[2]
            for call in pdf_mock.multi_cell.call_args_list
            if len(call.args) > 2
        ]
        self.assertTrue(output.startswith(b"%PDF"))
        self.assertIn("OF APPEARANCE", cell_texts)
        self.assertTrue(
            any("for attending Python Seminar, held on December 1, 2026" in text
                for text in body_texts)
        )

    def test_certificate_rejects_unknown_certificate_type(self):
        with self.assertRaises(ValueError):
            certificate.make_pdf(
                "Juan dela Cruz",
                "Python Seminar",
                "2026-12-01",
                "CERT-1",
                "http://example.test/verify",
                certificate_type="unknown",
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

    def test_signatures_are_centered_above_their_matching_signatories(self):
        signature = Image.new("RGBA", (160, 40), (0, 0, 0, 0))
        ImageDraw.Draw(signature).line((5, 35, 155, 5), fill=(15, 23, 42, 255), width=4)
        image_buffer = io.BytesIO()
        signature.save(image_buffer, format="PNG")
        signature_png = image_buffer.getvalue()

        with patch("services.certificate.FPDF") as pdf_class, patch(
            "services.certificate.get_qr", return_value=None
        ):
            pdf_mock = pdf_class.return_value
            pdf_mock.get_string_width.return_value = 10
            pdf_mock.get_y.return_value = 150
            pdf_mock.output.return_value = b"%PDF-test"
            output = certificate.make_pdf(
                "Juan dela Cruz",
                "Python Seminar",
                "2026-12-01",
                "CT-1",
                "http://x/v",
                signatories=[
                    {"name": "Alex Smith", "title": "Dean"},
                    {"name": "Jamie Lee", "title": "Organizer"},
                ],
                signature_pngs={
                    "alex smith": signature_png,
                    "jamie lee": signature_png,
                },
            )

        self.assertTrue(output.startswith(b"%PDF"))
        signature_calls = [
            call
            for call in pdf_mock.image.call_args_list
            if isinstance(call.args[0], io.BytesIO)
        ]
        self.assertEqual(len(signature_calls), 2)
        self.assertEqual(
            [
                call.kwargs["x"] + call.kwargs["w"] / 2
                for call in signature_calls
            ],
            [99, 198],
        )
        for call in signature_calls:
            self.assertLessEqual(call.kwargs["h"], 9)
            self.assertAlmostEqual(
                call.kwargs["y"] + call.kwargs["h"] + 2, 163
            )

    def test_certificate_pdf_embeds_a_valid_signature_png(self):
        signature = Image.new("RGBA", (160, 40), (0, 0, 0, 0))
        ImageDraw.Draw(signature).line((5, 35, 155, 5), fill=(15, 23, 42, 255), width=4)
        image_buffer = io.BytesIO()
        signature.save(image_buffer, format="PNG")

        with patch("services.certificate.get_qr", return_value=None):
            pdf = certificate.make_pdf(
                "Juan dela Cruz",
                "Python Seminar",
                "2026-12-01",
                "CT-1",
                "http://x/v",
                signatories=[
                    {"name": "Seminar Organizer", "title": "Authorized signatory"}
                ],
                signature_pngs={
                    "seminar organizer": image_buffer.getvalue()
                },
            )

        self.assertTrue(pdf.startswith(b"%PDF"))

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
        con.executemany(
            "INSERT INTO signatory_signatures(name,signature_png) VALUES(?,?)",
            [
                ("Alex Smith", b"alex-signature-png"),
                ("Jamie Lee", b"jamie-signature-png"),
            ],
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
        self.assertEqual(
            pdf_mock.call_args.kwargs["signature_pngs"],
            {
                "alex smith": b"alex-signature-png",
                "jamie lee": b"jamie-signature-png",
            },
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
        self.assertIn(
            'href="http://example.test/password-setup"',
            email_payload["htmlContent"],
        )
        self.assertIn(
            "Set or reset password",
            email_payload["htmlContent"],
        )
        self.assertIn('href="http://example.test/login"', email_payload["htmlContent"])
        self.assertIn(
            "Copy and paste this link",
            email_payload["htmlContent"],
        )
        self.assertIn('align="center"', email_payload["htmlContent"])
        self.assertIn("word-break:break-all", email_payload["htmlContent"])
        self.assertEqual(
            email_payload["attachment"][0]["name"], "CERT-2026-SAMPLE01.pdf"
        )

    def test_password_setup_email_has_button_and_escaped_fallback_url(self):
        setup_url = "https://example.test/set-password?token=abc&source=email"
        with patch.dict(
            os.environ,
            {"BREVO_API_KEY": "test-key", "SENDER_EMAIL": "noreply@example.test"},
        ), patch("services.mailer.requests.post") as request_mock:
            status, reason = mailer.send_password_setup(
                "ana@example.test", "Ana & <B>", setup_url
            )

        self.assertEqual((status, reason), ("Sent", ""))
        email_payload = request_mock.call_args.kwargs["json"]
        html_content = email_payload["htmlContent"]
        self.assertIn("Set your password", html_content)
        self.assertIn(
            'href="https://example.test/set-password?token=abc&amp;source=email"',
            html_content,
        )
        self.assertIn(
            "https://example.test/set-password?token=abc&amp;source=email",
            html_content,
        )
        self.assertIn("Ana &amp; &lt;B&gt;", html_content)
        self.assertIn('align="center"', html_content)
        self.assertIn("word-break:break-all", html_content)


if __name__ == "__main__":
    unittest.main()
