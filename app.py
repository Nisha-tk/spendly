import calendar
import math
import os
import secrets
from datetime import date, datetime, timedelta

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import (
    CATEGORIES,
    create_user,
    delete_expense as delete_expense_row,
    get_category_totals,
    get_db,
    get_expense_by_id,
    get_expense_stats,
    get_expenses_by_user,
    get_user_by_email,
    get_user_by_id,
    init_db,
    insert_expense,
    seed_db,
    update_expense,
)

MIN_AMOUNT = 0.01
MAX_AMOUNT = 10_000_000
MAX_DESCRIPTION_LENGTH = 200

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
# Date filter                                                         #
# ------------------------------------------------------------------ #

def parse_date_range(from_text, to_text):
    """Return (date_from, date_to, error) for the two query values.

    Dates come back as YYYY-MM-DD. Both are None, meaning all time, if either
    value is missing or malformed, or if the range is reversed.
    """
    try:
        # Normalised, so that 2026-3-1 compares correctly as text.
        date_from, date_to = (
            datetime.strptime(text, "%Y-%m-%d").date().isoformat()
            for text in (from_text, to_text)
        )
    except ValueError:
        return None, None, None

    if date_from > date_to:
        return None, None, "Start date must be before end date."

    return date_from, date_to, None


def months_before(day, months):
    """Return the same day some months earlier, clamped to the month's end."""
    year, month_index = divmod(day.year * 12 + day.month - 1 - months, 12)
    month = month_index + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def date_presets(today):
    """Return the preset ranges as of the given day."""
    month_start = today.replace(day=1)
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    ranges = [
        ("This Month", month_start, next_month - timedelta(days=1)),
        ("Last 3 Months", months_before(today, 3), today),
        ("Last 6 Months", months_before(today, 6), today),
        ("All Time", None, None),
    ]
    return [
        {
            "label": label,
            "date_from": start.isoformat() if start else None,
            "date_to": end.isoformat() if end else None,
        }
        for label, start, end in ranges
    ]


# ------------------------------------------------------------------ #
# Expense form                                                        #
# ------------------------------------------------------------------ #

def parse_expense_form(form):
    """Return (values, error) for a submitted expense.

    values matches the arguments of insert_expense, and is None on an error.
    """
    try:
        amount = float(form.get("amount", ""))
    except ValueError:
        return None, "Enter an amount as a number."

    # float() also accepts "nan" and "inf".
    if not math.isfinite(amount):
        return None, "Enter an amount as a number."

    amount = round(amount, 2)
    if not MIN_AMOUNT <= amount <= MAX_AMOUNT:
        return None, "Amount must be between ₹0.01 and ₹10,000,000."

    category = form.get("category", "")
    if category not in CATEGORIES:
        return None, "Choose a category from the list."

    try:
        day = datetime.strptime(form.get("date", "").strip(), "%Y-%m-%d")
    except ValueError:
        return None, "Enter a valid date."

    description = form.get("description", "").strip()
    if len(description) > MAX_DESCRIPTION_LENGTH:
        return None, "Description must be 200 characters or fewer."

    values = {
        "amount": amount,
        "category": category,
        "date": day.date().isoformat(),
        "description": description or None,
    }
    return values, None


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    user_id = session.get("user_id")
    if user_id:
        if get_user_by_id(user_id) is not None:
            return redirect(url_for("profile"))
        session.clear()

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
    return redirect(url_for("profile"))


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

    date_from, date_to, error = parse_date_range(
        request.args.get("date_from", "").strip(),
        request.args.get("date_to", "").strip(),
    )
    if error:
        flash(error)

    presets = date_presets(date.today())
    # Two presets can cover the same range, so only the first is highlighted.
    active = next(
        (
            p
            for p in presets
            if (p["date_from"], p["date_to"]) == (date_from, date_to)
        ),
        None,
    )
    for preset in presets:
        preset["active"] = preset is active

    stats = get_expense_stats(user_id, date_from, date_to)
    categories = get_category_totals(user_id, date_from, date_to)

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
                "id": expense["id"],
                "date": format_expense_date(expense["date"]),
                "description": expense["description"] or "—",
                "category": expense["category"],
                "amount": expense["amount"],
            }
            for expense in get_expenses_by_user(user_id, date_from, date_to)
        ],
        categories=categories,
        date_filter={
            "date_from": date_from,
            "date_to": date_to,
            "presets": presets,
            "custom": active is None,
        },
        empty_message=(
            "No expenses in this date range" if date_from else "No expenses yet"
        ),
    )


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    if get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    if request.method == "GET":
        return render_template(
            "add_expense.html",
            categories=CATEGORIES,
            form={"date": date.today().isoformat()},
        )

    values, error = parse_expense_form(request.form)
    if error:
        return render_template(
            "add_expense.html",
            categories=CATEGORIES,
            form=request.form,
            error=error,
        )

    insert_expense(user_id, **values)
    return redirect(url_for("profile"))


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    if get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    expense = get_expense_by_id(id, user_id)
    if expense is None:
        abort(404)

    if request.method == "GET":
        return render_template(
            "edit_expense.html",
            expense_id=id,
            categories=CATEGORIES,
            form={
                "amount": f"{expense['amount']:.2f}",
                "category": expense["category"],
                "date": expense["date"],
                "description": expense["description"] or "",
            },
        )

    values, error = parse_expense_form(request.form)
    if error:
        return render_template(
            "edit_expense.html",
            expense_id=id,
            categories=CATEGORIES,
            form=request.form,
            error=error,
        )

    update_expense(id, user_id, **values)
    return redirect(url_for("profile"))


@app.route("/expenses/<int:id>/delete", methods=["POST"])
def delete_expense(id):
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    if get_user_by_id(user_id) is None:
        session.clear()
        return redirect(url_for("login"))

    if get_expense_by_id(id, user_id) is None:
        abort(404)

    delete_expense_row(id, user_id)
    return redirect(url_for("profile"))


if __name__ == "__main__":
    app.run(debug=True, port=5001)
