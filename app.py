"""SertiPy web app."""

import os, secrets
from flask import Flask, abort, g, request, session
from dotenv import load_dotenv
from db import connect
from scripts.seed import seed
from routes import admin, api, auth, info, organization, participant
from routes.common import format_philippines_time, format_seminar_time

load_dotenv()


def create_app(db_path="sertipy.db", testing=False):
    seed_admin_password = os.getenv("SEED_ADMIN_PASSWORD")
    seed_participant_password = os.getenv("SEED_PARTICIPANT_PASSWORD")
    if not testing and os.getenv("RENDER") == "true":
        required = {
            "SECRET_KEY": os.getenv("SECRET_KEY"),
            "SEED_ADMIN_PASSWORD": seed_admin_password,
            "SEED_PARTICIPANT_PASSWORD": seed_participant_password,
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise RuntimeError(
                "Set required Render environment variables: " + ", ".join(missing)
            )

    app = Flask(__name__)
    app.add_template_filter(format_philippines_time, "philippines_time")
    app.add_template_filter(format_seminar_time, "seminar_time")
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
        TESTING=testing,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=1_000_000,
        CONTACT_EMAIL=os.getenv("CONTACT_EMAIL") or "contact@example.com",
        PUBLIC_BASE_URL=(
            os.getenv("PUBLIC_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or ""
        ).rstrip("/"),
    )
    con = connect(db_path)
    if not testing:
        seed(
            con,
            admin_password=seed_admin_password,
            participant_password=seed_participant_password,
        )
    con.close()

    @app.before_request
    def load():
        g.db = connect(db_path)
        g.user = g.db.execute(
            "SELECT * FROM users WHERE id=? AND active=1", (session.get("uid"),)
        ).fetchone()
        if session.get("uid") and not g.user:
            csrf_token = session.get("csrf")
            session.clear()
            if csrf_token:
                session["csrf"] = csrf_token
        session.setdefault("csrf", secrets.token_hex(16))
        if (
            request.method == "POST"
            and not app.testing
            and not request.path.startswith("/api/")
            and request.form.get("csrf") != session["csrf"]
        ):
            abort(400)

    @app.teardown_request
    def close(_):
        if "db" in g:
            g.db.close()

    for module in (auth, participant, organization, admin, api, info):
        module.init(app)
    return app


app = create_app()

if __name__ == "__main__":
    app.run(port=8000, debug=True)
