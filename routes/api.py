"""Api routes."""

from datetime import date
from flask import g, jsonify, request
from routes.common import parse_seminar, q


def init(app):
    @app.route("/api/seminars", methods=["GET", "POST"])
    @app.route("/api/seminars/<int:sid>", methods=["GET", "PUT", "DELETE"])
    def api_seminars(sid=None):
        if request.method != "GET" and (not g.user or g.user["role"] != "admin"):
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
        try:
            values = parse_seminar(data if isinstance(data, dict) else {})
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        if sid is None:
            sid = g.db.execute(
                "INSERT INTO seminars(title,date,hours) VALUES(?,?,?)", values
            ).lastrowid
            status = 201
        else:
            g.db.execute(
                "UPDATE seminars SET title=?,date=?,hours=? WHERE id=?", (*values, sid)
            )
            status = 200
        g.db.commit()
        return jsonify(id=sid), status
