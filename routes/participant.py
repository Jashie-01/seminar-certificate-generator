"""Participant routes."""

import os
import re
import sqlite3
from datetime import date, datetime
from flask import Response, abort, flash, g, redirect, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from services.certificate import make_pdf, signatories_from_record
from routes.common import CERTS, PHILIPPINES_TIMEZONE, q, page

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def certificate_filename(title):
    safe_title = secure_filename(str(title or "")).strip("._-")
    return f"{safe_title or 'seminar'}.pdf"


def init(app):
    def certificates_for_user(user_id):
        certs = []
        for row in q(
            CERTS
            + """ WHERE u.id=? AND NOT EXISTS (
                SELECT 1 FROM certificate_requests cr
                WHERE cr.certificate_id=c.id AND cr.status!='sent'
            ) AND (
                s.organization_id IS NULL OR EXISTS (
                    SELECT 1 FROM deliveries d
                    WHERE d.certificate_id=c.id AND d.status='Sent'
                ) OR EXISTS (
                    SELECT 1 FROM certificate_requests cr
                    WHERE cr.certificate_id=c.id AND cr.status='sent'
                )
            ) ORDER BY s.date DESC""",
            user_id,
        ):
            cert = dict(row)
            cert["download_filename"] = certificate_filename(cert["title"])
            certs.append(cert)
        return certs

    @app.route("/")
    def home():
        if not g.user:
            return page("landing")
        if g.user["role"] == "admin":
            return redirect("/admin/organizations")
        if g.user["role"] == "organization":
            return redirect("/organization/dashboard")
        certs = certificates_for_user(g.user["id"])
        now = datetime.now(PHILIPPINES_TIMEZONE)
        upcoming_seminars = q(
            """SELECT s.id,s.title,s.date,s.start_time,s.hours,
                o.id AS organization_id,o.name AS organization_name
            FROM seminars s
            JOIN organizations o ON o.id=s.organization_id
            WHERE s.active=1 AND s.completed=0 AND o.status='verified'
                AND (s.date>? OR (s.date=? AND s.start_time>?))
                AND NOT EXISTS (
                    SELECT 1 FROM seminar_applications a
                    WHERE a.seminar_id=s.id AND a.user_id=?
                )
            ORDER BY s.date,s.start_time,s.id
            LIMIT 3""",
            now.date().isoformat(),
            now.date().isoformat(),
            now.strftime("%H:%M"),
            g.user["id"],
        )
        return page(
            "dashboard",
            certs=certs,
            recent_certs=certs[:3],
            hours=sum(c["hours"] for c in certs),
            upcoming_seminars=upcoming_seminars,
        )

    @app.get("/certificates")
    def my_certificates():
        if not g.user:
            return redirect("/login")
        if g.user["role"] != "participant":
            abort(403)
        return page("certificates", certs=certificates_for_user(g.user["id"]))

    @app.get("/applications")
    def my_applications():
        if not g.user:
            return redirect("/login")
        if g.user["role"] != "participant":
            abort(403)
        applications = q(
            """SELECT a.status,a.applied_at,s.id AS seminar_id,s.title,s.date,
                s.start_time,s.hours,o.id AS organization_id,
                o.name AS organization_name
            FROM seminar_applications a
            JOIN seminars s ON s.id=a.seminar_id
            LEFT JOIN organizations o ON o.id=s.organization_id
            WHERE a.user_id=?
            ORDER BY a.applied_at DESC,a.id DESC""",
            g.user["id"],
        )
        return page("applications", applications=applications)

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
            student_member_id = request.form.get("student_member_id", "").strip()
            email = email.lower()
            if (not name or len(name) > 120 or len(email) > 254
                    or not EMAIL_PATTERN.fullmatch(email) or len(college) > 160
                    or len(student_member_id) > 100):
                flash(
                    "Check your name and email. Organization is limited to 160 "
                    "characters and Student/Member ID to 100.",
                    "error",
                )
                return redirect("/profile")
            try:
                g.db.execute(
                    """UPDATE users SET name=?,email=?,college=?,
                    student_member_id=? WHERE id=?""",
                    (name, email, college, student_member_id, g.user["id"]),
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
        cert = g.db.execute(
            CERTS
            + """ WHERE c.code=? AND NOT EXISTS (
                SELECT 1 FROM certificate_requests cr
                WHERE cr.certificate_id=c.id AND cr.status!='sent'
            ) AND (
                s.organization_id IS NULL OR EXISTS (
                    SELECT 1 FROM deliveries d
                    WHERE d.certificate_id=c.id AND d.status='Sent'
                ) OR EXISTS (
                    SELECT 1 FROM certificate_requests cr
                    WHERE cr.certificate_id=c.id AND cr.status='sent'
                )
            )""",
            (code,),
        ).fetchone()
        verified_organization = None
        verified_organization_is_host = False
        if cert and cert["host_organization_id"]:
            verified_organization = g.db.execute(
                """SELECT id,name FROM organizations
                WHERE id=? AND status='verified'""",
                (cert["host_organization_id"],),
            ).fetchone()
            verified_organization_is_host = verified_organization is not None
        if cert and not verified_organization and cert["organization"]:
            verified_organization = g.db.execute(
                """SELECT id,name FROM organizations
                WHERE status='verified' AND lower(trim(name))=lower(trim(?))""",
                (cert["organization"],),
            ).fetchone()
        if g.user and g.user["role"] == "participant":
            return page(
                "participant_verify",
                code=code,
                cert=cert,
                verified_organization=verified_organization,
                verified_organization_is_host=verified_organization_is_host,
            )
        return page(
            "verify",
            code=code,
            cert=cert,
            verified_organization=verified_organization,
            verified_organization_is_host=verified_organization_is_host,
        )

    def certificate_response(code, disposition):
        cert = g.db.execute(
            CERTS
            + """ WHERE c.code=? AND NOT EXISTS (
                SELECT 1 FROM certificate_requests cr
                WHERE cr.certificate_id=c.id AND cr.status!='sent'
            ) AND (
                s.organization_id IS NULL OR EXISTS (
                    SELECT 1 FROM deliveries d
                    WHERE d.certificate_id=c.id AND d.status='Sent'
                ) OR EXISTS (
                    SELECT 1 FROM certificate_requests cr
                    WHERE cr.certificate_id=c.id AND cr.status='sent'
                )
            )""",
            (code,),
        ).fetchone()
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
            f'{disposition}; filename="{certificate_filename(cert["title"])}"'
        )
        return response

    @app.route("/certificates/<code>.pdf")
    def download(code):
        return certificate_response(code, "attachment")

    @app.route("/certificates/<code>/preview")
    def certificate_preview(code):
        return certificate_response(code, "inline")
