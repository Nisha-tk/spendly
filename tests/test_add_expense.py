from datetime import date

import pytest

import database.db as db

VALID = {
    "amount": "50.0",
    "category": "Food",
    "date": "2026-03-20",
    "description": "Lunch",
}
CATEGORY_NAMES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
]


@pytest.fixture
def user_id(app):
    return db.create_user("Add Case", "add@example.com", "password123")


@pytest.fixture
def signed_in(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


def rows_for(user_id):
    return db.get_expenses_by_user(user_id)


@pytest.mark.parametrize("description", ["Lunch", None])
def test_insert_expense(user_id, description):
    new_id = db.insert_expense(user_id, 50.0, "Food", "2026-03-20", description)

    [row] = rows_for(user_id)
    assert dict(row) == {
        "id": new_id,
        "amount": 50.0,
        "category": "Food",
        "date": "2026-03-20",
        "description": description,
    }


@pytest.mark.parametrize("method", ["get", "post"])
def test_logged_out_redirects_to_login(client, method):
    response = getattr(client, method)("/expenses/add")

    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


@pytest.mark.parametrize("method", ["get", "post"])
def test_stale_session_redirects_to_login(client, method):
    with client.session_transaction() as session:
        session["user_id"] = 9999

    response = getattr(client, method)("/expenses/add", data=VALID)

    assert response.headers["Location"] == "/login"


def test_form_has_all_fields(signed_in):
    response = signed_in.get("/expenses/add")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'method="POST" action="/expenses/add"' in page
    assert page.count("<option ") == 7
    for name in CATEGORY_NAMES:
        assert f'<option value="{name}">{name}</option>' in page
    assert f'value="{date.today().isoformat()}"' in page


def test_valid_expense_is_saved_and_listed(signed_in, user_id):
    response = signed_in.post("/expenses/add", data=VALID)

    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"
    [row] = rows_for(user_id)
    assert (row["amount"], row["category"], row["date"], row["description"]) == (
        50.0,
        "Food",
        "2026-03-20",
        "Lunch",
    )
    assert "Lunch" in signed_in.get("/profile").get_data(as_text=True)


@pytest.mark.parametrize("description", ["", "   "])
def test_blank_description_is_stored_as_null(signed_in, user_id, description):
    signed_in.post("/expenses/add", data={**VALID, "description": description})

    assert rows_for(user_id)[0]["description"] is None


def test_values_are_normalised(signed_in, user_id):
    data = {**VALID, "amount": "12.345678", "date": "2026-3-1"}

    signed_in.post("/expenses/add", data=data)

    [row] = rows_for(user_id)
    assert (row["amount"], row["date"]) == (12.35, "2026-03-01")


@pytest.mark.parametrize(
    "field, value, message",
    [
        ("amount", "", "as a number"),
        ("amount", "abc", "as a number"),
        ("amount", "nan", "as a number"),
        ("amount", "inf", "as a number"),
        ("amount", "0", "must be between"),
        ("amount", "-5", "must be between"),
        ("amount", "0.001", "must be between"),
        ("amount", "10000000.01", "must be between"),
        ("category", "Travel", "Choose a category"),
        ("date", "", "valid date"),
        ("date", "2026-02-30", "valid date"),
        ("description", "x" * 201, "200 characters"),
    ],
)
def test_invalid_input_shows_error(signed_in, user_id, field, value, message):
    response = signed_in.post("/expenses/add", data={**VALID, field: value})

    assert response.status_code == 200
    assert message in response.get_data(as_text=True)
    assert rows_for(user_id) == []


def test_missing_fields_show_error(signed_in, user_id):
    response = signed_in.post("/expenses/add", data={})

    assert response.status_code == 200
    assert "as a number" in response.get_data(as_text=True)
    assert rows_for(user_id) == []


def test_submitted_values_are_kept_after_an_error(signed_in):
    data = {**VALID, "amount": "0", "category": "Bills"}

    page = signed_in.post("/expenses/add", data=data).get_data(as_text=True)

    assert 'value="0"' in page
    assert '<option value="Bills" selected>' in page
    assert 'value="2026-03-20"' in page
    assert 'value="Lunch"' in page


def test_links_to_the_form(signed_in):
    page = signed_in.get("/profile").get_data(as_text=True)

    # One in the navbar and one beside the transaction history.
    assert page.count('href="/expenses/add"') == 2


def test_navbar_link_hidden_when_logged_out(client):
    assert "/expenses/add" not in client.get("/").get_data(as_text=True)
