"""Auth routes."""

import os
from urllib.parse import urlsplit
from flask import abort, current_app, flash, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from routes.common import absolute_url, page
from scripts.seed import (
    DEMO_ORGANIZATION_EMAIL,
    DEMO_ORGANIZATION_NAME,
    PASSWORD as SAMPLE_PASSWORD,
    SAMPLE_ORGANIZATIONS,
)
from services.mailer import send_password_setup
from services.password_setup import (
    allow_password_setup_email,
    consume_password_setup_token,
    find_password_setup_user,
    issue_password_setup_token,
)


def local_demo_logins_enabled():
    return (
        current_app.debug
        and os.getenv("RENDER") != "true"
        and (os.getenv("SEED_ADMIN_PASSWORD") or SAMPLE_PASSWORD) == SAMPLE_PASSWORD
        and (os.getenv("SEED_PARTICIPANT_PASSWORD") or SAMPLE_PASSWORD)
        == SAMPLE_PASSWORD
    )


DEMO_ACCOUNTS = (
    {"label": "Admin", "role": "admin", "email": "admin1@example.com"},
    {
        "label": "Participant",
        "role": "participant",
        "email": "participant1@example.com",
    },
    {
        "label": SAMPLE_ORGANIZATIONS[0][0],
        "role": "organization",
        "email": SAMPLE_ORGANIZATIONS[0][2],
    },
    {
        "label": DEMO_ORGANIZATION_NAME,
        "role": "organization",
        "email": DEMO_ORGANIZATION_EMAIL,
    },
)


def safe_next_url(value):
    if not value:
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if (
        parsed.scheme
        or parsed.netloc
        or not parsed.path.startswith("/")
        or value.startswith("//")
        or "\\" in value
    ):
        return None
    return value


def init(app):
    @app.get("/login")
    def login_page():
        next_url = safe_next_url(request.args.get("next", ""))
        if g.user:
            return redirect(next_url or "/")
        sample_accounts = None
        if local_demo_logins_enabled():
            sample_accounts = []
            for account in DEMO_ACCOUNTS:
                row = g.db.execute(
                    """SELECT password FROM users
                    WHERE email=? AND role=? AND active=1""",
                    (account["email"], account["role"]),
                ).fetchone()
                if row and check_password_hash(row["password"], SAMPLE_PASSWORD):
                    sample_accounts.append(
                        {**account, "password": SAMPLE_PASSWORD}
                    )
        return page(
            "login",
            sample_accounts=sample_accounts,
            next_url=next_url,
        )

    @app.post("/login")
    def login():
        next_url = safe_next_url(request.form.get("next", ""))
        row = g.db.execute(
            "SELECT * FROM users WHERE email=? AND active=1",
            (request.form["email"].strip().lower(),),
        ).fetchone()
        if row and check_password_hash(row["password"], request.form["password"]):
            session["uid"] = row["id"]
        else:
            flash("Wrong email or password.")
        if session.get("uid"):
            return redirect(next_url or "/")
        return redirect(url_for("login_page", next=next_url) if next_url else "/login")

    @app.get("/register")
    def registration_disabled():
        if g.user:
            return redirect("/")
        flash(
            "Create a participant account when applying to an active seminar. "
            "If you already have an account, sign in."
        )
        return redirect("/login")

    @app.get("/password-setup")
    def password_setup_page():
        return page("password_setup", setting=False)

    @app.post("/password-setup")
    def request_password_setup():
        email = request.form.get("email", "").strip().lower()
        user = None
        if len(email) <= 254:
            user = g.db.execute(
                """SELECT id,name,email FROM users
                WHERE email=? AND role IN ('participant','organization') AND active=1""",
                (email,),
            ).fetchone()
        if user and allow_password_setup_email(g.db, user["id"]):
            token = issue_password_setup_token(g.db, user["id"])
            g.db.commit()
            try:
                setup_url = absolute_url(url_for("set_password_page", token=token))
            except RuntimeError as exc:
                status, reason = "Failed", str(exc)
            else:
                status, reason = send_password_setup(
                    user["email"], user["name"], setup_url
                )
            if status != "Sent":
                current_app.logger.warning(
                    "Password setup email %s: %s", status, reason
                )
        flash("If that email belongs to an active account, a password setup link will be sent.")
        return redirect("/password-setup")

    @app.get("/set-password")
    def set_password_page():
        token = request.args.get("token", "")
        if not find_password_setup_user(g.db, token):
            flash("That password setup link is invalid or has expired. Request a new one.")
            return redirect("/password-setup")
        return page("password_setup", setting=True, token=token)

    @app.post("/set-password")
    def set_password():
        token = request.form.get("token", "")
        password = request.form.get("password", "")
        if not 8 <= len(password) <= 128:
            flash("Choose a password between 8 and 128 characters.")
            return redirect(url_for("set_password_page", token=token))
        user_id = find_password_setup_user(g.db, token)
        if not user_id:
            flash("That password setup link is invalid or has expired. Request a new one.")
            return redirect("/password-setup")
        user = g.db.execute(
            "SELECT role FROM users WHERE id=?", (user_id,)
        ).fetchone()
        if not consume_password_setup_token(
            g.db, token, generate_password_hash(password)
        ):
            flash("That password setup link is invalid or has expired. Request a new one.")
            return redirect("/password-setup")
        flash("Your password is set. You can now log in.")
        next_url = (
            "/organization/dashboard"
            if user and user["role"] == "organization"
            else None
        )
        return redirect(url_for("login_page", next=next_url) if next_url else "/login")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect("/")
