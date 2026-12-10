"""Participant routes."""

import os
import re
import sqlite3
from datetime import date
from flask import Response, abort, flash, g, redirect, request, url_for
from services.certificate import (
    fill,
    format_event_date,
    make_pdf,
    signatories_from_record,
)
from routes.common import CERTS, q, page

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

def init(app):
    def participant_dashboard(code=""):
        certs = q(CERTS + " WHERE u.id=? ORDER BY s.date DESC", g.user["id"])
        verification_cert = (
            g.db.execute(CERTS + " WHERE c.code=?", (code,)).fetchone() if code else None
        )
        return page(
            "dashboard",
            certs=certs,
            hours=sum(c["hours"] for c in certs),
            code=code,
            verification_cert=verification_cert,
        )

    @app.route("/")
    def home():
        if not g.user:
            return page("landing")
        if g.user["role"] == "admin":
            return redirect("/admin/generator")
        certs = []
        default_signatory = os.getenv("SIGNATORY") or "Seminar Organizer"
        for row in q(CERTS + " WHERE u.id=? ORDER BY s.date DESC", g.user["id"]):
            cert = dict(row)
            cert["signatories"] = signatories_from_record(cert) or [
                {"name": default_signatory, "title": "Authorized signatory"}
            ]
            cert["preview_text"] = fill(
                cert["template"]
                or "for actively participating in {event_title}, held on {event_date}",
                {
                    "participant_name": cert["name"],
                    "email": cert["email"],
                    "event_title": cert["title"],
                    "event_date": format_event_date(cert["date"]),
                    "certificate_code": cert["code"],
                },
            )
            cert["verify_url"] = url_for("verify", code=cert["code"], _external=True)
            certs.append(cert)
        return page(
            "dashboard",
            certs=certs,
            hours=sum(c["hours"] for c in certs),
        )

    @app.route("/profile", methods=["GET", "POST"])
    def profile():
        if not g.user:
            return redirect("/login")
        if g.user["role"] != "participant":
            abort(403)
        if request.method == "POST":
            name, email, college = (
                request.form.get(key, "").strip()
                for key in ("name", "email", "college")
            )
            email = email.lower()
            if (not name or len(name) > 120 or len(email) > 254
                    or not EMAIL_PATTERN.fullmatch(email) or len(college) > 160):
                flash("Enter a name and valid email. Keep your details within the field limits.", "error")
                return redirect("/profile")
            try:
                g.db.execute(
                    "UPDATE users SET name=?,email=?,college=? WHERE id=?",
                    (name, email, college, g.user["id"]),
                )
                g.db.commit()
            except sqlite3.IntegrityError:
                g.db.rollback()
                flash("That email is already in use by another account.", "error")
                return redirect("/profile")
            flash("Your profile has been updated.", "success")
            return redirect("/profile")
        return page("profile")

    @app.route("/events")
    def events():
        return page("events", seminars=q("SELECT * FROM seminars ORDER BY date DESC"))

    @app.route("/verify")
    def verify():
        code = request.args.get("code", "").strip().upper()
        cert = g.db.execute(CERTS + " WHERE c.code=?", (code,)).fetchone()
        if g.user and g.user["role"] == "participant":
            if code:
                return redirect(url_for("home", code=code, _anchor="verify-code"))
            return redirect(url_for("home", _anchor="verify-code"))
        return page("landing", code=code, cert=cert, verify_only=True)

    def certificate_response(code, disposition):
        cert = g.db.execute(CERTS + " WHERE c.code=?", (code,)).fetchone()
        if not cert:
            abort(404)
        if not g.user or (
            g.user["role"] != "admin" and g.user["id"] != cert["user_id"]
        ):
            abort(403)
        link = url_for("verify", code=code, _external=True)
        response = Response(
            make_pdf(
                cert["name"],
                cert["title"],
                cert["date"],
                code,
                link,
                cert["template"],
                cert["email"],
                signatories=signatories_from_record(cert),
            ),
            mimetype="application/pdf",
        )
        response.headers["Content-Disposition"] = (
            f'{disposition}; filename="sertipy-certificate.pdf"'
        )
        return response

    @app.route("/certificates/<code>.pdf")
    def download(code):
        return certificate_response(code, "attachment")

    @app.route("/certificates/<code>/preview")
    def certificate_preview(code):
        return certificate_response(code, "inline")
