"""PDF certificate with a goQR verification code."""

import io, os
from datetime import date as date_class
from functools import lru_cache
from PIL import Image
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


def fit_size(pdf, text, size, width, style="B", minimum=12):
    """Recursion: shrink the font until text fits or reaches its minimum size."""
    pdf.set_font("Inter", style, size)
    if size <= minimum or pdf.get_string_width(text) <= width:
        return size
    return fit_size(pdf, text, max(minimum, size - 2), width, style, minimum)


def latin(text):
    return text.encode("latin-1", "replace").decode("latin-1")


def format_event_date(value):
    value = str(value or "")
    try:
        event_date = date_class.fromisoformat(value)
    except ValueError:
        return value
    return f"{event_date:%B} {event_date.day}, {event_date:%Y}"


def fill(template, values):
    """Mail merge: replace each {placeholder}."""
    for key, value in values.items():
        template = template.replace("{" + key + "}", str(value))
    return template


def signatories_from_record(record):
    signatories = []
    for number in (1, 2):
        name = (record[f"signatory{number}_name"] or "").strip()
        title = (record[f"signatory{number}_title"] or "").strip()
        if name and title:
            signatories.append({"name": name, "title": title})
    return signatories


def default_signatories():
    return [
        {
            "name": os.getenv("SIGNATORY") or "Seminar Organizer",
            "title": "Authorized signatory",
        }
    ]


def draw_certificate_accent(pdf):
    pdf.set_fill_color(242, 193, 78)
    pdf.set_draw_color(242, 193, 78)
    pdf.polygon(
        [
            (0, 0), (57, 0), (53, 12), (48, 27), (42, 45),
            (35, 67), (28, 91), (22, 117), (17, 143),
            (13, 169), (10, 190), (9, 210), (0, 210),
        ],
        fill=True,
        style="F",
    )
    pdf.polygon(
        [
            (297, 45), (294, 61), (290, 78), (285, 100),
            (279, 123), (272, 147), (263, 171), (253, 190),
            (240, 210), (297, 210),
        ],
        fill=True,
        style="F",
    )

    pdf.set_fill_color(35, 86, 255)
    pdf.set_draw_color(35, 86, 255)
    pdf.polygon(
        [
            (0, 0), (50, 0), (46, 12), (41, 27), (35, 45),
            (29, 67), (23, 91), (18, 117), (14, 143),
            (10, 169), (8, 190), (7, 210), (0, 210),
        ],
        fill=True,
        style="F",
    )
    pdf.polygon(
        [
            (297, 52), (294, 68), (290, 84), (286, 104),
            (280, 126), (273, 149), (265, 172), (255, 191),
            (245, 210), (297, 210),
        ],
        fill=True,
        style="F",
    )


def make_pdf(
    name,
    title,
    date,
    code,
    link,
    template="for actively participating in {event_title}, held on {event_date}",
    email="",
    signatories=None,
    signature_pngs=None,
    certificate_type="participation",
):
    if signatories and len(signatories) > 2:
        raise ValueError("Certificates support at most two signatories.")
    if certificate_type not in {"participation", "appearance"}:
        raise ValueError("Unsupported certificate type.")

    certificate_heading = (
        "OF APPEARANCE"
        if certificate_type == "appearance"
        else "OF PARTICIPATION"
    )
    certificate_template = (
        "for attending {event_title}, held on {event_date}"
        if certificate_type == "appearance"
        else template
    )

    pdf = FPDF("L", "mm", "A4")
    pdf.add_font("Inter", "", os.path.join(FONT_DIR, "Inter-Regular.ttf"))
    pdf.add_font("Inter", "B", os.path.join(FONT_DIR, "Inter-Bold.ttf"))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    draw_certificate_accent(pdf)
    pdf.image(
        os.path.join(os.path.dirname(__file__), "..", "static", "logo.png"),
        x=254,
        y=14,
        w=32,
    )

    def line(
        y,
        text,
        size,
        style="",
        x=18,
        width=170,
        height=8,
        align="C",
        spacing=0,
    ):
        pdf.set_font("Inter", style, size)
        pdf.set_char_spacing(spacing)
        pdf.set_xy(x, y)
        pdf.cell(width, height, latin(text), align=align)
        pdf.set_char_spacing(0)

    content_x, content_width = 49, 198
    line(24, "CERTIFICATE", 48, "B", content_x, content_width, 22)
    line(
        46,
        certificate_heading,
        17,
        x=content_x,
        width=content_width,
        height=10,
        spacing=0.4,
    )
    line(
        70,
        "Proudly presented to",
        12,
        x=content_x,
        width=content_width,
        height=7,
    )
    name_size = fit_size(
        pdf,
        latin(name),
        60,
        content_width - 4,
        "B",
        minimum=25,
    )
    line(
        87,
        name,
        name_size,
        "B",
        content_x,
        content_width,
        25,
    )
    name_line_width = min(
        content_width * 0.8,
        pdf.get_string_width(latin(name)) + 26,
    )
    name_line_x = content_x + (content_width - name_line_width) / 2
    pdf.set_draw_color(17, 24, 39)
    pdf.set_line_width(0.3)
    pdf.line(name_line_x, 115, name_line_x + name_line_width, 115)
    pdf.set_font("Inter", "", 14)
    pdf.set_xy(content_x, 124)
    pdf.multi_cell(
        content_width,
        7,
        latin(
            fill(
                certificate_template,
                {
                    "participant_name": name,
                    "email": email,
                    "event_title": title,
                    "event_date": format_event_date(date),
                    "certificate_code": code,
                },
            )
        ),
        align="C",
    )
    content_bottom = pdf.get_y()
    signatory_y = max(163, min(content_bottom + 12, 168))

    def draw_signatory(x, width, signatory, y):
        name = latin(signatory["name"])
        title = latin(signatory["title"])
        name_size = fit_size(pdf, name, 16, width - 4, style="", minimum=10)
        pdf.set_font("Inter", "", name_size)
        pdf.set_xy(x, y)
        pdf.cell(width, 6, name, align="C")
        pdf.set_draw_color(17, 24, 39)
        pdf.set_line_width(0.3)
        pdf.line(x, y + 7, x + width, y + 7)
        title_size = fit_size(pdf, title, 10, width - 4, style="", minimum=8)
        pdf.set_font("Inter", "", title_size)
        pdf.set_xy(x, y + 8.5)
        pdf.cell(width, 6, title, align="C")

    active_signatories = signatories or default_signatories()
    positions = (
        [(104, 88)]
        if len(active_signatories) == 1
        else [(58, 82), (157, 82)]
    )
    for signatory, (x, width) in zip(active_signatories, positions):
        signature_png = (signature_pngs or {}).get(
            signatory["name"].strip().casefold()
        )
        available_height = min(12, signatory_y - content_bottom - 4)
        if signature_png and available_height > 0:
            with Image.open(io.BytesIO(signature_png)) as signature:
                signature_ratio = signature.width / signature.height
            signature_height = min(
                available_height, 42 / signature_ratio
            )
            signature_width = signature_height * signature_ratio
            pdf.image(
                io.BytesIO(signature_png),
                x=x + (width - signature_width) / 2,
                y=signatory_y - signature_height - 2,
                w=signature_width,
                h=signature_height,
            )
        draw_signatory(x, width, signatory, signatory_y)

    qr = get_qr(link)
    if qr:
        pdf.image(io.BytesIO(qr), x=20, y=177, w=22)
        footer = f"Code {code}. Scan QR to verify."
    else:
        footer = f"Code {code}. Enter this code on SertiPy's Verify page."
    footer_size = fit_size(pdf, latin(footer), 10, content_width - 4, minimum=8)
    line(
        195,
        footer,
        footer_size,
        x=49,
        width=content_width,
        height=7,
        align="C",
    )
    return bytes(pdf.output())
