"""API routes."""

from flask import g, jsonify, request
from routes.common import parse_seminar, parse_signatories, q
from werkzeug.exceptions import HTTPException


def init(app):
    @app.errorhandler(HTTPException)
    def api_http_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error=error.description), error.code or 500
        return error

    @app.route("/api/seminars", methods=["GET", "POST"])
    @app.route("/api/seminars/<int:sid>", methods=["GET", "PUT", "DELETE"])
    def api_seminars(sid=None):
        if request.method != "GET":
            if not g.user:
                return jsonify(error="Login required"), 401
            if g.user["role"] != "admin":
                return jsonify(error="Admin login required"), 403
        if sid is not None and not q("SELECT 1 FROM seminars WHERE id=?", sid):
            return jsonify(error="Seminar not found"), 404
        if request.method == "GET":
            if sid is None:
                return jsonify([dict(r) for r in q("SELECT * FROM seminars")])
            return jsonify(dict(q("SELECT * FROM seminars WHERE id=?", sid)[0]))
        if request.method == "DELETE":
            g.db.execute("DELETE FROM seminars WHERE id=?", (sid,))
            g.db.commit()
            return "", 204
        data = request.get_json(silent=True)
        payload = data if isinstance(data, dict) else {}
        signatory_keys = {
            "signatory1_name",
            "signatory1_title",
            "signatory2_name",
            "signatory2_title",
        }
        has_signatories = bool(signatory_keys.intersection(payload))
        try:
            values = parse_seminar(payload)
            signatory_fields, _ = parse_signatories(payload)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        if sid is None:
            sid = g.db.execute(
                """INSERT INTO seminars(
                    title,date,hours,signatory1_name,signatory1_title,
                    signatory2_name,signatory2_title
                ) VALUES(?,?,?,?,?,?,?)""",
                (*values, *signatory_fields),
            ).lastrowid
            status = 201
        else:
            if has_signatories:
                g.db.execute(
                    """UPDATE seminars SET title=?,date=?,hours=?,signatory1_name=?,
                    signatory1_title=?,signatory2_name=?,signatory2_title=? WHERE id=?""",
                    (*values, *signatory_fields, sid),
                )
            else:
                g.db.execute(
                    "UPDATE seminars SET title=?,date=?,hours=? WHERE id=?",
                    (*values, sid),
                )
            status = 200
        g.db.commit()
        return jsonify(id=sid), status
