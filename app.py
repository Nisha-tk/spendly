import os
import secrets
from datetime import date

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import (
    create_user,
    get_category_totals,
    get_db,
    get_expense_stats,
    get_expenses_by_user,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
)

app = Flask(__name__)
# Without SECRET_KEY set, sessions end whenever the server restarts.
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

with app.app_context():
    init_db()
    seed_db()


# ------------------------------------------------------------------ #
# Formatting                                                          #
# ------------------------------------------------------------------ #

def format_initials(name):
    words = name.split()
    # A one-word name gives one letter; otherwise first and last words.
    picked = words[:1] + words[1:][-1:]
    return "".join(word[0] for word in picked).upper()


def format_member_since(created_at):
    joined = date.fromisoformat(created_at[:10])
    return f"{joined.day} {joined:%B %Y}"


def format_expense_date(iso_date):
    day = date.fromisoformat(iso_date)
    return f"{day.day} {day:%b %Y}"


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not name or not email or not password:
        error = "All fields are required."
    elif len(password) < 8:
        error = "Password must be at least 8 characters."
    elif create_user(name, email, password) is None:
        error = "An account with that email already exists."
    else:
        return redirect(url_for("login", registered=1))

    return (
        render_template("register.html", error=error, name=name, email=email),
        400,
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    user = get_user_by_email(email)

    if user is None or not check_password_hash(user["password_hash"], password):
        flash("Invalid email or password.")
        return render_template("login.html")

    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    return redirect(url_for("landing"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/profile")
def profile():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
        return redirect(url_for("login"))

    stats = get_expense_stats(user_id)
    categories = get_category_totals(user_id)

    return render_template(
        "profile.html",
        user={
            "initials": format_initials(user["name"]),
            "name": user["name"],
            "email": user["email"],
            "member_since": format_member_since(user["created_at"]),
        },
        stats={
            "total": stats["total"],
            "count": stats["count"],
            "top_category": categories[0]["name"] if categories else "—",
        },
        transactions=[
            {
                "date": format_expense_date(expense["date"]),
                "description": expense["description"] or "—",
                "category": expense["category"],
                "amount": expense["amount"],
            }
            for expense in get_expenses_by_user(user_id)
        ],
        categories=categories,
    )


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
