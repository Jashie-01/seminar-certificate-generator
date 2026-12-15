"""Participant routes."""

import os
import re
import sqlite3
from datetime import date
from flask import Response, abort, flash, g, redirect, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from services.certificate import (
    default_signatories,
    make_pdf,
    signatories_from_record,
)
from services.signatures import signature_images_for_signatories
from routes.common import CERTS, q, page

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def certificate_filename(title, certificate_type="participation"):
    safe_title = secure_filename(str(title or "")).strip("._-")
    filename = safe_title or "seminar"
    if certificate_type == "appearance":
        return f"{filename}_Certificate_of_Appearance.pdf"
    return f"{filename}.pdf"


def init(app):
    def certificates_for_user(user_id):
        certs = []
        for row in q(CERTS + " WHERE u.id=? ORDER BY s.date DESC", user_id):
            cert = dict(row)
            cert["download_filename"] = certificate_filename(cert["title"])
            cert["appearance_download_filename"] = certificate_filename(
                cert["title"], "appearance"
            )
            certs.append(cert)
        return certs

    @app.route("/")
    def home():
        if not g.user:
            return page("landing")
        if g.user["role"] == "admin":
            return redirect("/admin/generator")
        certs = certificates_for_user(g.user["id"])
        return page(
            "dashboard",
            certs=certs,
            recent_certs=certs[:3],
            hours=sum(c["hours"] for c in certs),
        )

    @app.get("/certificates")
    def my_certificates():
        if not g.user:
            return redirect("/login")
        if g.user["role"] != "participant":
            abort(403)
        return page("certificates", certs=certificates_for_user(g.user["id"]))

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

    @app.post("/profile/password")
    def change_password():
        if not g.user:
            return redirect("/login")
        if g.user["role"] != "participant":
            abort(403)
        current_password = request.form.get("current_password", "")
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        if not check_password_hash(g.user["password"], current_password):
            flash("Your current password is incorrect.", "error")
            return redirect("/profile")
        if not 8 <= len(password) <= 128:
            flash("Choose a password between 8 and 128 characters.", "error")
            return redirect("/profile")
        if password != confirm_password:
            flash("The new passwords do not match.", "error")
            return redirect("/profile")
        g.db.execute(
            "UPDATE users SET password=? WHERE id=?",
            (generate_password_hash(password), g.user["id"]),
        )
        g.db.commit()
        flash("Your password has been changed.", "success")
        return redirect("/profile")

    @app.route("/verify")
    def verify():
        code = request.args.get("code", "").strip().upper()
        cert = g.db.execute(CERTS + " WHERE c.code=?", (code,)).fetchone()
        if g.user and g.user["role"] == "participant":
            return page("participant_verify", code=code, cert=cert)
        return page("verify", code=code, cert=cert)

    def certificate_response(code, disposition, certificate_type="participation"):
        cert = g.db.execute(CERTS + " WHERE c.code=?", (code,)).fetchone()
        if not cert:
            abort(404)
        if not g.user or (
            g.user["role"] != "admin" and g.user["id"] != cert["user_id"]
        ):
            abort(403)
        link = url_for("verify", code=code, _external=True)
        signatories = signatories_from_record(cert) or default_signatories()
        response = Response(
            make_pdf(
                cert["name"],
                cert["title"],
                cert["date"],
                code,
                link,
                cert["template"],
                cert["email"],
                signatories=signatories,
                signature_pngs=signature_images_for_signatories(
                    g.db, signatories
                ),
                certificate_type=certificate_type,
            ),
            mimetype="application/pdf",
        )
        response.headers["Content-Disposition"] = (
            f'{disposition}; filename="{certificate_filename(cert["title"], certificate_type)}"'
        )
        return response

    @app.route("/certificates/<code>.pdf")
    def download(code):
        return certificate_response(code, "attachment")

    @app.route("/certificates/<code>/appearance.pdf")
    def download_appearance(code):
        return certificate_response(code, "attachment", "appearance")

    @app.route("/certificates/<code>/preview")
    def certificate_preview(code):
        return certificate_response(code, "inline")
