"""Auth routes."""

import sqlite3
from flask import flash, g, redirect, request, session
from werkzeug.security import check_password_hash, generate_password_hash
from routes.common import page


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
        name, email, pw = (
            request.form.get(k, "").strip() for k in ("name", "email", "password")
        )
        email = email.lower()
        if not name or "@" not in email or len(pw) < 8:
            flash("Enter your name, a valid email and a password of 8+ characters.")
            return redirect("/" if session.get("uid") else "/register")
        try:
            cur = g.db.execute(
                "INSERT INTO users(name,email,password,role,student_id,college) VALUES(?,?,?,'participant',?,?)",
                (
                    name,
                    email,
                    generate_password_hash(pw),
                    request.form.get("student_id", ""),
                    request.form.get("college", ""),
                ),
            )
            g.db.commit()
            session["uid"] = cur.lastrowid
        except sqlite3.IntegrityError:
            flash("That email already has an account.")
        return redirect("/" if session.get("uid") else "/register")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect("/")
