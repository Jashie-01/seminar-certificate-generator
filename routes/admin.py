"""Admin routes."""

import base64, csv, io, os, re, sqlite3
from datetime import date
from flask import (
    Response,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    request,
    send_file,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from pipeline.run import run_pipeline
from pipeline.stages import PipelineError
from pipeline.attendee_upload import attendee_upload_to_csv
from services.certificate import (
    default_signatories,
    make_pdf,
    signatories_from_record,
)
from services.attendee_template import build_attendee_template
from services.mailer import deliver, send_password_setup
from services.password_setup import issue_password_setup_token
from services.signatures import (
    decode_signature_png,
    signature_images_for_signatories,
)
from pipeline.stages import Acquire, Validate, Clean
from routes.common import (
    absolute_url,
    parse_seminar,
    parse_signatories,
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

    @app.route("/admin/signatures", methods=["GET", "POST"])
    @admin_only
    def admin_signatures():
        if request.method == "POST":
            name = request.form.get("signatory_name", "").strip()
            if not name or len(name) > 60:
                flash("Enter the signatory's printed name (up to 60 characters).")
                return redirect("/admin/signatures")
            try:
                signature_png = decode_signature_png(
                    request.form.get("signature_data", "")
                )
            except ValueError as exc:
                flash(str(exc))
                return redirect("/admin/signatures")

            g.db.execute(
                """INSERT INTO signatory_signatures(name,signature_png)
                VALUES(?,?) ON CONFLICT(name) DO UPDATE SET
                signature_png=excluded.signature_png,updated_at=CURRENT_TIMESTAMP""",
                (name, signature_png),
            )
            g.db.commit()
            flash(f"Signature saved for {name}.")
            return redirect("/admin/signatures")

        signatures = [
            {
                "name": row["name"],
                "image": base64.b64encode(row["signature_png"]).decode("ascii"),
                "updated_at": row["updated_at"],
            }
            for row in q(
                "SELECT name,signature_png,updated_at FROM signatory_signatures "
                "ORDER BY name COLLATE NOCASE"
            )
        ]
        return page(
            "admin_signatures",
            signatures=signatures,
            default_signatory_name=default_signatories()[0]["name"],
        )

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

    @app.route("/admin/<tab>")
    @admin_only
    def admin(tab):
        if tab not in ("events", "participants", "generator", "logs", "pipeline"):
            abort(404)
        people = q("SELECT * FROM users WHERE role='participant' ORDER BY id DESC")
        participant_stats = {
            "total": len(people),
            "organizations": len(
                {
                    (person["college"] or "").strip().casefold()
                    for person in people
                    if (person["college"] or "").strip()
                }
            ),
        }
        logs, failed = [], []
        runs = []
        if tab == "pipeline":
            runs = group_pipeline_runs(
                q("SELECT * FROM pipeline_runs ORDER BY id ASC")
            )
        if tab == "logs":
            logs = q(
                """SELECT d.*,c.code,c.seminar_id,u.name,u.email,s.title AS seminar_title
                FROM deliveries d
                JOIN certificates c ON c.id=d.certificate_id
                JOIN users u ON u.id=c.user_id
                LEFT JOIN seminars s ON s.id=c.seminar_id
                ORDER BY d.sent_at DESC, d.id DESC LIMIT 100"""
            )
            failed = q(
                """SELECT d.*,c.code,c.seminar_id,u.name,u.email,s.title AS seminar_title
                FROM deliveries d
                JOIN certificates c ON c.id=d.certificate_id
                JOIN users u ON u.id=c.user_id
                LEFT JOIN seminars s ON s.id=c.seminar_id
                WHERE d.status='Failed'
                ORDER BY d.sent_at DESC, d.id DESC"""
            )
        return page(
            tab,
            logs=logs,
            failed=failed,
            seminars=q("SELECT * FROM seminars ORDER BY id DESC"),
            people=people,
            participant_stats=participant_stats,
            latest_run=runs[0] if runs else None,
            older_runs=runs[1:],
        )

    @app.post("/admin/check")
    @admin_only
    def check():
        file = request.files.get("file")
        if not file:
            return jsonify(error="Choose a CSV or Excel file to check."), 400
        try:
            stage = Validate()
            rows = Clean().run(
                stage.run(
                    Acquire().run(
                        attendee_upload_to_csv(file.read(), file.filename)
                    )
                )
            )
        except (PipelineError, UnicodeDecodeError) as exc:
            return jsonify(error=str(exc)), 400
        return jsonify(total=len(rows), invalid=len(stage.errors))

    @app.get("/admin/attendee-template.xlsx")
    @admin_only
    def attendee_template():
        return send_file(
            build_attendee_template(),
            as_attachment=True,
            download_name="SertiPy_Seminar_Attendees_Template.xlsx",
            mimetype=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
        )

    @app.route("/admin/preview")
    @admin_only
    def preview():
        rows = q("SELECT * FROM seminars WHERE id=?", request.args.get("seminar_id"))
        if not rows:
            abort(404)
        s = rows[0]
        template = request.args.get("template", s["template"])[:300]
        signatories = signatories_from_record(s)
        if any(
            key in request.args
            for key in (
                "signatory1_name",
                "signatory1_title",
                "signatory2_name",
                "signatory2_title",
            )
        ):
            try:
                _, signatories = parse_signatories(request.args)
            except ValueError as exc:
                return str(exc), 400
        active_signatories = signatories or default_signatories()
        return Response(
            make_pdf(
                "Juan dela Cruz",
                s["title"],
                s["date"],
                "CERT-2026-SAMPLE",
                url_for("verify", _external=True),
                template,
                signatories=active_signatories,
                signature_pngs=signature_images_for_signatories(
                    g.db, active_signatories
                ),
            ),
            mimetype="application/pdf",
        )

    @app.post("/resend")
    @admin_only
    def resend():
        one = request.form.get("id")
        if one:
            rows = q(
                "SELECT * FROM deliveries WHERE id=? AND status=?",
                one,
                "Failed",
            )
            if not rows:
                flash("Only failed delivery records can be retried.")
                return redirect("/admin/logs")
        else:
            rows = q("SELECT * FROM deliveries WHERE status=?", "Failed")
        email = request.form.get("email", "").strip().lower()
        for row in rows:
            if one and email:
                try:
                    g.db.execute(
                        "UPDATE users SET email=? WHERE id=(SELECT user_id FROM certificates WHERE id=?)",
                        (email, row["certificate_id"]),
                    )
                except sqlite3.IntegrityError:
                    flash("That email belongs to another account.")
                    break
            deliver(
                g.db,
                row["certificate_id"],
                not os.getenv("BREVO_API_KEY"),
                request.host_url,
            )
        flash(f"Retried {len(rows)} delivery record(s). Check the status below.")
        return redirect("/admin/logs")

    @app.post("/seminars")
    @admin_only
    def add_seminar():
        try:
            g.db.execute(
                "INSERT INTO seminars(title,date,hours) VALUES(?,?,?)",
                parse_seminar(request.form),
            )
            g.db.commit()
            flash("Event saved.")
        except ValueError as exc:
            flash(str(exc))
        return redirect("/admin/events")

    def import_response(success=False):
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify(redirect="/admin/generator", success=success)
        return redirect("/admin/generator")

    @app.post("/import")
    @admin_only
    def import_csv():
        sid, file = request.form.get("seminar_id"), request.files.get("file")
        if not file or not q("SELECT 1 FROM seminars WHERE id=?", sid):
            flash("Choose an event and a CSV or Excel file.")
            return import_response()
        try:
            signatory_fields, _ = parse_signatories(request.form)
        except ValueError as exc:
            flash(str(exc))
            return import_response()
        template = request.form.get("template", "").strip()
        if template:
            g.db.execute(
                "UPDATE seminars SET template=? WHERE id=?", (template[:300], sid)
            )
        g.db.execute(
            """UPDATE seminars SET signatory1_name=?,signatory1_title=?,
            signatory2_name=?,signatory2_title=? WHERE id=?""",
            (*signatory_fields, sid),
        )
        success = False
        try:
            csv_text = attendee_upload_to_csv(file.read(), file.filename)
            log = run_pipeline(g.db, csv_text, int(sid))
            new = q(
                """SELECT id FROM certificates WHERE seminar_id=? AND id NOT IN
                       (SELECT certificate_id FROM deliveries)""",
                sid,
            )
            for cert in new:
                deliver(g.db, cert["id"], "sandbox" in request.form, request.host_url)
            flash(f"{log[-1][2]} certificates created. " + "; ".join(log[1][3]))
            success = True
        except (PipelineError, UnicodeDecodeError) as exc:
            flash(f"Import failed: {exc}")
        return import_response(success)

    @app.post("/participants/add")
    @admin_only
    def add_participant():
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        college = request.form.get("college", "").strip()
        seminar_id = request.form.get("seminar_id", "").strip()

        if (
            len(name) > 120
            or len(email) > 254
            or len(college) > 120
        ):
            flash("Name, email, or organization is too long.")
            return redirect("/admin/participants")
        if not seminar_id or not q("SELECT id FROM seminars WHERE id=?", seminar_id):
            flash("Choose a seminar before adding a participant.")
            return redirect("/admin/participants")
        if email and q("SELECT id FROM users WHERE email=?", email):
            flash("That email already has an account.")
            return redirect("/admin/participants")

        csv_file = io.StringIO(newline="")
        writer = csv.writer(csv_file)
        writer.writerow(("name", "email", "organization"))
        writer.writerow((name, email, college))
        try:
            log = run_pipeline(g.db, csv_file.getvalue(), int(seminar_id))
        except PipelineError as exc:
            flash(f"Participant could not be added: {exc}")
            return redirect("/admin/participants")

        if log[-1][2] != 1:
            errors = "; ".join(log[1][3])
            flash(f"Participant could not be added: {errors or 'Check the submitted details.'}")
            return redirect("/admin/participants")

        certificate = g.db.execute(
            """SELECT c.id,u.id user_id,u.name,u.email FROM certificates c
            JOIN users u ON u.id=c.user_id WHERE u.email=? AND c.seminar_id=?""",
            (email, int(seminar_id)),
        ).fetchone()
        if not certificate:
            flash("Participant data was processed, but no certificate was found. Check pipeline runs.")
            return redirect("/admin/participants")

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
        return redirect("/admin/participants")

    @app.post("/seminars/<int:sid>/<action>")
    @admin_only
    def change_seminar(sid, action):
        if action == "delete":
            g.db.execute("DELETE FROM seminars WHERE id=?", (sid,))
            flash("Event deleted.")
        else:
            try:
                g.db.execute(
                    "UPDATE seminars SET title=?,date=?,hours=? WHERE id=?",
                    (*parse_seminar(request.form), sid),
                )
                flash("Event updated.")
            except ValueError as exc:
                flash(str(exc))
        g.db.commit()
        return redirect("/admin/events")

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
        return redirect("/admin/participants")
