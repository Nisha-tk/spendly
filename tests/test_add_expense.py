import re
import sqlite3
from datetime import date
from html.parser import HTMLParser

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


# --- Additional coverage, derived from .claude/specs/07-add-expense.md ---


class Page(HTMLParser):
    """Collects the form controls and links of a rendered page."""

    def __init__(self, html):
        super().__init__()
        self.forms = []
        self.controls = {}
        self.options = []
        self.selected = []
        self.links = []  # (href, text, is inside <nav>)
        self.buttons = []
        self._nav = 0
        self._href = None
        self._button = False
        self._text = ""
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "nav":
            self._nav += 1
        elif tag == "form":
            self.forms.append(attrs)
        elif tag in ("input", "select") and "name" in attrs:
            self.controls[attrs["name"]] = {"tag": tag, **attrs}
        elif tag == "option":
            self.options.append(attrs.get("value"))
            if "selected" in attrs:
                self.selected.append(attrs.get("value"))
        elif tag == "a":
            self._href, self._text = attrs.get("href"), ""
        elif tag == "button":
            self._button, self._text = True, ""

    def handle_data(self, data):
        self._text += data

    def handle_endtag(self, tag):
        text = " ".join(self._text.split())
        if tag == "nav":
            self._nav -= 1
        elif tag == "a":
            self.links.append((self._href, text, self._nav > 0))
        elif tag == "button":
            self.buttons.append(text)
            self._button = False


def all_expenses():
    """Every row in the expenses table, for all users."""
    conn = db.get_db()
    try:
        rows = conn.execute("SELECT * FROM expenses ORDER BY id").fetchall()
    finally:
        conn.close()
    return [tuple(row) for row in rows]


def test_insert_expense_enforces_foreign_key(app):
    before = all_expenses()

    with pytest.raises(sqlite3.IntegrityError):
        db.insert_expense(9999, 50.0, "Food", "2026-03-20", "Lunch")

    assert all_expenses() == before


def test_form_controls_match_the_spec(signed_in):
    page = Page(signed_in.get("/expenses/add").get_data(as_text=True))
    controls = page.controls

    [form] = [f for f in page.forms if f.get("action") == "/expenses/add"]
    assert form["method"].upper() == "POST"
    assert controls["amount"]["type"] == "number"
    assert controls["amount"]["step"] == "0.01"
    assert controls["amount"]["min"] == "0.01"
    assert "required" in controls["amount"]
    assert controls["category"]["tag"] == "select"
    assert page.options == CATEGORY_NAMES
    assert controls["date"]["type"] == "date"
    assert "required" in controls["date"]
    assert controls["date"]["value"] == date.today().isoformat()
    assert controls["description"]["type"] == "text"
    assert controls["description"]["maxlength"] == "200"
    assert "required" not in controls["description"]


def test_form_has_save_button_and_cancel_link(signed_in):
    page = Page(signed_in.get("/expenses/add").get_data(as_text=True))

    assert "Save Expense" in page.buttons
    assert any(
        href == "/profile" and text.lower() == "cancel"
        for href, text, _ in page.links
    )


def test_form_page_has_no_inline_styles_hex_colours_or_other_currency(
    signed_in,
):
    html = signed_in.get("/expenses/add").get_data(as_text=True)

    assert "<style" not in html
    assert not re.search(r"\sstyle\s*=", html)
    assert not re.search(r"#[0-9a-fA-F]{6}\b", html)
    assert "£" not in html
    assert "$" not in html


@pytest.mark.parametrize("category", CATEGORY_NAMES)
def test_every_listed_category_is_accepted(signed_in, user_id, category):
    response = signed_in.post(
        "/expenses/add", data={**VALID, "category": category}
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"
    assert [row["category"] for row in rows_for(user_id)] == [category]


@pytest.mark.parametrize(
    "field, value",
    [
        ("amount", "0.01"),
        ("date", "2028-02-29"),
        ("description", "x" * 200),
    ],
)
def test_values_on_the_valid_side_of_limits_are_saved(
    signed_in, user_id, field, value
):
    response = signed_in.post("/expenses/add", data={**VALID, field: value})

    assert response.status_code == 302
    [row] = rows_for(user_id)
    assert str(row[field]) == value


def test_description_is_stripped_before_saving(signed_in, user_id):
    signed_in.post(
        "/expenses/add", data={**VALID, "description": "  Team lunch  "}
    )

    assert [row["description"] for row in rows_for(user_id)] == ["Team lunch"]


def test_omitted_description_field_is_saved_as_null(signed_in, user_id):
    data = {k: v for k, v in VALID.items() if k != "description"}

    response = signed_in.post("/expenses/add", data=data)

    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"
    assert [row["description"] for row in rows_for(user_id)] == [None]


def test_sql_in_description_is_stored_as_plain_text(signed_in, user_id):
    text = "x'); DROP TABLE expenses; --"

    signed_in.post("/expenses/add", data={**VALID, "description": text})

    assert [row["description"] for row in rows_for(user_id)] == [text]


@pytest.mark.parametrize(
    "field, value",
    [
        ("category", ""),
        ("category", "food"),
        ("date", "20-03-2026"),
        ("date", "2026/03/20"),
        ("date", "2026-13-01"),
        ("date", "2027-02-29"),
        ("date", "tomorrow"),
    ],
)
def test_more_invalid_values_rerender_form_without_saving(
    signed_in, field, value
):
    before = all_expenses()

    response = signed_in.post("/expenses/add", data={**VALID, field: value})
    page = Page(response.get_data(as_text=True))

    assert response.status_code == 200
    assert "amount" in page.controls
    assert all_expenses() == before


@pytest.mark.parametrize("field", ["amount", "category", "date"])
def test_omitted_required_field_is_rejected(signed_in, field):
    before = all_expenses()
    data = {k: v for k, v in VALID.items() if k != field}

    response = signed_in.post("/expenses/add", data=data)

    assert response.status_code == 200
    assert all_expenses() == before


@pytest.mark.parametrize(
    "field, value",
    [
        ("amount", ""),
        ("amount", "0"),
        ("amount", "abc"),
        ("category", "Travel"),
        ("date", "2026-02-30"),
    ],
)
def test_other_values_are_retained_after_each_error(signed_in, field, value):
    data = {**VALID, "category": "Health", field: value}

    response = signed_in.post("/expenses/add", data=data)
    page = Page(response.get_data(as_text=True))

    assert response.status_code == 200
    if field != "amount":
        assert page.controls["amount"]["value"] == data["amount"]
    elif value == "0":
        assert page.controls["amount"]["value"] == "0"
    if field != "category":
        assert page.selected == ["Health"]
    if field != "date":
        assert page.controls["date"]["value"] == data["date"]
    assert page.controls["description"]["value"] == "Lunch"


def test_logged_out_post_saves_nothing(client):
    before = all_expenses()

    client.post("/expenses/add", data=VALID)

    assert all_expenses() == before


def test_expense_is_saved_only_for_the_signed_in_user(signed_in, user_id):
    other_id = db.create_user("Other Case", "other@example.com", "password123")

    signed_in.post(
        "/expenses/add", data={**VALID, "user_id": str(other_id)}
    )

    assert len(rows_for(user_id)) == 1
    assert rows_for(other_id) == []


def test_new_expense_is_listed_on_profile_in_rupees(signed_in):
    response = signed_in.post(
        "/expenses/add",
        data={**VALID, "description": "Masala dosa"},
        follow_redirects=True,
    )
    html = response.get_data(as_text=True)

    assert response.request.path == "/profile"
    assert "Masala dosa" in html
    assert "₹50.00" in html
    assert "£" not in html
    assert "$" not in html


def test_profile_has_add_expense_link_in_page_and_navbar(signed_in):
    page = Page(signed_in.get("/profile").get_data(as_text=True))
    found = [
        in_nav
        for href, text, in_nav in page.links
        if href == "/expenses/add" and "add expense" in text.lower()
    ]

    assert sorted(found) == [False, True]


@pytest.mark.parametrize("path", ["/", "/expenses/add"])
def test_navbar_shows_add_expense_on_other_pages_when_logged_in(
    signed_in, path
):
    page = Page(signed_in.get(path).get_data(as_text=True))

    assert any(
        href == "/expenses/add" and in_nav for href, _, in_nav in page.links
    )


@pytest.mark.parametrize("path", ["/login", "/register"])
def test_navbar_link_hidden_on_auth_pages_when_logged_out(client, path):
    response = client.get(path)

    assert response.status_code == 200
    assert "/expenses/add" not in response.get_data(as_text=True)
