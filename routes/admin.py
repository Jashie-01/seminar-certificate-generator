"""Admin routes."""

import os, sqlite3
from datetime import date
from flask import Response, abort, flash, g, jsonify, redirect, request, url_for
from pipeline.run import run_pipeline
from pipeline.stages import PipelineError
from services.certificate import make_pdf
from services.mailer import deliver
from pipeline.stages import Acquire, Validate, Clean
from routes.common import parse_seminar, admin_only, q, page


def init(app):
    @app.route("/admin/<tab>")
    @admin_only
    def admin(tab):
        if tab not in ("events", "participants", "generator", "logs", "pipeline"):
            abort(404)
        logs = q(
            """SELECT d.*,c.code,u.name,u.email FROM deliveries d JOIN certificates c ON c.id=d.certificate_id
                    JOIN users u ON u.id=c.user_id ORDER BY d.sent_at DESC, d.id DESC LIMIT 100"""
        )
        return page(
            tab,
            logs=logs,
            failed=[r for r in logs if r["status"] == "Failed"],
            seminars=q("SELECT * FROM seminars ORDER BY id DESC"),
            people=q("SELECT * FROM users WHERE role='participant' ORDER BY id DESC"),
            runs=q("SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT 15"),
        )

    @app.post("/admin/check")
    @admin_only
    def check():
        try:
            stage = Validate()
            rows = Clean().run(
                stage.run(
                    Acquire().run(request.files["file"].read().decode("utf-8-sig"))
                )
            )
        except (PipelineError, UnicodeDecodeError) as exc:
            return jsonify(error=str(exc)), 400
        return jsonify(total=len(rows), invalid=len(stage.errors))

    @app.route("/admin/preview")
    @admin_only
    def preview():
        rows = q("SELECT * FROM seminars WHERE id=?", request.args.get("seminar_id"))
        if not rows:
            abort(404)
        s = rows[0]
        return Response(
            make_pdf(
                "Juan dela Cruz",
                s["title"],
                s["date"],
                "CERT-2026-SAMPLE",
                url_for("verify", _external=True),
                s["template"],
            ),
            mimetype="application/pdf",
        )

    @app.post("/resend")
    @admin_only
    def resend():
        one = request.form.get("id")
        rows = q(
            "SELECT * FROM deliveries WHERE " + ("id=?" if one else "status=?"),
            one or "Failed",
        )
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

    @app.post("/import")
    @admin_only
    def import_csv():
        sid, file = request.form.get("seminar_id"), request.files.get("file")
        if not file or not q("SELECT 1 FROM seminars WHERE id=?", sid):
            flash("Choose an event and a CSV file.")
            return redirect("/admin/generator")
        template = request.form.get("template", "").strip()
        if template:
            g.db.execute(
                "UPDATE seminars SET template=? WHERE id=?", (template[:300], sid)
            )
        try:
            log = run_pipeline(g.db, file.read().decode("utf-8-sig"), int(sid))
            new = q(
                """SELECT id FROM certificates WHERE seminar_id=? AND id NOT IN
                       (SELECT certificate_id FROM deliveries)""",
                sid,
            )
            for cert in new:
                deliver(g.db, cert["id"], "sandbox" in request.form, request.host_url)
            flash(f"{log[-1][2]} certificates created. " + "; ".join(log[1][3]))
        except (PipelineError, UnicodeDecodeError) as exc:
            flash(f"Import failed: {exc}")
        return redirect("/admin/generator")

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
        name, email, sid, college = (
            request.form.get(k, "").strip()
            for k in ("name", "email", "student_id", "college")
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
                    "UPDATE users SET name=?,email=?,student_id=?,college=? WHERE id=?",
                    (name, email.lower(), sid, college, uid),
                )
                flash("Participant updated.")
            except sqlite3.IntegrityError:
                flash("That email belongs to another account.")
        g.db.commit()
        return redirect("/admin/participants")
