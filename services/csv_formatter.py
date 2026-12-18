"""Normalize attendee CSV files for the certificate generator."""

import csv
import io


class CsvFormatError(ValueError):
    """Raised when an attendee CSV cannot be formatted."""


class CsvFormatter:
    HEADERS = ("name", "email", "organization", "student_id")
    HEADER_ALIASES = {
        "name": "name",
        "full name": "name",
        "email": "email",
        "e-mail": "email",
        "organization": "organization",
        "school": "organization",
        "student_id": "student_id",
        "student id": "student_id",
        "student-id": "student_id",
    }

    def format(self, text):
        if not text or not text.strip():
            raise CsvFormatError("The CSV file is empty.")

        delimiter = self._detect_delimiter(text)
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        try:
            headers = next(reader)
        except StopIteration:
            raise CsvFormatError("The CSV file is empty.")

        header_indexes = {}
        for index, value in enumerate(headers):
            normalized = value.strip().casefold()
            target = self.HEADER_ALIASES.get(normalized)
            if target and target not in header_indexes:
                header_indexes[target] = index

        if "name" not in header_indexes or "email" not in header_indexes:
            raise CsvFormatError("The CSV must include a name and email column.")

        changes = []
        trimmed_cells = sum(1 for value in headers if value != value.strip())
        if headers[header_indexes["name"]].strip().casefold() != "name":
            changes.append("Renamed the name column to name.")
        if headers[header_indexes["email"]].strip().casefold() != "email":
            changes.append("Renamed the email column to email.")
        if "organization" not in header_indexes:
            changes.append("Added a blank organization column.")
        elif (
            headers[header_indexes["organization"]].strip().casefold()
            != "organization"
        ):
            changes.append("Renamed the organization column to organization.")
        if "student_id" not in header_indexes:
            changes.append("Added a blank student_id column.")
        elif (
            headers[header_indexes["student_id"]].strip().casefold()
            != "student_id"
        ):
            changes.append("Renamed the student ID column to student_id.")

        rows_in = 0
        rows_out = []
        seen_emails = set()
        blank_rows = 0
        duplicate_rows = 0
        name_changes = 0
        email_changes = 0

        for row in reader:
            rows_in += 1
            if not row or not any(value.strip() for value in row):
                blank_rows += 1
                continue

            name_index = header_indexes["name"]
            email_index = header_indexes["email"]
            raw_name = self._cell(row, name_index)
            raw_email = self._cell(row, email_index)
            raw_organization = (
                self._cell(row, header_indexes["organization"])
                if "organization" in header_indexes
                else ""
            )
            raw_student_id = (
                self._cell(row, header_indexes["student_id"])
                if "student_id" in header_indexes
                else ""
            )
            trimmed_cells += sum(
                1
                for value in (
                    raw_name,
                    raw_email,
                    raw_organization,
                    raw_student_id,
                )
                if value != value.strip()
            )
            name = raw_name.strip()
            email = raw_email.strip().lower()
            organization = raw_organization.strip()
            student_id = raw_student_id.strip()

            if not name or not email:
                changes.append(
                    f"Skipped row {rows_in + 1} because its name or email is blank."
                )
                continue

            titled_name = name.title()
            if titled_name != name:
                name_changes += 1
            if email != self._cell(row, email_index).strip():
                email_changes += 1

            if email in seen_emails:
                duplicate_rows += 1
                continue
            seen_emails.add(email)
            rows_out.append((titled_name, email, organization, student_id))

        output = io.StringIO(newline="")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(self.HEADERS)
        writer.writerows(rows_out)

        if blank_rows:
            changes.append(f"Removed {blank_rows} blank row(s).")
        if trimmed_cells:
            changes.append(f"Trimmed spaces in {trimmed_cells} cell(s).")
        if duplicate_rows:
            changes.append(f"Removed {duplicate_rows} duplicate email row(s).")
        if name_changes:
            changes.append(f"Title-cased {name_changes} name(s).")
        if email_changes:
            changes.append(f"Lowercased {email_changes} email address(es).")

        return {
            "cleaned_csv": output.getvalue(),
            "rows_in": rows_in,
            "rows_out": len(rows_out),
            "changes": changes,
        }

    @staticmethod
    def _cell(row, index):
        return row[index] if index < len(row) else ""

    @staticmethod
    def _detect_delimiter(text):
        sample = text[:8192]
        try:
            return csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
        except csv.Error:
            first_line = next(
                (line for line in sample.splitlines() if line.strip()), ""
            )
            return max((",", ";", "\t"), key=first_line.count)
