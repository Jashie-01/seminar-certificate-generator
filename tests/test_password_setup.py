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
