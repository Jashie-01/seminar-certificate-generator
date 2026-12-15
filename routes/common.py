"""Shared helpers for all routes."""

from datetime import date, datetime, timedelta, timezone
from functools import wraps
from flask import abort, current_app, g, jsonify, render_template, request

CERTS = """SELECT c.code,u.name,u.id user_id,u.email,c.id cert_id,s.title,s.date,s.hours,s.template,
 s.signatory1_name,s.signatory1_title,s.signatory2_name,s.signatory2_title FROM certificates c
 JOIN users u ON u.id=c.user_id JOIN seminars s ON s.id=c.seminar_id"""

PHILIPPINES_TIMEZONE = timezone(timedelta(hours=8), "PHT")


def format_philippines_time(value):
    if not value:
        return "Not recorded"
    timestamp = datetime.fromisoformat(str(value))
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    local_time = timestamp.astimezone(PHILIPPINES_TIMEZONE)
    hour = local_time.strftime("%I").lstrip("0")
    return (
        f"{local_time:%b %d, %Y}, {hour}:"
        f"{local_time:%M:%S %p} PHT"
    )


def parse_seminar(data):
    title = str(data.get("title", "")).strip()
    if not title:
        raise ValueError("Title is required")
    try:
        day = date.fromisoformat(str(data.get("date", ""))).isoformat()
        hours = float(data.get("hours") or 4)
    except (ValueError, TypeError):
        raise ValueError("Use a YYYY-MM-DD date and a numeric number of hours")
    if not 0 < hours <= 100:
        raise ValueError("Hours must be above 0 and at most 100")
    return title, day, hours


def parse_signatories(data):
    fields = []
    signatories = []
    for number in (1, 2):
        name = str(data.get(f"signatory{number}_name", "") or "").strip()
        title = str(data.get(f"signatory{number}_title", "") or "").strip()
        if len(name) > 60 or len(title) > 60:
            raise ValueError("Signatory names and titles must be 60 characters or fewer.")
        if bool(name) != bool(title):
            raise ValueError(f"Enter both a name and title for signatory {number}.")
        if number == 2 and name and not fields[0]:
            raise ValueError("Add signatory 1 before signatory 2.")
        fields.extend((name, title))
        if name:
            signatories.append({"name": name, "title": title})
    return tuple(fields), signatories


def admin_only(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user or g.user["role"] != "admin":
            if request.path.startswith("/api/"):
                return jsonify(error="Admin login required"), 403
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def q(sql, *args):
    return g.db.execute(sql, args).fetchall()


def absolute_url(path):
    base_url = current_app.config.get("PUBLIC_BASE_URL")
    if not base_url:
        if not (current_app.testing or current_app.debug):
            raise RuntimeError("Set PUBLIC_BASE_URL to send password setup links.")
        base_url = request.host_url.rstrip("/")
    return f"{base_url}{path}"


PAGES = {
    "landing": "landing",
    "login": "auth",
    "password_setup": "password_setup",
    "dashboard": "participant/dashboard",
    "certificates": "participant/certificates",
    "participant_verify": "participant/verify",
    "profile": "participant/profile",
    "events": "events",
    "verify": "verify",
    "participants": "admin/participants",
    "admin_profile": "admin/profile",
    "admin_signatures": "admin/signatures",
    "pipeline": "admin/pipeline",
    "generator": "admin/generator",
    "logs": "admin/logs",
    "architecture": "architecture",
    "compare": "compare",
}


def page(view, **data):
    return render_template(PAGES[view] + ".html", view=view, **data)
