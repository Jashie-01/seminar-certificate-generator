"""Participant routes."""

from datetime import date
from flask import Response, abort, g, redirect, request, url_for
from services.certificate import make_pdf
from routes.common import CERTS, q, page


def init(app):
    @app.route("/")
    def home():
        if not g.user:
            return page("landing")
        if g.user["role"] == "admin":
            return redirect("/admin/generator")
        certs = q(CERTS + " WHERE u.id=? ORDER BY s.date DESC", g.user["id"])
        return page("dashboard", certs=certs, hours=sum(c["hours"] for c in certs))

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
