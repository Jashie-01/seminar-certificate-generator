"""Admin routes."""

import csv, io, os, re, secrets, sqlite3
from datetime import date
from flask import abort, current_app, flash, g, redirect, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from pipeline.run import run_pipeline
from pipeline.stages import PipelineError
from services.mailer import deliver, send_password_setup
from services.password_setup import issue_password_setup_token
from routes.common import (
    absolute_url,
    admin_only,
    q,
    page,
)


def group_pipeline_runs(rows):
    legacy_runs, precise_runs, legacy_stages = [], {}, []
    for row in rows:
        stage = dict(row)
        if stage["stage"] == "Seed":
            continue
        run_at = stage["ran_at"] or ""
        if "." in run_at:
            if legacy_stages:
                legacy_runs.append(legacy_stages)
                legacy_stages = []
            precise_runs.setdefault(run_at, []).append(stage)
        else:
            if legacy_stages and stage["stage"] == "Acquire":
                legacy_runs.append(legacy_stages)
                legacy_stages = []
            legacy_stages.append(stage)

    if legacy_stages:
        legacy_runs.append(legacy_stages)

    grouped = legacy_runs + list(precise_runs.values())
    runs = []
    for stages in grouped:
        stages.sort(key=lambda stage: stage["id"])
        runs.append(
            {
                "id": stages[-1]["id"],
                "ran_at": stages[0]["ran_at"],
                "status": (
                    "failed"
                    if any(stage["status"] == "failed" for stage in stages)
                    else "done"
                ),
                "records_in": stages[0]["records_in"],
                "records_out": stages[-1]["records_out"],
                "seconds": sum(stage["seconds"] or 0 for stage in stages),
                "stages": stages,
            }
        )
    return sorted(runs, key=lambda run: run["id"], reverse=True)


def organization_login_email(con, organization_id, email, name):
    existing = con.execute(
        "SELECT id,role,organization_id FROM users WHERE lower(email)=lower(?)",
        (email,),
    ).fetchone()
    if existing:
        if (
            existing["role"] == "organization"
            and existing["organization_id"] == organization_id
        ):
            con.execute(
                "UPDATE users SET name=? WHERE id=?", (name, existing["id"])
            )
            return existing["id"]
        return None
    user_id = con.execute(
        """INSERT INTO users(name,email,password,role,organization_id)
        VALUES(?,?,?,'organization',?)""",
        (
            name,
            email,
            generate_password_hash(secrets.token_urlsafe(32)),
            organization_id,
        ),
    ).lastrowid
    return user_id


def send_organization_setup(user_id, email, name):
    token = issue_password_setup_token(g.db, user_id)
    try:
        setup_url = absolute_url(url_for("set_password_page", token=token))
    except RuntimeError as exc:
        return "Failed", str(exc)
    return send_password_setup(
        email,
        name,
        setup_url,
        sandbox=current_app.testing,
    )


def init(app):
    @app.route("/admin/profile", methods=["GET", "POST"])
    @admin_only
    def admin_profile():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            college = request.form.get("college", "").strip()
            if (
                not name
                or len(name) > 120
                or len(email) > 254
                or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
                or len(college) > 160
            ):
                flash("Enter a name and valid email. Keep your details within the field limits.")
                return redirect("/admin/profile")
            try:
                g.db.execute(
                    "UPDATE users SET name=?,email=?,college=? WHERE id=?",
                    (name, email, college, g.user["id"]),
                )
                g.db.commit()
            except sqlite3.IntegrityError:
                g.db.rollback()
                flash("That email is already in use by another account.")
                return redirect("/admin/profile")
            flash("Your profile has been updated.")
            return redirect("/admin/profile")
        return page("admin_profile")

    @app.post("/admin/profile/password")
    @admin_only
    def admin_change_password():
        current_password = request.form.get("current_password", "")
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        if not check_password_hash(g.user["password"], current_password):
            flash("Your current password is incorrect.")
            return redirect("/admin/profile")
        if not 8 <= len(password) <= 128:
            flash("Choose a password between 8 and 128 characters.")
            return redirect("/admin/profile")
        if password != confirm_password:
            flash("The new passwords do not match.")
            return redirect("/admin/profile")
        g.db.execute(
            "UPDATE users SET password=? WHERE id=?",
            (generate_password_hash(password), g.user["id"]),
        )
        g.db.commit()
        flash("Your password has been changed.")
        return redirect("/admin/profile")

    @app.get("/admin/participants")
    @admin_only
    def removed_admin_participants():
        return redirect("/admin/organizations")

    @app.route("/admin/<tab>")
    @admin_only
    def admin(tab):
        if tab not in ("organizations", "pipeline"):
            abort(404)
        runs = []
        organizations = []
        if tab == "organizations":
            g.db.execute(
                """INSERT OR IGNORE INTO organizations(name)
                SELECT DISTINCT trim(college) FROM users
                WHERE role='participant' AND trim(coalesce(college, '')) <> ''"""
            )
            g.db.commit()
            organizations = q(
                """SELECT o.*,COUNT(u.id) AS participant_count
                FROM organizations o
                LEFT JOIN users u ON u.role='participant'
                    AND lower(trim(coalesce(u.college, ''))) = lower(o.name)
                GROUP BY o.id ORDER BY lower(o.name),o.name"""
            )
        if tab == "pipeline":
            runs = group_pipeline_runs(
                q("SELECT * FROM pipeline_runs ORDER BY id ASC")
            )
        return page(
            tab,
            seminars=q("SELECT * FROM seminars ORDER BY id DESC"),
            organizations=organizations,
            latest_run=runs[0] if runs else None,
            older_runs=runs[1:],
        )

    @app.post("/admin/organizations/add")
    @admin_only
    def add_organization():
        name = request.form.get("name", "").strip()
        contact_name = request.form.get("contact_name", "").strip()
        contact_email = request.form.get("contact_email", "").strip().lower()
        if (
            not name
            or len(name) > 160
            or not contact_name
            or len(contact_name) > 120
            or len(contact_email) > 254
            or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact_email)
        ):
            flash("Enter a valid organization name and account contact.")
            return redirect("/admin/organizations")
        try:
            g.db.execute(
                """INSERT INTO organizations(
                    name,status,contact_name,contact_email
                ) VALUES(?,'verified',?,?)""",
                (name, contact_name, contact_email),
            )
            organization_id = g.db.execute(
                "SELECT id FROM organizations WHERE name=? COLLATE NOCASE",
                (name,),
            ).fetchone()["id"]
            user_id = organization_login_email(
                g.db, organization_id, contact_email, name
            )
            if not user_id:
                g.db.rollback()
                flash("That email already belongs to another SertiPy account.")
                return redirect("/admin/organizations")
            g.db.commit()
        except sqlite3.IntegrityError:
            g.db.rollback()
            flash("An organization with that name already exists.")
            return redirect("/admin/organizations")
        setup_status, setup_reason = send_organization_setup(
            user_id, contact_email, contact_name
        )
        flash(f"Organization added and verified. Account setup email: {setup_status}.")
        if setup_status == "Failed":
            flash(setup_reason)
        return redirect("/admin/organizations")

    @app.post("/admin/organizations/<int:organization_id>/<action>")
    @admin_only
    def change_organization(organization_id, action):
        organization = g.db.execute(
            "SELECT * FROM organizations WHERE id=?", (organization_id,)
        ).fetchone()
        if not organization:
            abort(404)
        if action in ("approve", "reject", "unverify"):
            transitions = {
                "approve": ("verified", ("pending", "unverified", "rejected")),
                "reject": ("rejected", ("pending",)),
                "unverify": ("unverified", ("verified",)),
            }
            next_status, allowed_statuses = transitions[action]
            if organization["status"] not in allowed_statuses:
                flash("This organization is not in a state that can be changed this way.")
                return redirect("/admin/organizations")
            user_id = None
            if action == "approve":
                contact_email = organization["contact_email"].strip().lower()
                if (
                    not organization["contact_name"].strip()
                    or not re.fullmatch(
                        r"[^@\s]+@[^@\s]+\.[^@\s]+", contact_email
                    )
                ):
                    flash("Add a valid organization contact name and email before approval.")
                    return redirect("/admin/organizations")
                try:
                    user_id = organization_login_email(
                        g.db,
                        organization_id,
                        contact_email,
                        organization["name"],
                    )
                except sqlite3.IntegrityError:
                    g.db.rollback()
                    flash("Could not create the organization account for that contact.")
                    return redirect("/admin/organizations")
                if not user_id:
                    flash("That contact email already belongs to another SertiPy account.")
                    return redirect("/admin/organizations")
            g.db.execute(
                "UPDATE organizations SET status=? WHERE id=?",
                (next_status, organization_id),
            )
            g.db.commit()
            if action == "approve":
                setup_status, setup_reason = send_organization_setup(
                    user_id,
                    organization["contact_email"],
                    organization["contact_name"],
                )
                flash(
                    f"Organization approved and verified. Account setup email: {setup_status}."
                )
                if setup_status == "Failed":
                    flash(setup_reason)
            elif action == "reject":
                flash("Organization application rejected.")
            else:
                flash("Organization verification removed.")
            return redirect("/admin/organizations")
        if action == "delete":
            if g.db.execute(
                "SELECT 1 FROM seminars WHERE organization_id=? LIMIT 1",
                (organization_id,),
            ).fetchone():
                flash("An organization with seminars cannot be deleted. Remove verification instead.")
                return redirect("/admin/organizations")
            g.db.execute(
                """UPDATE users SET college=''
                WHERE role='participant' AND lower(trim(coalesce(college, ''))) = lower(?)""",
                (organization["name"],),
            )
            g.db.execute("DELETE FROM organizations WHERE id=?", (organization_id,))
            g.db.commit()
            flash("Organization deleted and participant affiliations cleared.")
            return redirect("/admin/organizations")
        if action != "edit":
            abort(404)
        name = request.form.get("name", "").strip()
        contact_name = request.form.get(
            "contact_name", organization["contact_name"]
        ).strip()
        contact_email = request.form.get(
            "contact_email", organization["contact_email"]
        ).strip().lower()
        if not name or len(name) > 160:
            flash("Enter an organization name of 1 to 160 characters.")
            return redirect("/admin/organizations")
        if (
            len(contact_name) > 120
            or len(contact_email) > 254
            or bool(contact_name) != bool(contact_email)
            or (contact_email and not re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+", contact_email
            ))
        ):
            flash("Enter a valid organization contact name and email.")
            return redirect("/admin/organizations")
        try:
            g.db.execute(
                """UPDATE organizations SET name=?,contact_name=?,contact_email=?
                WHERE id=?""",
                (name, contact_name, contact_email, organization_id),
            )
            g.db.execute(
                """UPDATE users SET college=?
                WHERE role='participant' AND lower(trim(coalesce(college, ''))) = lower(?)""",
                (name, organization["name"]),
            )
            g.db.execute(
                "UPDATE users SET name=? WHERE organization_id=? AND role='organization'",
                (name, organization_id),
            )
            if contact_email:
                g.db.execute(
                    """UPDATE users SET email=?
                    WHERE organization_id=? AND role='organization'""",
                    (contact_email, organization_id),
                )
            g.db.commit()
        except sqlite3.IntegrityError:
            g.db.rollback()
            flash("An organization with that name already exists.")
            return redirect("/admin/organizations")
        flash("Organization updated.")
        return redirect("/admin/organizations")

    @app.post("/participants/add")
    @admin_only
    def add_participant():
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        college = request.form.get("college", "").strip()
        student_member_id = request.form.get("student_member_id", "").strip()
        seminar_id = request.form.get("seminar_id", "").strip()

        if (
            len(name) > 120
            or len(email) > 254
            or len(college) > 120
            or len(student_member_id) > 100
        ):
            flash("Name, email, organization, or student/member ID is too long.")
            return redirect("/admin/organizations")
        if not seminar_id or not q("SELECT id FROM seminars WHERE id=?", seminar_id):
            flash("Choose a seminar before adding a participant.")
            return redirect("/admin/organizations")
        if email and q("SELECT id FROM users WHERE email=?", email):
            flash("That email already has an account.")
            return redirect("/admin/organizations")

        csv_file = io.StringIO(newline="")
        writer = csv.writer(csv_file)
        writer.writerow(("name", "email", "organization", "student_member_id"))
        writer.writerow((name, email, college, student_member_id))
        try:
            log = run_pipeline(g.db, csv_file.getvalue(), int(seminar_id))
        except PipelineError as exc:
            flash(f"Participant could not be added: {exc}")
            return redirect("/admin/organizations")

        if log[-1][2] != 1:
            errors = "; ".join(log[1][3])
            flash(f"Participant could not be added: {errors or 'Check the submitted details.'}")
            return redirect("/admin/organizations")

        certificate = g.db.execute(
            """SELECT c.id,u.id user_id,u.name,u.email FROM certificates c
            JOIN users u ON u.id=c.user_id WHERE u.email=? AND c.seminar_id=?""",
            (email, int(seminar_id)),
        ).fetchone()
        if not certificate:
            flash("Participant data was processed, but no certificate was found. Check pipeline runs.")
            return redirect("/admin/organizations")

        token = issue_password_setup_token(g.db, certificate["user_id"])
        g.db.commit()
        sandbox = "sandbox" in request.form
        certificate_status = deliver(
            g.db, certificate["id"], sandbox, request.host_url
        )
        try:
            setup_url = absolute_url(url_for("set_password_page", token=token))
        except RuntimeError as exc:
            setup_status, setup_reason = "Failed", str(exc)
        else:
            setup_status, setup_reason = send_password_setup(
                certificate["email"], certificate["name"], setup_url, sandbox
            )
        message = (
            f"Participant added and certificate created. Certificate email: "
            f"{certificate_status}. Password setup email: {setup_status}."
        )
        if setup_status == "Failed":
            message += f" {setup_reason}"
        flash(message)
        return redirect("/admin/organizations")

    @app.post("/participants/<int:uid>/<action>")
    @admin_only
    def change_participant(uid, action):
        if not q("SELECT 1 FROM users WHERE id=? AND role='participant'", uid):
            abort(404)
        name, email, college = (
            request.form.get(k, "").strip()
            for k in ("name", "email", "college")
        )
        if action == "delete":
            g.db.execute("DELETE FROM certificates WHERE user_id=?", (uid,))
            g.db.execute("DELETE FROM users WHERE id=?", (uid,))
            flash("Participant deleted.")
        elif not name or "@" not in email:
            flash("Enter a name and a valid email.")
        else:
            try:
                g.db.execute(
                    "UPDATE users SET name=?,email=?,college=? WHERE id=?",
                    (name, email.lower(), college, uid),
                )
                flash("Participant updated.")
            except sqlite3.IntegrityError:
                flash("That email belongs to another account.")
        g.db.commit()
        return redirect("/admin/organizations")
