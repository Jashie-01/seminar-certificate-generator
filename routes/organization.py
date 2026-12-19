"""Organization accounts, seminars, and attendee applications."""

import csv, io, os, re
import sqlite3
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from flask import (
    Response,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    request,
    session,
    url_for,
)
from pipeline.run import run_pipeline
from pipeline.stages import Acquire, Clean, PipelineError, Validate
from routes.common import (
    PHILIPPINES_TIMEZONE,
    organization_only,
    page,
    parse_seminar,
    parse_signatories,
    q,
)
from services.certificate import make_pdf, signatories_from_record
from services.mailer import deliver
from werkzeug.security import generate_password_hash

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _now():
    return datetime.now(PHILIPPINES_TIMEZONE)


def _seminar_time(day, start_time):
    seminar_date = datetime.fromisoformat(day).date()
    seminar_time = datetime_time.fromisoformat(start_time)
    return datetime.combine(seminar_date, seminar_time).replace(
        tzinfo=PHILIPPINES_TIMEZONE
    )


def _parse_organization_seminar(data):
    title, day, hours = parse_seminar(data)
    if len(title) > 160:
        raise ValueError("Seminar titles must be 160 characters or fewer.")
    start_time = str(data.get("start_time", "")).strip()
    try:
        seminar_date = datetime.fromisoformat(day).date()
        parsed_time = datetime_time.fromisoformat(start_time)
    except ValueError:
        raise ValueError("Choose a valid seminar date and start time.")
    active = data.get("active") == "on"
    if active and datetime.combine(seminar_date, parsed_time).replace(
        tzinfo=PHILIPPINES_TIMEZONE
    ) <= _now():
        raise ValueError("An active seminar must be scheduled for a future time.")
    return title, day, hours, parsed_time.strftime("%H:%M"), int(active)


def _owned_seminar(seminar_id):
    seminar = g.db.execute(
        "SELECT * FROM seminars WHERE id=? AND organization_id=?",
        (seminar_id, g.organization["id"]),
    ).fetchone()
    if not seminar:
        abort(404)
    return seminar


def _owned_completed_seminar(seminar_id):
    seminar = g.db.execute(
        """SELECT * FROM seminars
        WHERE id=? AND organization_id=? AND completed=1""",
        (seminar_id, g.organization["id"]),
    ).fetchone()
    if not seminar:
        abort(404)
    return seminar


def _open_seminar(seminar_id):
    now = _now()
    return g.db.execute(
        """SELECT s.*,o.name AS organization_name
        FROM seminars s JOIN organizations o ON o.id=s.organization_id
        WHERE s.id=? AND o.status='verified' AND s.active=1 AND s.completed=0
        AND (s.date>? OR (s.date=? AND s.start_time>?))""",
        (seminar_id, now.date().isoformat(), now.date().isoformat(), now.strftime("%H:%M")),
    ).fetchone()

def init(app):
    @app.get("/organization/logs")
    @organization_only
    def organization_logs():
        organization_id = g.organization["id"]
        owned_seminars = q(
            """SELECT id,title FROM seminars
            WHERE organization_id=? ORDER BY date DESC,start_time DESC,id DESC""",
            organization_id,
        )
        logs = q(
            """SELECT d.*,c.code,c.seminar_id,u.name,u.email,s.title AS seminar_title
            FROM deliveries d
            JOIN certificates c ON c.id=d.certificate_id
            JOIN users u ON u.id=c.user_id
            JOIN seminars s ON s.id=c.seminar_id
            WHERE s.organization_id=?
            ORDER BY d.sent_at DESC,d.id DESC LIMIT 100""",
            organization_id,
        )
        failed = q(
            """SELECT d.*,c.code,c.seminar_id,u.name,u.email,s.title AS seminar_title
            FROM deliveries d
            JOIN certificates c ON c.id=d.certificate_id
            JOIN users u ON u.id=c.user_id
            JOIN seminars s ON s.id=c.seminar_id
            WHERE s.organization_id=? AND d.status='Failed'
            ORDER BY d.sent_at DESC,d.id DESC""",
            organization_id,
        )
        return page(
            "organization_logs",
            logs=logs,
            failed=failed,
            seminars=owned_seminars,
        )

    @app.post("/organization/resend")
    @organization_only
    def organization_resend():
        organization_id = g.organization["id"]
        delivery_id = request.form.get("id")
        if delivery_id:
            rows = q(
                """SELECT d.* FROM deliveries d
                JOIN certificates c ON c.id=d.certificate_id
                JOIN seminars s ON s.id=c.seminar_id
                WHERE d.id=? AND d.status='Failed' AND s.organization_id=?""",
                delivery_id,
                organization_id,
            )
            if not rows:
                flash("Only failed delivery records for your organization can be retried.")
                return redirect(url_for("organization_logs"))
        else:
            rows = q(
                """SELECT d.* FROM deliveries d
                JOIN certificates c ON c.id=d.certificate_id
                JOIN seminars s ON s.id=c.seminar_id
                WHERE d.status='Failed' AND s.organization_id=?""",
                organization_id,
            )
        for row in rows:
            deliver(
                g.db,
                row["certificate_id"],
                not os.getenv("BREVO_API_KEY"),
                request.host_url,
            )
        flash(f"Retried {len(rows)} failed delivery record(s). Check Delivery Logs.")
        return redirect(url_for("organization_logs"))

    @app.get("/organization/dashboard")
    @organization_only
    def organization_dashboard():
        organization = g.db.execute(
            "SELECT id,name FROM organizations WHERE id=?",
            (g.organization["id"],),
        ).fetchone()
        seminars = q(
            """SELECT s.*,
                (SELECT COUNT(*) FROM seminar_applications a WHERE a.seminar_id=s.id)
                    AS application_count,
                (SELECT COUNT(*) FROM seminar_applications a
                 WHERE a.seminar_id=s.id AND a.attended=1) AS attendee_count
            FROM seminars s WHERE s.organization_id=?
            ORDER BY s.date DESC,s.start_time DESC,s.id DESC""",
            g.organization["id"],
        )
        seminars = [dict(seminar) for seminar in seminars]

        requested_month = request.args.get("month", "")
        try:
            calendar_month = datetime.strptime(requested_month, "%Y-%m").date().replace(day=1)
        except ValueError:
            calendar_month = date.today().replace(day=1)

        if calendar_month.month == 1:
            previous_month = calendar_month.replace(year=calendar_month.year - 1, month=12)
        else:
            previous_month = calendar_month.replace(month=calendar_month.month - 1)
        if calendar_month.month == 12:
            next_month = calendar_month.replace(year=calendar_month.year + 1, month=1)
        else:
            next_month = calendar_month.replace(month=calendar_month.month + 1)

        first_offset = (calendar_month.weekday() + 1) % 7
        grid_start = calendar_month - timedelta(days=first_offset)
        weeks = []
        seminars_by_date = {}
        for seminar in seminars:
            seminars_by_date.setdefault(seminar["date"], []).append(seminar)
        for week_number in range(6):
            week = []
            for day_number in range(7):
                day = grid_start + timedelta(days=(week_number * 7) + day_number)
                week.append({
                    "date": day,
                    "iso": day.isoformat(),
                    "day": day.day,
                    "in_month": day.month == calendar_month.month,
                    "events": seminars_by_date.get(day.isoformat(), []),
                })
            weeks.append(week)

        calendar_view = {
            "title": calendar_month.strftime("%B %Y"),
            "weeks": weeks,
            "previous": previous_month.strftime("%Y-%m"),
            "next": next_month.strftime("%Y-%m"),
        }
        return page(
            "organization_dashboard",
            organization=organization,
            seminars=seminars,
            calendar_view=calendar_view,
        )

    @app.get("/organization/generator")
    @organization_only
    def organization_generator():
        seminars = q(
            """SELECT * FROM seminars
            WHERE organization_id=? AND completed=1
            ORDER BY date DESC,start_time DESC,id DESC""",
            g.organization["id"],
        )
        return page("organization_generator", seminars=seminars)

    @app.post("/organization/generator/check")
    @organization_only
    def organization_check_csv():
        if not request.files.get("file") or not request.form.get("seminar_id"):
            return jsonify(error="Choose a completed seminar and a CSV file."), 400
        _owned_completed_seminar(request.form["seminar_id"])
        try:
            stage = Validate()
            rows = Clean().run(
                stage.run(
                    Acquire().run(
                        request.files["file"].read().decode("utf-8-sig")
                    )
                )
            )
        except (PipelineError, UnicodeDecodeError) as exc:
            return jsonify(error=str(exc)), 400
        return jsonify(total=len(rows), invalid=len(stage.errors))

    @app.get("/organization/generator/preview")
    @organization_only
    def organization_generator_preview():
        seminar = _owned_completed_seminar(
            request.args.get("seminar_id", "")
        )
        template = request.args.get("template", seminar["template"])[:300]
        try:
            _, signatories = parse_signatories(request.args)
        except ValueError as exc:
            return str(exc), 400
        return Response(
            make_pdf(
                "Sample Participant",
                seminar["title"],
                seminar["date"],
                "CERT-SAMPLE",
                url_for("verify", _external=True),
                template,
                signatories=signatories,
            ),
            mimetype="application/pdf",
        )

    @app.post("/organization/generator/import")
    @organization_only
    def organization_import_csv():
        def result(success=False):
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify(
                    redirect=url_for("organization_generator"),
                    success=success,
                )
            return redirect(url_for("organization_generator"))

        uploaded_file = request.files.get("file")
        seminar_id = request.form.get("seminar_id", "")
        if not uploaded_file or not seminar_id:
            flash("Choose a completed seminar and a CSV file.")
            return result()
        seminar = _owned_completed_seminar(seminar_id)
        try:
            signatory_fields, _ = parse_signatories(request.form)
        except ValueError as exc:
            flash(str(exc))
            return result()

        template = request.form.get("template", "").strip()
        g.db.execute(
            """UPDATE seminars SET template=?,signatory1_name=?,
            signatory1_title=?,signatory2_name=?,signatory2_title=?
            WHERE id=? AND organization_id=? AND completed=1""",
            (
                template[:300]
                or "for actively participating in {event_title}, held on {event_date}",
                *signatory_fields,
                seminar["id"],
                g.organization["id"],
            ),
        )
        existing_ids = {
            row["id"]
            for row in q(
                "SELECT id FROM certificates WHERE seminar_id=?",
                seminar["id"],
            )
        }
        try:
            uploaded_text = uploaded_file.read().decode("utf-8-sig")
            application_count = g.db.execute(
                "SELECT COUNT(*) FROM seminar_applications WHERE seminar_id=?",
                (seminar["id"],),
            ).fetchone()[0]
            if application_count:
                completed_emails = {
                    str(row["email"]).strip().lower()
                    for row in g.db.execute(
                        """SELECT u.email FROM seminar_applications a
                        JOIN users u ON u.id=a.user_id
                        WHERE a.seminar_id=? AND a.status='approved' AND a.attended=1""",
                        (seminar["id"],),
                    )
                }
                if not completed_emails:
                    flash("No approved participants are marked Completed.")
                    return result()
                reader = csv.DictReader(io.StringIO(uploaded_text))
                email_column = next(
                    (
                        field
                        for field in (reader.fieldnames or [])
                        if str(field).strip().lower() == "email"
                    ),
                    None,
                )
                if not email_column:
                    flash("The CSV must contain an email column.")
                    return result()
                eligible_rows = [
                    row
                    for row in reader
                    if str(row.get(email_column) or "").strip().lower()
                    in completed_emails
                ]
                if not eligible_rows:
                    flash("No CSV participants are marked Completed.")
                    return result()
                output = io.StringIO()
                writer = csv.DictWriter(output, fieldnames=reader.fieldnames)
                writer.writeheader()
                writer.writerows(eligible_rows)
                uploaded_text = output.getvalue()
            log = run_pipeline(
                g.db,
                uploaded_text,
                seminar["id"],
            )
        except (PipelineError, UnicodeDecodeError) as exc:
            flash(f"Import failed: {exc}")
            return result()

        created = [
            row
            for row in q(
                """SELECT id FROM certificates
                WHERE seminar_id=? ORDER BY id""",
                seminar["id"],
            )
            if row["id"] not in existing_ids
        ]
        if not created:
            details = "; ".join(log[1][3])
            flash(
                "No new certificates were created. "
                + (
                    details
                    or "These participants may already have certificates for this seminar."
                )
            )
            return result()
        delivery_statuses = [
            deliver(
                g.db,
                certificate["id"],
                current_app.testing or "sandbox" in request.form,
                request.host_url,
            )
            for certificate in created
        ]
        failed = delivery_statuses.count("Failed")
        summary = (
            f"{len(created)} certificate(s) created. "
            f"{len(delivery_statuses) - failed} email(s) sent or simulated."
        )
        if failed:
            summary += f" {failed} email(s) failed; review Delivery Logs or contact support."
        if log[1][3]:
            summary += " " + "; ".join(log[1][3])
        flash(summary)
        return result(failed == 0)

    @app.get("/organization/participants")
    @organization_only
    def organization_participants():
        organization_id = g.organization["id"]
        totals = g.db.execute(
            """SELECT COUNT(a.id) AS applications,
                COUNT(DISTINCT a.user_id) AS participants,
                COALESCE(SUM(CASE WHEN a.status='pending' THEN 1 ELSE 0 END),0)
                    AS pending
            FROM seminar_applications a
            JOIN seminars s ON s.id=a.seminar_id
            WHERE s.organization_id=?""",
            (organization_id,),
        ).fetchone()
        seminars = q(
            """SELECT s.id,s.title,s.date,s.completed,
                (SELECT COUNT(*) FROM seminar_applications a
                 WHERE a.seminar_id=s.id) AS application_count
            FROM seminars s WHERE s.organization_id=?
            ORDER BY s.date DESC,s.start_time DESC,s.id DESC""",
            organization_id,
        )
        applications = q(
            """SELECT a.id,a.status,a.attended,a.applied_at,
                u.name,u.email,u.student_member_id,
                s.id AS seminar_id,s.title AS seminar_title,
                s.completed,
                CASE WHEN cr.id IS NULL OR cr.status='sent' THEN c.code END
                    AS certificate_code
            FROM seminar_applications a
            JOIN users u ON u.id=a.user_id
            JOIN seminars s ON s.id=a.seminar_id
            LEFT JOIN certificates c
                ON c.user_id=a.user_id AND c.seminar_id=a.seminar_id
            LEFT JOIN certificate_requests cr ON cr.application_id=a.id
            WHERE s.organization_id=?
            ORDER BY s.date DESC,s.start_time DESC,
                CASE a.status WHEN 'pending' THEN 0
                    WHEN 'approved' THEN 1 ELSE 2 END,
                u.name,a.id""",
            organization_id,
        )
        return page(
            "organization_participants",
            totals=totals,
            seminars=seminars,
            applications=applications,
        )

    @app.get("/organization/applications/<int:application_id>")
    @organization_only
    def organization_applicant(application_id):
        organization_id = g.organization["id"]
        application = g.db.execute(
            """SELECT a.id,a.status,a.attended,a.applied_at,
                u.id AS participant_id,u.name,u.email,u.college,
                u.student_member_id,u.created,
                s.id AS seminar_id,s.title AS seminar_title,s.date AS seminar_date,
                o.name AS organization_name
            FROM seminar_applications a
            JOIN users u ON u.id=a.user_id
            JOIN seminars s ON s.id=a.seminar_id
            JOIN organizations o ON o.id=s.organization_id
            WHERE a.id=? AND s.organization_id=?""",
            (application_id, organization_id),
        ).fetchone()
        if not application:
            abort(404)

        certificates = q(
            """SELECT c.code,s.title AS seminar_title,s.date,s.hours,
                COALESCE(d.sent_at,cr.sent_at) AS issued_at
            FROM certificates c
            JOIN seminars s ON s.id=c.seminar_id
            LEFT JOIN deliveries d ON d.certificate_id=c.id
            LEFT JOIN certificate_requests cr
                ON cr.certificate_id=c.id AND cr.status='sent'
            WHERE c.user_id=? AND s.organization_id=?
                AND NOT EXISTS (
                    SELECT 1 FROM certificate_requests pending
                    WHERE pending.certificate_id=c.id AND pending.status!='sent'
                )
                AND (d.status='Sent' OR cr.id IS NOT NULL)
            ORDER BY s.date DESC,s.id DESC,c.id DESC""",
            application["participant_id"],
            organization_id,
        )
        return page(
            "organization_applicant",
            application=application,
            certificates=certificates,
        )

    @app.get("/organization/certificates/<code>/preview")
    @organization_only
    def organization_certificate_preview(code):
        certificate = g.db.execute(
            """SELECT c.code,u.name,u.email,s.title,s.date,s.template,
                s.signatory1_name,s.signatory1_title,
                s.signatory2_name,s.signatory2_title
            FROM certificates c
            JOIN users u ON u.id=c.user_id
            JOIN seminars s ON s.id=c.seminar_id
            LEFT JOIN deliveries d ON d.certificate_id=c.id
            LEFT JOIN certificate_requests cr
                ON cr.certificate_id=c.id AND cr.status='sent'
            WHERE c.code=? AND s.organization_id=?
                AND NOT EXISTS (
                    SELECT 1 FROM certificate_requests pending
                    WHERE pending.certificate_id=c.id AND pending.status!='sent'
                )
                AND (d.status='Sent' OR cr.id IS NOT NULL)""",
            (code, g.organization["id"]),
        ).fetchone()
        if not certificate:
            abort(404)
        response = Response(
            make_pdf(
                certificate["name"],
                certificate["title"],
                certificate["date"],
                certificate["code"],
                url_for("verify", code=certificate["code"], _external=True),
                certificate["template"],
                certificate["email"],
                signatories=signatories_from_record(certificate),
            ),
            mimetype="application/pdf",
        )
        response.headers["Content-Disposition"] = (
            f'inline; filename="{certificate["code"]}.pdf"'
        )
        return response

    @app.route("/organization/seminars/new", methods=["GET", "POST"])
    @organization_only
    def organization_new_seminar():
        if request.method == "POST":
            try:
                values = _parse_organization_seminar(request.form)
            except ValueError as exc:
                flash(str(exc))
                return redirect(url_for("organization_dashboard") + "#seminar-creation")
            g.db.execute(
                """INSERT INTO seminars(
                    title,date,hours,start_time,active,organization_id
                ) VALUES(?,?,?,?,?,?)""",
                (*values, g.organization["id"]),
            )
            g.db.commit()
            flash("Seminar created.")
            return redirect("/organization/dashboard")
        return redirect(url_for("organization_dashboard") + "#seminar-creation")

    @app.route("/organization/seminars/<int:seminar_id>", methods=["GET"])
    @organization_only
    def organization_seminar(seminar_id):
        seminar = _owned_seminar(seminar_id)
        applications = q(
            """SELECT a.*,u.name,u.email,u.student_member_id,
                CASE WHEN cr.id IS NULL OR cr.status='sent' THEN c.code END
                    AS certificate_code
            FROM seminar_applications a
            JOIN users u ON u.id=a.user_id
            LEFT JOIN certificates c ON c.user_id=a.user_id
                AND c.seminar_id=a.seminar_id
            LEFT JOIN certificate_requests cr ON cr.application_id=a.id
            WHERE a.seminar_id=?
            ORDER BY CASE a.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                a.applied_at,a.id""",
            seminar_id,
        )
        return page(
            "organization_seminar",
            seminar=seminar,
            applications=applications,
        )

    @app.get("/organization/seminars/<int:seminar_id>/completed.csv")
    @organization_only
    def organization_completed_csv(seminar_id):
        seminar = _owned_seminar(seminar_id)
        rows = q(
            """SELECT u.name,u.email,u.student_member_id,
                u.college AS organization
            FROM seminar_applications a
            JOIN users u ON u.id=a.user_id
            WHERE a.seminar_id=? AND a.status='approved' AND a.attended=1
            ORDER BY lower(u.name),u.name""",
            seminar_id,
        )
        output = io.StringIO()
        writer = csv.DictWriter(
            output,
            fieldnames=["name", "email", "student_member_id", "organization"],
        )
        writer.writeheader()
        writer.writerows(
            {
                "name": row["name"],
                "email": row["email"],
                "student_member_id": row["student_member_id"] or "",
                "organization": row["organization"] or "",
            }
            for row in rows
        )
        response = Response(output.getvalue(), mimetype="text/csv")
        response.headers["Content-Disposition"] = (
            f'attachment; filename="completed-{seminar["id"]}-participants.csv"'
        )
        return response

    @app.route(
        "/organization/seminars/<int:seminar_id>/edit", methods=["GET", "POST"]
    )
    @organization_only
    def organization_edit_seminar(seminar_id):
        seminar = _owned_seminar(seminar_id)
        if seminar["completed"]:
            abort(403)
        if request.method == "POST":
            try:
                values = _parse_organization_seminar(request.form)
            except ValueError as exc:
                flash(str(exc))
                return redirect(url_for("organization_edit_seminar", seminar_id=seminar_id))
            g.db.execute(
                """UPDATE seminars SET title=?,date=?,hours=?,start_time=?,active=?
                WHERE id=? AND organization_id=?""",
                (*values, seminar_id, g.organization["id"]),
            )
            g.db.commit()
            flash("Seminar updated.")
            return redirect(url_for("organization_seminar", seminar_id=seminar_id))
        return page("organization_seminar_form", seminar=seminar)

    @app.post("/organization/seminars/<int:seminar_id>/complete")
    @organization_only
    def organization_complete_seminar(seminar_id):
        seminar = _owned_seminar(seminar_id)
        if seminar["completed"]:
            flash("This seminar is already marked complete.")
            return redirect(url_for("organization_seminar", seminar_id=seminar_id))
        if not seminar["start_time"] or (
            _seminar_time(seminar["date"], seminar["start_time"])
            + timedelta(hours=float(seminar["hours"] or 0))
        ) > _now():
            flash("A seminar can only be completed after its scheduled duration.")
            return redirect(url_for("organization_seminar", seminar_id=seminar_id))
        pending_count = g.db.execute(
            """SELECT COUNT(*) FROM seminar_applications
            WHERE seminar_id=? AND status='pending'""",
            (seminar_id,),
        ).fetchone()[0]
        if pending_count:
            flash("Review all pending applications before completing the seminar.")
            return redirect(url_for("organization_seminar", seminar_id=seminar_id))
        g.db.execute(
            "UPDATE seminars SET completed=1,active=0 WHERE id=?",
            (seminar_id,),
        )
        g.db.commit()
        flash("Seminar marked complete. You can now record attendance.")
        return redirect(url_for("organization_seminar", seminar_id=seminar_id))

    @app.post("/organization/seminars/<int:seminar_id>/applications/<int:application_id>/<action>")
    @organization_only
    def organization_review_application(seminar_id, application_id, action):
        seminar = _owned_seminar(seminar_id)
        if seminar["completed"] or action not in ("approve", "reject"):
            abort(404)
        application = g.db.execute(
            """SELECT id,status FROM seminar_applications
            WHERE id=? AND seminar_id=?""",
            (application_id, seminar_id),
        ).fetchone()
        if not application:
            abort(404)
        if application["status"] != "pending":
            flash("Only pending applications can be reviewed.")
            return redirect(url_for("organization_seminar", seminar_id=seminar_id))
        status = "approved" if action == "approve" else "rejected"
        g.db.execute(
            "UPDATE seminar_applications SET status=? WHERE id=?",
            (status, application_id),
        )
        g.db.commit()
        flash(f"Application {status}.")
        return redirect(url_for("organization_seminar", seminar_id=seminar_id))

    @app.post(
        "/organization/seminars/<int:seminar_id>/applications/<int:application_id>/attendance"
    )
    @organization_only
    def organization_record_attendance(seminar_id, application_id):
        seminar = _owned_seminar(seminar_id)
        attended = request.form.get("attended") == "yes"
        cursor = g.db.execute(
            """UPDATE seminar_applications SET attended=?
            WHERE id=? AND seminar_id=? AND status='approved'""",
            (int(attended), application_id, seminar_id),
        )
        if not cursor.rowcount:
            abort(404)
        g.db.commit()
        flash(
            "Participant marked Completed." 
            if attended
            else "Completed mark removed."
        )
        referer = request.referrer or ""
        if "/organization/participants" in referer:
            return redirect("/organization/participants")
        return redirect(url_for("organization_seminar", seminar_id=seminar_id))

    @app.post("/organization/seminars/<int:seminar_id>/applications/completed")
    @organization_only
    def organization_mark_applications_completed(seminar_id):
        _owned_seminar(seminar_id)
        application_ids = [
            int(application_id)
            for application_id in request.form.getlist("application_ids")
            if str(application_id).isdigit()
        ]
        if not application_ids:
            flash("Select at least one participant.")
            return redirect(url_for("organization_seminar", seminar_id=seminar_id))
        placeholders = ",".join("?" for _ in application_ids)
        cursor = g.db.execute(
            f"""UPDATE seminar_applications SET attended=1
            WHERE seminar_id=? AND status='approved'
            AND id IN ({placeholders})""",
            (seminar_id, *application_ids),
        )
        g.db.commit()
        flash(f"{cursor.rowcount} participant(s) marked Completed.")
        return redirect(url_for("organization_seminar", seminar_id=seminar_id))

    @app.route("/seminars/<int:seminar_id>/apply", methods=["GET", "POST"])
    def apply_to_seminar(seminar_id):
        seminar = _open_seminar(seminar_id)
        if g.user and g.user["role"] != "participant":
            abort(403)
        existing_application = None
        if g.user:
            existing_application = g.db.execute(
                """SELECT status FROM seminar_applications
                WHERE seminar_id=? AND user_id=?""",
                (seminar_id, g.user["id"]),
            ).fetchone()
        if not seminar and not existing_application:
            abort(404)
        if not seminar:
            seminar = g.db.execute(
                """SELECT s.*,o.name AS organization_name
                FROM seminars s
                JOIN organizations o ON o.id=s.organization_id
                WHERE s.id=? AND o.status='verified'""",
                (seminar_id,),
            ).fetchone()
            if not seminar:
                abort(404)
        if request.method == "GET":
            return page(
                "seminar_application",
                seminar=seminar,
                existing_application=existing_application,
            )
        if existing_application:
            flash("You have already applied to this seminar.")
            return redirect(url_for("apply_to_seminar", seminar_id=seminar_id))

        new_user = False
        if g.user:
            user_id = g.user["id"]
        else:
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            student_member_id = request.form.get("student_member_id", "").strip()
            if (
                not name
                or len(name) > 120
                or len(email) > 254
                or not EMAIL_PATTERN.fullmatch(email)
                or not 8 <= len(password) <= 128
                or len(student_member_id) > 100
            ):
                flash(
                    "Enter a name, valid email, password between 8 and 128 characters, "
                    "and a student/member ID of 100 characters or fewer."
                )
                return redirect(url_for("apply_to_seminar", seminar_id=seminar_id))
            if password != confirm_password:
                flash("The passwords do not match.")
                return redirect(url_for("apply_to_seminar", seminar_id=seminar_id))
            if g.db.execute(
                "SELECT 1 FROM users WHERE lower(email)=lower(?)", (email,)
            ).fetchone():
                flash("An account already uses that email. Sign in to apply.")
                return redirect(
                    url_for("login_page", next=request.path)
                )
            try:
                cursor = g.db.execute(
                    """INSERT INTO users(
                        name,email,password,role,student_member_id
                    ) VALUES(?,?,?,'participant',?)""",
                    (
                        name,
                        email,
                        generate_password_hash(password),
                        student_member_id,
                    ),
                )
                user_id = cursor.lastrowid
            except sqlite3.IntegrityError:
                g.db.rollback()
                flash("Your account or application could not be created. Please try again.")
                return redirect(url_for("apply_to_seminar", seminar_id=seminar_id))
            new_user = True

        try:
            g.db.execute(
                "INSERT INTO seminar_applications(seminar_id,user_id) VALUES(?,?)",
                (seminar_id, user_id),
            )
            g.db.commit()
        except sqlite3.IntegrityError:
            g.db.rollback()
            flash("Your account or application could not be created. Please try again.")
            return redirect(url_for("apply_to_seminar", seminar_id=seminar_id))
        if new_user:
            session["uid"] = user_id
        flash("Your application was submitted to the organization for review.")
        return redirect(url_for("apply_to_seminar", seminar_id=seminar_id))
