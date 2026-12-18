import io
import os
import tempfile
import unittest

from app import create_app
from db import connect
from scripts.seed import seed
from services.csv_formatter import CsvFormatError, CsvFormatter


class CsvFormatterTests(unittest.TestCase):
    def setUp(self):
        self.formatter = CsvFormatter()

    def test_formats_headers_names_emails_and_duplicate_rows(self):
        result = self.formatter.format(
            " Full Name ; E-mail ; School ; Student ID\n"
            "  jANE DOE ; JANE@EXAMPLE.COM ; PSU ; 23-LN-4999 \n"
            "Jane Doe; jane@example.com; Duplicate; DUP-1\n"
            " \n"
        )

        self.assertEqual(
            result["cleaned_csv"],
            "name,email,organization,student_id\n"
            "Jane Doe,jane@example.com,PSU,23-LN-4999\n",
        )
        self.assertEqual(result["rows_in"], 3)
        self.assertEqual(result["rows_out"], 1)
        self.assertTrue(any("Renamed" in change for change in result["changes"]))
        self.assertTrue(any("duplicate" in change for change in result["changes"]))
        self.assertTrue(any("blank row" in change for change in result["changes"]))
        self.assertTrue(any("Trimmed spaces" in change for change in result["changes"]))

        tab_result = self.formatter.format(
            "name\temail\torganization\nJane Doe\tjane@example.com\tPSU\n"
        )
        self.assertEqual(tab_result["rows_out"], 1)
        self.assertEqual(
            tab_result["cleaned_csv"],
            "name,email,organization,student_id\n"
            "Jane Doe,jane@example.com,PSU,\n",
        )

    def test_student_id_header_alias_is_normalized_and_value_is_trimmed(self):
        result = self.formatter.format(
            "name,email,organization,Student-ID\n"
            "Jane Doe,jane@example.com,PSU, PSU-001 \n"
        )

        self.assertEqual(
            result["cleaned_csv"],
            "name,email,organization,student_id\n"
            "Jane Doe,jane@example.com,PSU,PSU-001\n",
        )
        self.assertIn(
            "Renamed the student ID column to student_id.", result["changes"]
        )

    def test_raises_for_empty_csv_or_missing_required_columns(self):
        for text in ("", "organization\nPSU\n", "Full Name\nJane Doe\n"):
            with self.subTest(text=text):
                with self.assertRaises(CsvFormatError):
                    self.formatter.format(text)

    def test_header_only_csv_returns_zero_rows_and_canonical_header(self):
        result = self.formatter.format("name,email\n")

        self.assertEqual(
            result["cleaned_csv"], "name,email,organization,student_id\n"
        )
        self.assertEqual(result["rows_in"], 0)
        self.assertEqual(result["rows_out"], 0)
        self.assertIn("Added a blank organization column.", result["changes"])


class CsvFormatterRouteTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.directory.name, "test.db")
        connection = connect(self.db_path)
        seed(connection)
        connection.close()
        self.client = create_app(self.db_path, testing=True).test_client()

    def tearDown(self):
        self.directory.cleanup()

    def test_format_route_requires_admin_and_returns_formatted_csv(self):
        form_data = {
            "file": (io.BytesIO(b"Full Name,E-mail\njANE DOE,JANE@EXAMPLE.COM\n"), "attendees.csv")
        }
        forbidden = self.client.post(
            "/admin/format",
            data=form_data,
            content_type="multipart/form-data",
        )
        self.assertEqual(forbidden.status_code, 403)

        self.client.post(
            "/login",
            data={"email": "admin1@example.com", "password": "Test1234!"},
        )
        response = self.client.post(
            "/admin/format",
            data={
                "file": (
                    io.BytesIO(
                        b"Full Name,E-mail\njANE DOE,JANE@EXAMPLE.COM\n"
                    ),
                    "attendees.csv",
                )
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["cleaned_csv"],
            "name,email,organization,student_id\nJane Doe,jane@example.com,,\n",
        )
        self.assertEqual(response.get_json()["rows_in"], 1)


if __name__ == "__main__":
    unittest.main()
