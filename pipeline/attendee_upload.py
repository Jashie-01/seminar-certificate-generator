"""Convert supported attendee uploads into the existing CSV pipeline input."""

import csv
import io
import zlib
from pathlib import Path
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from pipeline.stages import PipelineError


def attendee_upload_to_csv(content, filename):
    extension = Path(filename or "").suffix.casefold()
    if extension == ".csv":
        return content.decode("utf-8-sig")
    if extension != ".xlsx":
        raise PipelineError("Upload a .csv or .xlsx file.")

    workbook = None
    try:
        workbook = load_workbook(
            io.BytesIO(content),
            read_only=True,
            data_only=True,
        )
        sheet = (
            workbook["Attendees"]
            if "Attendees" in workbook.sheetnames
            else workbook.active
        )
        rows = iter(sheet.iter_rows(values_only=True))
        indexes = {}
        for row in rows:
            headers = [
                str(value).strip().casefold() if value is not None else ""
                for value in row
            ]
            if "name" in headers and "email" in headers:
                indexes = {
                    "name": headers.index("name"),
                    "email": headers.index("email"),
                }
                if "organization" in headers:
                    indexes["organization"] = headers.index("organization")
                break

        if not indexes:
            raise PipelineError(
                "Header row not found. Expected Name and Email columns."
            )

        output = io.StringIO(newline="")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(("name", "email", "organization"))
        for row in rows:
            values = {
                name: (
                    str(row[index]).strip()
                    if index < len(row) and row[index] is not None
                    else ""
                )
                for name, index in indexes.items()
            }
            attendee = (
                values.get("name", ""),
                values.get("email", ""),
                values.get("organization", ""),
            )
            if not any(attendee):
                continue
            writer.writerow(attendee)
        return output.getvalue()
    except PipelineError:
        raise
    except (
        BadZipFile,
        InvalidFileException,
        OSError,
        ParseError,
        ValueError,
        KeyError,
        IndexError,
        zlib.error,
    ) as exc:
        raise PipelineError(
            "The Excel file could not be read. Upload a valid .xlsx workbook."
        ) from exc
    finally:
        if workbook is not None:
            workbook.close()
