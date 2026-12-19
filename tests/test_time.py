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
from routes.common import format_philippines_time, format_seminar_time
from services import certificate, mailer
from services.password_setup import TOKEN_LIFETIME, consume_password_setup_token, find_password_setup_user, issue_password_setup_token
from scripts.seed import seed

ROW = {"name": " ana  cruz ", "email": "ANA@x.com"}

class TimeFormattingTests(unittest.TestCase):
    def test_seminar_time_displays_in_12_hour_format(self):
        self.assertEqual(format_seminar_time("14:05"), "2:05 PM")
        self.assertEqual(format_seminar_time("00:00"), "12:00 AM")
        self.assertEqual(format_seminar_time("12:30"), "12:30 PM")
        self.assertEqual(format_seminar_time("09:00:00"), "9:00 AM")

    def test_missing_seminar_time_displays_as_empty(self):
        self.assertEqual(format_seminar_time(""), "")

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
