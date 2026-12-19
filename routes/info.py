"""Public project information pages."""

import re
import sqlite3
from datetime import datetime
from urllib.parse import urlsplit
from flask import abort, flash, g, redirect, request
from routes.common import PHILIPPINES_TIMEZONE, page, q

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def init(app):
    @app.route("/organizations/apply", methods=["GET", "POST"])
    def organization_application():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            contact_name = request.form.get("contact_name", "").strip()
            contact_email = request.form.get("contact_email", "").strip().lower()
            website = request.form.get("website", "").strip()
            application = request.form.get("application", "").strip()
            website_is_valid = True
            if website:
                try:
                    parsed_website = urlsplit(website)
                except ValueError:
                    website_is_valid = False
                else:
                    website_is_valid = (
                        parsed_website.scheme in ("http", "https")
                        and bool(parsed_website.hostname)
                        and not parsed_website.username
                        and not parsed_website.password
                    )
            if (
                not name
                or len(name) > 160
                or not contact_name
                or len(contact_name) > 120
                or len(contact_email) > 254
                or not EMAIL_PATTERN.fullmatch(contact_email)
                or len(website) > 300
                or not website_is_valid
                or not application
                or len(application) > 1000
            ):
                flash("Check the application details and stay within the field limits.")
                return redirect("/organizations/apply")

            if g.db.execute(
                "SELECT 1 FROM users WHERE lower(email)=lower(?)",
                (contact_email,),
            ).fetchone():
                flash("That email already belongs to a SertiPy account. Use a different organization contact email.")
                return redirect("/organizations/apply")

            existing = g.db.execute(
                "SELECT id,status FROM organizations WHERE name=? COLLATE NOCASE",
                (name,),
            ).fetchone()
            if existing and existing["status"] == "verified":
                flash("This organization is already verified.")
                return redirect("/organizations/apply")
            if existing and existing["status"] == "pending":
                flash("An application for this organization is already awaiting review.")
                return redirect("/organizations/apply")
            try:
                if existing:
                    g.db.execute(
                        """UPDATE organizations SET name=?,status='pending',contact_name=?,
                        contact_email=?,website=?,application=? WHERE id=?""",
                        (
                            name,
                            contact_name,
                            contact_email,
                            website,
                            application,
                            existing["id"],
                        ),
                    )
                else:
                    g.db.execute(
                        """INSERT INTO organizations(
                            name,status,contact_name,contact_email,website,application
                        ) VALUES(?,'pending',?,?,?,?)""",
                        (name, contact_name, contact_email, website, application),
                    )
                g.db.commit()
            except sqlite3.IntegrityError:
                g.db.rollback()
                flash("An application for this organization already exists.")
                return redirect("/organizations/apply")
            flash("Application submitted. An administrator will review it before verification.")
            return redirect("/organizations/apply")
        return page("organization_application")

    @app.get("/organizations")
    def organization_directory():
        organizations = q(
            """SELECT o.id,o.name,COUNT(u.id) AS participant_count
            FROM organizations o
            LEFT JOIN users u ON u.role='participant'
                AND lower(trim(coalesce(u.college, ''))) = lower(o.name)
            WHERE o.status='verified'
            GROUP BY o.id ORDER BY lower(o.name),o.name"""
        )
        return page("organization_directory", organizations=organizations)

    @app.get("/seminars")
    def seminar_directory():
        now = datetime.now(PHILIPPINES_TIMEZONE)
        application_user_id = (
            g.user["id"]
            if g.user and g.user["role"] == "participant"
            else None
        )
        seminars = q(
            """SELECT s.id,s.title,s.date,s.start_time,s.hours,s.active,s.completed,
                o.id AS organization_id,o.name AS organization_name,
                a.status AS application_status,
                CASE WHEN s.active=1 AND s.completed=0 AND
                    (s.date>? OR (s.date=? AND s.start_time>?))
                    THEN 1 ELSE 0 END AS accepting_applications
            FROM seminars s
            JOIN organizations o ON o.id=s.organization_id
            LEFT JOIN seminar_applications a
                ON a.seminar_id=s.id AND a.user_id=?
            WHERE o.status='verified'
            ORDER BY accepting_applications DESC,s.date ASC,s.start_time ASC,s.id ASC""",
            now.date().isoformat(),
            now.date().isoformat(),
            now.strftime("%H:%M"),
            application_user_id,
        )
        return page("seminar_directory", seminars=seminars)

    @app.get("/organizations/<int:organization_id>")
    def organization_profile(organization_id):
        organization = g.db.execute(
            """SELECT o.id,o.name,COUNT(u.id) AS participant_count
            FROM organizations o
            LEFT JOIN users u ON u.role='participant'
                AND lower(trim(coalesce(u.college, ''))) = lower(o.name)
            WHERE o.id=? AND o.status='verified'
            GROUP BY o.id""",
            (organization_id,),
        ).fetchone()
        if not organization:
            abort(404)
        now = datetime.now(PHILIPPINES_TIMEZONE)
        application_user_id = (
            g.user["id"]
            if g.user and g.user["role"] == "participant"
            else None
        )
        seminars = q(
            """SELECT s.id,s.title,s.date,s.start_time,s.hours,
                a.status AS application_status
            FROM seminars s
            LEFT JOIN seminar_applications a
                ON a.seminar_id=s.id AND a.user_id=?
            WHERE s.organization_id=? AND s.active=1 AND s.completed=0
                AND (date>? OR (date=? AND start_time>?))
            ORDER BY s.date,s.start_time,s.id""",
            application_user_id,
            organization_id,
            now.date().isoformat(),
            now.date().isoformat(),
            now.strftime("%H:%M"),
        )
        return page(
            "organization_profile",
            organization=organization,
            seminars=seminars,
        )

    @app.get("/architecture")
    def architecture():
        return page("architecture")

    @app.get("/compare")
    def compare():
        return page("compare")
