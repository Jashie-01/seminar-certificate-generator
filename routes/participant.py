"""Participant routes."""

from datetime import date
from flask import Response, abort, g, redirect, request, url_for
from services.certificate import make_pdf
from routes.common import CERTS, q, page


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
        code = request.args.get("code", "").strip().upper()
        return participant_dashboard(code)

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
