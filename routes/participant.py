"""Participant routes."""

import re
import sqlite3
from datetime import date
from flask import Response, abort, flash, g, redirect, request, url_for
from services.certificate import make_pdf
from routes.common import CERTS, q, page

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

def init(app):
    @app.route("/")
    def home():
        if not g.user:
            return page("landing")
        if g.user["role"] == "admin":
            return redirect("/admin/generator")
        certs = q(CERTS + " WHERE u.id=? ORDER BY s.date DESC", g.user["id"])
        return page("dashboard", certs=certs, hours=sum(c["hours"] for c in certs))

    @app.route("/profile", methods=["GET", "POST"])
    def profile():
        if not g.user:
            return redirect("/login")
        if g.user["role"] != "participant":
            abort(403)
        if request.method == "POST":
            name, email, student_id, college = (
                request.form.get(key, "").strip()
                for key in ("name", "email", "student_id", "college")
            )
            email = email.lower()
            if (not name or len(name) > 120 or len(email) > 254
                    or not EMAIL_PATTERN.fullmatch(email) or len(student_id) > 64
                    or len(college) > 160):
                flash("Enter a name and valid email. Keep your details within the field limits.", "error")
                return redirect("/profile")
            try:
                g.db.execute(
                    "UPDATE users SET name=?,email=?,student_id=?,college=? WHERE id=?",
                    (name, email, student_id, college, g.user["id"]),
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
        return page("landing", code=code, cert=cert)

    @app.route("/certificates/<code>.pdf")
    def download(code):
        cert = g.db.execute(CERTS + " WHERE c.code=?", (code,)).fetchone()
        if not cert:
            abort(404)
        if not g.user or (
            g.user["role"] != "admin" and g.user["id"] != cert["user_id"]
        ):
            abort(403)
        link = url_for("verify", code=code, _external=True)
        return Response(
            make_pdf(
                cert["name"],
                cert["title"],
                cert["date"],
                code,
                link,
                cert["template"],
                cert["email"],
            ),
            mimetype="application/pdf",
        )
