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


def fit_size(pdf, text, size, width, style="B", minimum=12):
    """Recursion: shrink the font until text fits or reaches its minimum size."""
    pdf.set_font("Inter", style, size)
    if size <= minimum or pdf.get_string_width(text) <= width:
        return size
    return fit_size(pdf, text, max(minimum, size - 2), width, style, minimum)


def latin(text):
    return text.encode("latin-1", "replace").decode("latin-1")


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


def draw_certificate_accent(pdf):
    pdf.set_draw_color(226, 232, 240)
    pdf.set_line_width(0.3)
    for offset in range(8):
        x = 210 + offset * 8
        pdf.line(x, 12, x + 18, 68)

    pdf.set_fill_color(35, 86, 255)
    pdf.polygon(
        [
            (254, 10),
            (287, 10),
            (287, 200),
            (240, 200),
            (270, 170),
            (243, 139),
            (275, 108),
            (246, 78),
            (277, 47),
        ],
        style="F",
    )
    pdf.set_fill_color(242, 193, 78)
    pdf.polygon([(239, 99), (259, 78), (270, 89), (250, 110)], style="F")
    pdf.polygon([(247, 200), (287, 200), (287, 175), (274, 162)], style="F")
    pdf.polygon([(260, 19), (270, 29), (260, 39), (250, 29)], style="F")

    pdf.set_draw_color(203, 213, 225)
    pdf.set_line_width(0.6)
    pdf.rect(10, 10, 277, 190)
    pdf.set_draw_color(35, 86, 255)
    pdf.set_line_width(2)
    pdf.line(18, 24, 18, 55)
    pdf.set_draw_color(242, 193, 78)
    pdf.set_line_width(1)
    pdf.line(22, 24, 22, 55)


def make_pdf(
    name,
    title,
    date,
    code,
    link,
    template="for attending {event_title} on {event_date}",
    email="",
    signatories=None,
):
    if signatories and len(signatories) > 2:
        raise ValueError("Certificates support at most two signatories.")

    pdf = FPDF("L", "mm", "A4")
    pdf.add_font("Inter", "", os.path.join(FONT_DIR, "Inter-Regular.ttf"))
    pdf.add_font("Inter", "B", os.path.join(FONT_DIR, "Inter-Bold.ttf"))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    draw_certificate_accent(pdf)
    pdf.image(
        os.path.join(os.path.dirname(__file__), "..", "static", "logo.png"),
        x=27,
        y=18,
        w=26,
    )

    def line(y, text, size, bold="", x=20, width=215, align="C"):
        pdf.set_font("Inter", bold, size)
        pdf.set_xy(x, y)
        pdf.cell(width, 12, latin(text), align=align)

    content_x, content_width = 25, 205
    line(28, os.getenv("ORG_NAME") or "Pangasinan State University", 14, x=53, width=170)
    line(48, "CERTIFICATE", 30, "B", content_x, content_width)
    line(65, "OF PARTICIPATION", 13, "B", content_x, content_width)
    line(82, "is presented to", 13, x=content_x, width=content_width)
    line(
        96,
        name,
        fit_size(pdf, latin(name), 38, content_width - 8),
        "B",
        content_x,
        content_width,
    )
    pdf.set_font("Inter", "", 13)
    pdf.set_xy(content_x, 117)
    pdf.multi_cell(
        content_width,
        8,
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
    signatory_y = max(153, min(pdf.get_y() + 8, 164))

    def draw_signatory(x, width, signatory, y):
        name = latin(signatory["name"])
        title = latin(signatory["title"])
        pdf.set_draw_color(51, 65, 85)
        pdf.set_line_width(0.35)
        pdf.line(x, y, x + width, y)
        name_size = fit_size(pdf, name, 14, width - 4, minimum=8)
        pdf.set_font("Inter", "B", name_size)
        pdf.set_xy(x, y + 2)
        pdf.cell(width, 7, name, align="C")
        title_size = fit_size(pdf, title, 11, width - 4, style="", minimum=8)
        pdf.set_font("Inter", "", title_size)
        pdf.set_xy(x, y + 9)
        pdf.cell(width, 7, title, align="C")

    if signatories:
        positions = [(65, 125)] if len(signatories) == 1 else [(32, 95), (128, 95)]
        for signatory, (x, width) in zip(signatories, positions):
            draw_signatory(x, width, signatory, signatory_y)
    else:
        line(
            signatory_y + 5,
            os.getenv("SIGNATORY") or "Seminar Organizer",
            14,
            "B",
            content_x,
            content_width,
        )

    pdf.set_fill_color(255, 255, 255)
    pdf.set_draw_color(203, 213, 225)
    pdf.set_line_width(0.5)
    pdf.rect(245, 153, 38, 40, style="DF")
    qr = get_qr(link)
    if qr:
        pdf.image(io.BytesIO(qr), x=249, y=157, w=30)
    line(186, f"Code {code}. Verify at {link}", 8, x=20, width=215)
    return bytes(pdf.output())
