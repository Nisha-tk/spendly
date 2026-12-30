import re
from datetime import date

import pytest

import database.db as db
from app import date_presets, months_before


def add_expense(user_id, amount, category, day, description):
    conn = db.get_db()
    try:
        with conn:
            conn.execute(
                "INSERT INTO expenses "
                "(user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, amount, category, day, description),
            )
    finally:
        conn.close()


def sign_in(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id


def profile_page(client, user_id):
    sign_in(client, user_id)
    response = client.get("/profile")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_logged_out_redirects_to_login(client):
    response = client.get("/profile")

    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


def test_demo_user_sees_own_data(client):
    client.post("/login", data={"email": "demo@spendly.com", "password": "demo123"})
    page = client.get("/profile").get_data(as_text=True)

    assert "Demo User" in page
    assert "demo@spendly.com" in page
    assert "₹298.64" in page
    assert '<p class="stat-value">8</p>' in page
    assert '<p class="stat-value">Bills</p>' in page
    assert page.count('<span class="badge ') == 8
    assert page.index("Groceries") < page.index("Gift wrap") < page.index("Lunch")


def test_second_user_sees_only_their_rows(client):
    user_id = db.create_user("Asha Rao", "asha@example.com", "password123")
    add_expense(user_id, 100, "Health", "2026-03-05", "Dentist")

    page = profile_page(client, user_id)

    assert "Dentist" in page
    assert "5 Mar 2026" in page
    assert "₹100.00" in page
    assert "Groceries" not in page


def test_new_user_gets_empty_state(client):
    user_id = db.create_user("New Person", "new@example.com", "password123")

    page = profile_page(client, user_id)

    assert page.count("No expenses yet") == 2
    assert "₹0.00" in page
    assert '<p class="stat-value">0</p>' in page
    assert '<p class="stat-value">—</p>' in page


def test_stale_session_is_cleared(client):
    sign_in(client, 9999)

    response = client.get("/profile")

    assert response.headers["Location"] == "/login"
    with client.session_transaction() as session:
        assert "user_id" not in session


def test_one_word_name_and_missing_description(client):
    user_id = db.create_user("madonna", "m@example.com", "password123")
    add_expense(user_id, 5, "Other", "2026-01-02", None)

    page = profile_page(client, user_id)

    assert '<div class="profile-avatar">M</div>' in page
    assert "<td>—</td>" in page
    assert "<td>None</td>" not in page


def test_tied_categories_are_ordered_by_name(client):
    user_id = db.create_user("Tie Case", "tie@example.com", "password123")
    add_expense(user_id, 10, "Transport", "2026-01-02", "Bus")
    add_expense(user_id, 10, "Food", "2026-01-02", "Snack")

    page = profile_page(client, user_id)

    assert '<p class="stat-value">Food</p>' in page


def test_user_card_shows_the_signed_in_user(client):
    user_id = db.create_user("asha devi rao", "asha@example.com", "password123")
    conn = db.get_db()
    try:
        with conn:
            conn.execute(
                "UPDATE users SET created_at = ? WHERE id = ?",
                ("2026-03-05 10:00:00", user_id),
            )
    finally:
        conn.close()

    page = profile_page(client, user_id)

    assert '<div class="profile-avatar">AR</div>' in page
    assert "asha devi rao" in page
    assert "asha@example.com" in page
    assert "demo@spendly.com" not in page
    assert "Member since 5 March 2026" in page


def test_categories_by_total_and_same_date_newest_first(client):
    user_id = db.create_user("Order Case", "order@example.com", "password123")
    add_expense(user_id, 5, "Bills", "2026-01-02", "Added first")
    add_expense(user_id, 50, "Transport", "2026-01-02", "Added second")

    page = profile_page(client, user_id)

    assert '<p class="stat-value">Transport</p>' in page
    assert page.index("Added second") < page.index("Added first")
    breakdown = page[page.index("By category"):]
    assert breakdown.index("Transport") < breakdown.index("Bills")


@pytest.fixture
def filter_user(app):
    user_id = db.create_user("Filter Case", "filter@example.com", "password123")
    add_expense(user_id, 10, "Food", "2026-03-01", "Early")
    add_expense(user_id, 20, "Bills", "2026-03-10", "Middle")
    add_expense(user_id, 40, "Health", "2026-03-20", "Late")
    return user_id


def filtered_page(client, user_id, query):
    sign_in(client, user_id)
    response = client.get("/profile", query_string=query)
    assert response.status_code == 200
    return response.get_data(as_text=True)


def between(date_from, date_to):
    return {"date_from": date_from, "date_to": date_to}


def active_presets(page):
    return re.findall(r'aria-current="true">([^<]+)</a>', page)


def test_range_applies_to_every_figure_and_includes_both_ends(client, filter_user):
    page = filtered_page(client, filter_user, between("2026-03-01", "2026-03-10"))

    assert "Early" in page
    assert "Middle" in page
    assert "Late" not in page
    assert "₹30.00" in page
    assert '<p class="stat-value">2</p>' in page
    assert '<p class="stat-value">Bills</p>' in page
    assert "Health" not in page
    assert 'name="date_from" value="2026-03-01"' in page
    assert 'name="date_to" value="2026-03-10"' in page


def test_unpadded_and_equal_dates_are_accepted(client, filter_user):
    page = filtered_page(client, filter_user, between("2026-3-10", "2026-03-10"))

    assert "Middle" in page
    assert "₹20.00" in page
    assert 'name="date_from" value="2026-03-10"' in page


@pytest.mark.parametrize(
    "query",
    [
        {},
        {"date_from": "2026-03-10"},
        {"date_to": "2026-03-10"},
        between("not-a-date", "2026-03-10"),
        between("2026-03-10", "2026-02-30"),
        between("", ""),
    ],
)
def test_incomplete_or_malformed_range_is_all_time(client, filter_user, query):
    page = filtered_page(client, filter_user, query)

    assert "₹70.00" in page
    assert active_presets(page) == ["All Time"]
    assert 'role="alert"' not in page
    assert 'name="date_from" value=""' in page
    assert 'name="date_to" value=""' in page


def test_reversed_range_flashes_once_and_shows_all_time(client, filter_user):
    page = filtered_page(client, filter_user, between("2026-03-20", "2026-03-01"))

    assert "Start date must be before end date." in page
    assert "₹70.00" in page
    assert active_presets(page) == ["All Time"]
    later = client.get("/profile").get_data(as_text=True)
    assert "Start date must be before end date." not in later


def test_empty_range_message(client, filter_user):
    page = filtered_page(client, filter_user, between("2027-01-01", "2027-01-31"))

    assert page.count("No expenses in this date range") == 2
    assert "No expenses yet" not in page
    assert "₹0.00" in page
    assert '<p class="stat-value">0</p>' in page


def test_filter_never_shows_another_users_expenses(client, filter_user):
    other = db.create_user("Other Person", "other@example.com", "password123")
    add_expense(other, 999, "Shopping", "2026-03-10", "Not yours")

    page = filtered_page(client, filter_user, between("2026-03-10", "2026-03-10"))

    assert "Middle" in page
    assert "Not yours" not in page
    assert "₹20.00" in page


@pytest.mark.parametrize(
    "today, month, three_back, six_back",
    [
        (date(2026, 1, 3), ("2026-01-01", "2026-01-31"), "2025-10-03", "2025-07-03"),
        (date(2026, 5, 31), ("2026-05-01", "2026-05-31"), "2026-02-28", "2025-11-30"),
        (date(2028, 5, 31), ("2028-05-01", "2028-05-31"), "2028-02-29", "2027-11-30"),
    ],
)
def test_preset_dates(today, month, three_back, six_back):
    presets = date_presets(today)

    assert [(p["label"], p["date_from"], p["date_to"]) for p in presets] == [
        ("This Month", *month),
        ("Last 3 Months", three_back, today.isoformat()),
        ("Last 6 Months", six_back, today.isoformat()),
        ("All Time", None, None),
    ]


def test_months_before_crosses_a_year():
    assert months_before(date(2026, 3, 15), 3) == date(2025, 12, 15)


def test_preset_links_and_highlighting(client, filter_user):
    plain = filtered_page(client, filter_user, {})
    presets = date_presets(date.today())

    assert 'href="/profile"' in plain
    for preset in presets[:3]:
        query = f"date_from={preset['date_from']}&amp;date_to={preset['date_to']}"
        assert f'href="/profile?{query}"' in plain
        page = filtered_page(
            client, filter_user, between(preset["date_from"], preset["date_to"])
        )
        assert active_presets(page) == [preset["label"]]
        assert "filter-custom" not in page

    custom = filtered_page(client, filter_user, between("2026-03-01", "2026-03-10"))
    assert active_presets(custom) == []
    assert "filter-custom" in custom


def test_logged_out_with_dates_redirects_to_login(client):
    response = client.get("/profile?date_from=2026-03-01&date_to=2026-03-10")

    assert response.headers["Location"] == "/login"
