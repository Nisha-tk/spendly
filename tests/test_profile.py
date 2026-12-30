import database.db as db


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
