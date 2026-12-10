"""PDF certificate with a goQR verification code."""

import io, os
from functools import lru_cache
import requests
from fpdf import FPDF

FONT_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "static", "fonts")
)


@lru_cache(maxsize=256)
def _fetch_qr(link):
    res = requests.get(
        "https://api.qrserver.com/v1/create-qr-code/",
        params={"size": "200x200", "data": link},
        timeout=5,
    )
    res.raise_for_status()
    return res.content


def get_qr(link):
    try:
        return _fetch_qr(link)
    except requests.RequestException:
        return None  # certificate still works with the printed link


def fit_size(pdf, text, size, width):
    """Recursion: shrink the font until text fits (base case: fits or size 12)."""
    pdf.set_font("Inter", "B", size)
    if size <= 12 or pdf.get_string_width(text) <= width:
        return size
    return fit_size(pdf, text, size - 2, width)


def latin(text):
    return text.encode("latin-1", "replace").decode("latin-1")


def fill(template, values):
    """Mail merge: replace each {placeholder}."""
    for key, value in values.items():
        template = template.replace("{" + key + "}", str(value))
    return template


def make_pdf(
    name,
    title,
    date,
    code,
    link,
    template="for attending {event_title} on {event_date}",
    email="",
):
    pdf = FPDF("L", "mm", "A4")
    pdf.add_font("Inter", "", os.path.join(FONT_DIR, "Inter-Regular.ttf"))
    pdf.add_font("Inter", "B", os.path.join(FONT_DIR, "Inter-Bold.ttf"))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_draw_color(12, 41, 214)
    pdf.set_line_width(2)
    pdf.rect(10, 10, 277, 190)
    pdf.image(
        os.path.join(os.path.dirname(__file__), "..", "static", "logo.png"),
        x=20,
        y=18,
        w=28,
    )

    def line(y, text, size, bold=""):
        pdf.set_font("Inter", bold, size)
        pdf.set_xy(20, y)
        pdf.cell(257, 12, latin(text), align="C")

    line(32, os.getenv("ORG_NAME") or "Pangasinan State University", 16)
    line(52, "Certificate of Participation", 34, "B")
    line(75, "is presented to", 14)
    line(92, name, fit_size(pdf, latin(name), 40, 240), "B")
    pdf.set_font("Inter", "", 15)
    pdf.set_xy(35, 118)
    pdf.multi_cell(
        227,
        9,
        latin(
            fill(
                template,
                {
                    "participant_name": name,
                    "email": email,
                    "event_title": title,
                    "event_date": date,
                    "certificate_code": code,
                },
            )
        ),
        align="C",
    )
    line(165, os.getenv("SIGNATORY") or "Seminar Organizer", 14, "B")
    qr = get_qr(link)
    if qr:
        pdf.image(io.BytesIO(qr), x=245, y=158, w=32)
    line(184, f"Code {code}. Verify at {link}", 9)
    return bytes(pdf.output())
