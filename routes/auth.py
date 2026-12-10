"""Auth routes."""

import sqlite3
from flask import current_app, flash, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from routes.common import absolute_url, page
from services.mailer import send_password_setup
from services.password_setup import (
    allow_password_setup_email,
    consume_password_setup_token,
    find_password_setup_user,
    issue_password_setup_token,
)


def init(app):
    @app.get("/login")
    def login_page():
        return redirect("/") if g.user else page("login")

    @app.post("/login")
    def login():
        row = g.db.execute(
            "SELECT * FROM users WHERE email=?",
            (request.form["email"].strip().lower(),),
        ).fetchone()
        if row and check_password_hash(row["password"], request.form["password"]):
            session["uid"] = row["id"]
        else:
            flash("Wrong email or password.")
        return redirect("/" if session.get("uid") else "/login")

    @app.get("/register")
    def register_page():
        return redirect("/") if g.user else page("register")

    @app.post("/register")
    def register():
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        pw = request.form.get("password", "")
        confirm_pw = request.form.get("confirm_password", "")
        if not name or "@" not in email or len(pw) < 8:
            flash("Enter your name, a valid email and a password of 8+ characters.")
            return redirect("/" if session.get("uid") else "/register")
        if pw != confirm_pw:
            flash("Passwords do not match.")
            return redirect("/" if session.get("uid") else "/register")
        try:
            cur = g.db.execute(
                "INSERT INTO users(name,email,password,role,college) VALUES(?,?,?,'participant',?)",
                (
                    name,
                    email,
                    generate_password_hash(pw),
                    request.form.get("college", ""),
                ),
            )
            g.db.commit()
            session["uid"] = cur.lastrowid
        except sqlite3.IntegrityError:
            flash("That email already has an account.")
        return redirect("/" if session.get("uid") else "/register")

    @app.get("/password-setup")
    def password_setup_page():
        return page("password_setup", setting=False)

    @app.post("/password-setup")
    def request_password_setup():
        email = request.form.get("email", "").strip().lower()
        user = None
        if len(email) <= 254:
            user = g.db.execute(
                "SELECT id,name,email FROM users WHERE email=? AND role='participant'",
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
