"""Shared helpers for all routes."""

from datetime import date
from functools import wraps
from flask import abort, current_app, g, jsonify, render_template, request

CERTS = """SELECT c.code,u.name,u.id user_id,u.email,c.id cert_id,s.title,s.date,s.hours,s.template FROM certificates c
 JOIN users u ON u.id=c.user_id JOIN seminars s ON s.id=c.seminar_id"""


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
    "register": "auth",
    "password_setup": "password_setup",
    "dashboard": "participant/dashboard",
    "profile": "participant/profile",
    "events": "events",
    "participants": "admin/participants",
    "pipeline": "admin/pipeline",
    "generator": "admin/generator",
    "logs": "admin/logs",
}


def page(view, **data):
    return render_template(PAGES[view] + ".html", view=view, **data)
