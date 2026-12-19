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

class DomainModelTests(unittest.TestCase):
    def test_participant_normalizes_identity_and_exposes_user_values(self):
        participant = Participant(
            "  ana   cruz ",
            " ANA@EXAMPLE.COM ",
            " PSU ",
            " PSU-2042 ",
        )
        self.assertEqual(
            participant.to_user_values(),
            ("Ana Cruz", "ana@example.com", "PSU", "PSU-2042"),
        )
        self.assertEqual(participant.email_key, "ana@example.com")
        self.assertEqual(participant.student_member_id, "PSU-2042")

    def test_participant_student_member_id_is_optional_and_bounded(self):
        participant = Participant("Ana", "ana@example.com")
        self.assertEqual(participant.student_member_id, "")
        with self.assertRaises(ValueError):
            Participant("Ana", "ana@example.com", student_member_id="X" * 101)

    def test_participant_requires_name_and_email(self):
        with self.assertRaises(ValueError):
            Participant("", "ana@example.com")
        with self.assertRaises(ValueError):
            Participant("Ana", "")

    def test_certificate_code_generation_retries_collisions(self):
        participant = Participant("Ana", "ana@example.com")
        used_codes = {f"CERT-{date.today().year}-ABC123"}
        with patch(
            "models.certificate.secrets.token_hex",
            side_effect=["ABC123", "ABC123", "DEF456"],
        ) as token_hex:
            certificate = Certificate.issue(participant, 1, used_codes)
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
