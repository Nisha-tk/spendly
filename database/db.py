"""SQLite helpers for Spendly."""

import sqlite3
from datetime import date
from pathlib import Path

from werkzeug.security import generate_password_hash

DB_PATH = Path(__file__).resolve().parent.parent / "expense_tracker.db"

CATEGORIES = (
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
)


def get_db():
    """Return a connection with named-column rows and foreign keys enforced."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create the tables if they do not already exist."""
    conn = get_db()
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT DEFAULT (datetime('now'))
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users (id),
                    amount REAL NOT NULL,
                    category TEXT NOT NULL,
                    date TEXT NOT NULL,
                    description TEXT,
                    created_at TEXT DEFAULT (datetime('now'))
                )
                """
            )
    finally:
        conn.close()


def seed_db():
    """Insert a demo user and sample expenses, only if there are no users."""
    conn = get_db()
    try:
        with conn:
            if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                return

            user_id = conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (
                    "Demo User",
                    "demo@spendly.com",
                    generate_password_hash("demo123"),
                ),
            ).lastrowid

            today = date.today()
            samples = [
                (1, 12.50, "Food", "Lunch"),
                (4, 45.00, "Transport", "Fuel"),
                (7, 89.99, "Bills", "Electricity bill"),
                (10, 25.00, "Health", "Pharmacy"),
                (14, 18.00, "Entertainment", "Movie ticket"),
                (18, 60.75, "Shopping", "Clothes"),
                (23, 15.00, "Other", "Gift wrap"),
                (28, 32.40, "Food", "Groceries"),
            ]
            conn.executemany(
                "INSERT INTO expenses "
                "(user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (
                        user_id,
                        amount,
                        category,
                        today.replace(day=day).isoformat(),
                        description,
                    )
                    for day, amount, category, description in samples
                ],
            )
    finally:
        conn.close()


def create_user(name, email, password):
    """Insert a user and return the new id, or None if the email is taken."""
    conn = get_db()
    try:
        with conn:
            return conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, generate_password_hash(password)),
            ).lastrowid
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()


def get_user_by_email(email):
    """Return the user row for this email, or None if there is none."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, name, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    finally:
        conn.close()


def get_user_by_id(user_id):
    """Return the user row without the password hash, or None if there is none."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()


def insert_expense(user_id, amount, category, date, description):
    """Insert an expense and return the new id.

    date is a YYYY-MM-DD string; description may be None.
    """
    conn = get_db()
    try:
        with conn:
            return conn.execute(
                "INSERT INTO expenses "
                "(user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, amount, category, date, description),
            ).lastrowid
    finally:
        conn.close()


def get_expense_by_id(expense_id, user_id):
    """Return the user's expense with this id, or None."""
    # sqlite3 raises OverflowError past a signed 64-bit id.
    if expense_id >= 2**63:
        return None

    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, amount, category, date, description FROM expenses "
            "WHERE id = ? AND user_id = ?",
            (expense_id, user_id),
        ).fetchone()
    finally:
        conn.close()


def update_expense(expense_id, user_id, amount, category, date, description):
    """Update the user's expense. Another user's expense is left unchanged."""
    conn = get_db()
    try:
        with conn:
            conn.execute(
                "UPDATE expenses "
                "SET amount = ?, category = ?, date = ?, description = ? "
                "WHERE id = ? AND user_id = ?",
                (amount, category, date, description, expense_id, user_id),
            )
    finally:
        conn.close()


def delete_expense(expense_id, user_id):
    """Delete the user's expense. Another user's expense is left unchanged."""
    # sqlite3 raises OverflowError past a signed 64-bit id.
    if expense_id >= 2**63:
        return

    conn = get_db()
    try:
        with conn:
            conn.execute(
                "DELETE FROM expenses WHERE id = ? AND user_id = ?",
                (expense_id, user_id),
            )
    finally:
        conn.close()


def get_expenses_by_user(user_id, date_from=None, date_to=None):
    """Return a user's expenses, newest first.

    date_from and date_to are inclusive YYYY-MM-DD strings. Pass both to
    filter, or neither for all time.
    """
    conn = get_db()
    try:
        return conn.execute(
            "SELECT id, amount, category, date, description FROM expenses "
            "WHERE user_id = ? "
            "AND (? IS NULL OR date BETWEEN ? AND ?) "
            "ORDER BY date DESC, id DESC",
            (user_id, date_from, date_from, date_to),
        ).fetchall()
    finally:
        conn.close()


def get_expense_stats(user_id, date_from=None, date_to=None):
    """Return a row with the total amount and count of a user's expenses."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count "
            "FROM expenses WHERE user_id = ? "
            "AND (? IS NULL OR date BETWEEN ? AND ?)",
            (user_id, date_from, date_from, date_to),
        ).fetchone()
    finally:
        conn.close()


def get_category_totals(user_id, date_from=None, date_to=None):
    """Return a user's total per category, largest first, ties by name."""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT category AS name, SUM(amount) AS total FROM expenses "
            "WHERE user_id = ? "
            "AND (? IS NULL OR date BETWEEN ? AND ?) "
            "GROUP BY category ORDER BY total DESC, name",
            (user_id, date_from, date_from, date_to),
        ).fetchall()
    finally:
        conn.close()
