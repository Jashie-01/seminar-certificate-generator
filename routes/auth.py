"""Auth routes."""

import os
from flask import abort, current_app, flash, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from routes.common import absolute_url, page
from scripts.seed import PASSWORD as SAMPLE_PASSWORD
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


def init(app):
    @app.get("/login")
    def login_page():
        if g.user:
            return redirect("/")
        sample_accounts = None
        if local_demo_logins_enabled():
            sample_accounts = (
                {"label": "Admin", "role": "admin"},
                {"label": "Participant", "role": "participant"},
            )
        return page(
            "login",
            sample_accounts=sample_accounts,
        )

    @app.post("/login/demo")
    def demo_login():
        if not local_demo_logins_enabled():
            abort(404)

        demo_emails = {
            "admin": "admin1@example.com",
            "participant": "participant1@example.com",
        }
        email = demo_emails.get(request.form.get("role", ""))
        if not email:
            abort(404)

        row = g.db.execute(
            "SELECT id,password FROM users WHERE email=? AND role=? AND active=1",
            (email, request.form["role"]),
        ).fetchone()
        if not row or not check_password_hash(row["password"], SAMPLE_PASSWORD):
            flash("That local sample account is unavailable.")
            return redirect("/login")

        session["uid"] = row["id"]
        return redirect("/")

    @app.post("/login")
    def login():
        row = g.db.execute(
            "SELECT * FROM users WHERE email=? AND active=1",
            (request.form["email"].strip().lower(),),
        ).fetchone()
        if row and check_password_hash(row["password"], request.form["password"]):
            session["uid"] = row["id"]
        else:
            flash("Wrong email or password.")
        return redirect("/" if session.get("uid") else "/login")

    @app.get("/register")
    def registration_disabled():
        if g.user:
            return redirect("/")
        flash(
            "Participant accounts are created by seminar organizers. "
            "If you're already registered, request a password setup link."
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
                "SELECT id,name,email FROM users WHERE email=? AND role='participant' AND active=1",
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
        flash("If that email belongs to a participant, a password setup link will be sent.")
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
        if not find_password_setup_user(g.db, token):
            flash("That password setup link is invalid or has expired. Request a new one.")
            return redirect("/password-setup")
        if not consume_password_setup_token(
            g.db, token, generate_password_hash(password)
        ):
            flash("That password setup link is invalid or has expired. Request a new one.")
            return redirect("/password-setup")
        flash("Your password is set. You can now log in.")
        return redirect("/login")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect("/")
