import os
import secrets

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import create_user, get_db, get_user_by_email, init_db, seed_db

app = Flask(__name__)
# Without SECRET_KEY set, sessions end whenever the server restarts.
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

with app.app_context():
    init_db()
    seed_db()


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
    if not session.get("user_id"):
        return redirect(url_for("login"))

    # Hardcoded until Step 5 connects the database.
    user = {
        "initials": "DU",
        "name": "Demo User",
        "email": "demo@spendly.com",
        "member_since": "1 December 2026",
    }
    stats = {"total": 298.64, "count": 8, "top_category": "Bills"}
    transactions = [
        {"date": "28 Dec 2026", "description": "Groceries",
         "category": "Food", "amount": 32.40},
        {"date": "23 Dec 2026", "description": "Gift wrap",
         "category": "Other", "amount": 15.00},
        {"date": "18 Dec 2026", "description": "Clothes",
         "category": "Shopping", "amount": 60.75},
        {"date": "14 Dec 2026", "description": "Movie ticket",
         "category": "Entertainment", "amount": 18.00},
        {"date": "10 Dec 2026", "description": "Pharmacy",
         "category": "Health", "amount": 25.00},
        {"date": "7 Dec 2026", "description": "Electricity bill",
         "category": "Bills", "amount": 89.99},
        {"date": "4 Dec 2026", "description": "Fuel",
         "category": "Transport", "amount": 45.00},
        {"date": "1 Dec 2026", "description": "Lunch",
         "category": "Food", "amount": 12.50},
    ]
    categories = [
        {"name": "Bills", "total": 89.99},
        {"name": "Shopping", "total": 60.75},
        {"name": "Transport", "total": 45.00},
        {"name": "Food", "total": 44.90},
        {"name": "Health", "total": 25.00},
        {"name": "Entertainment", "total": 18.00},
        {"name": "Other", "total": 15.00},
    ]

    return render_template(
        "profile.html",
        user=user,
        stats=stats,
        transactions=transactions,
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
