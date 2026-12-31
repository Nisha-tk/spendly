"""Tests for Step 8, derived from .claude/specs/08-edit-expense.md.
"""

import re
from html.parser import HTMLParser

import pytest
from flask import template_rendered

import database.db as db

CATEGORY_NAMES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
]
ORIGINAL = {
    "amount": 12.5,
    "category": "Health",
    "date": "2026-03-05",
    "description": "Pharmacy visit",
}
CHANGED = {
    "amount": "99.0",
    "category": "Bills",
    "date": "2026-04-18",
    "description": "Electricity",
}
MISSING_ID = 999999


class Page(HTMLParser):
    """Collects the form controls, links, table rows and text of a page."""

    def __init__(self, html):
        super().__init__()
        self.forms = []
        self.controls = {}
        self.options = []
        self.selected = []
        self.links = []  # (href, text)
        self.buttons = []
        self.headers = []  # text of each <th>
        self.rows = []  # {"text": str, "links": [(href, text)]} per body row
        self.text = []
        self._open = {}  # tag -> collected text, for a, button and th
        self._href = None
        self._row = None
        self._in_tbody = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.forms.append(attrs)
        elif tag in ("input", "select") and "name" in attrs:
            self.controls[attrs["name"]] = {"tag": tag, **attrs}
        elif tag == "option":
            self.options.append(attrs.get("value"))
            if "selected" in attrs:
                self.selected.append(attrs.get("value"))
        elif tag == "tbody":
            self._in_tbody = True
        elif tag == "tr" and self._in_tbody:
            self._row = {"text": "", "links": []}
        if tag in ("a", "button", "th"):
            self._open[tag] = ""
            if tag == "a":
                self._href = attrs.get("href")

    def handle_data(self, data):
        if data.strip():
            self.text.append(" ".join(data.split()))
        for tag in self._open:
            self._open[tag] += data
        if self._row is not None:
            self._row["text"] += data

    def handle_endtag(self, tag):
        if tag == "tbody":
            self._in_tbody = False
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None
        if tag not in self._open:
            return
        text = " ".join(self._open.pop(tag).split())
        if tag == "a":
            self.links.append((self._href, text))
            if self._row is not None:
                self._row["links"].append((self._href, text))
        elif tag == "button":
            self.buttons.append(text)
        else:
            self.headers.append(text)


def add_expense(user_id, **changes):
    values = {**ORIGINAL, **changes}
    return db.insert_expense(
        user_id,
        values["amount"],
        values["category"],
        values["date"],
        values["description"],
    )


def stored(expense_id):
    """The full stored row, read directly so no helper under test is used."""
    conn = db.get_db()
    try:
        row = conn.execute(
            "SELECT * FROM expenses WHERE id = ?", (expense_id,)
        ).fetchone()
    finally:
        conn.close()
    return dict(row)


def all_expenses():
    conn = db.get_db()
    try:
        rows = conn.execute("SELECT * FROM expenses ORDER BY id").fetchall()
    finally:
        conn.close()
    return [tuple(row) for row in rows]


def url(expense_id):
    return f"/expenses/{expense_id}/edit"


def get_page(client, expense_id):
    response = client.get(url(expense_id))
    assert response.status_code == 200
    return Page(response.get_data(as_text=True))


def error_text(client, expense_id, response):
    """Visible text on a re-rendered form that a fresh form does not have."""
    fresh = get_page(client, expense_id).text
    page = Page(response.get_data(as_text=True))
    return [text for text in page.text if text not in fresh]


@pytest.fixture
def user_id(app):
    return db.create_user("Edit Case", "edit@example.com", "password123")


@pytest.fixture
def other_id(app):
    return db.create_user("Other Case", "other@example.com", "password123")


@pytest.fixture
def expense_id(user_id):
    return add_expense(user_id)


@pytest.fixture
def other_expense_id(other_id):
    return add_expense(other_id, description="Someone else's secret")


@pytest.fixture
def signed_in(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


# --- get_expense_by_id ---


def test_get_expense_by_id_returns_the_owned_row(user_id, expense_id):
    row = db.get_expense_by_id(expense_id, user_id)

    assert row["id"] == expense_id
    for column, value in ORIGINAL.items():
        assert row[column] == value


def test_get_expense_by_id_returns_none_for_wrong_user(expense_id, other_id):
    assert db.get_expense_by_id(expense_id, other_id) is None


def test_get_expense_by_id_returns_none_for_missing_id(user_id):
    assert db.get_expense_by_id(MISSING_ID, user_id) is None


# --- update_expense ---


def test_update_expense_changes_the_amount(user_id, expense_id):
    db.update_expense(
        expense_id, user_id, 99.0, "Health", "2026-03-05", "Pharmacy visit"
    )

    assert stored(expense_id)["amount"] == 99.0


def test_update_expense_writes_every_field_of_only_that_row(
    user_id, expense_id
):
    untouched_id = add_expense(user_id, description="Untouched")
    before = stored(expense_id)
    untouched = stored(untouched_id)

    db.update_expense(
        expense_id, user_id, 99.0, "Bills", "2026-04-18", None
    )

    assert stored(expense_id) == {
        **before,
        "amount": 99.0,
        "category": "Bills",
        "date": "2026-04-18",
        "description": None,
    }
    assert stored(untouched_id) == untouched


def test_update_expense_by_wrong_user_changes_nothing(expense_id, other_id):
    before = all_expenses()

    db.update_expense(
        expense_id, other_id, 99.0, "Bills", "2026-04-18", "Hijacked"
    )

    assert all_expenses() == before


def test_transaction_list_includes_expense_ids(user_id, expense_id):
    [row] = db.get_expenses_by_user(user_id)

    assert row["id"] == expense_id


# --- Access control ---


@pytest.mark.parametrize("method", ["get", "post"])
def test_logged_out_redirects_to_login_and_changes_nothing(
    client, expense_id, method
):
    before = all_expenses()

    response = getattr(client, method)(url(expense_id), data=CHANGED)

    assert response.status_code == 302
    assert response.headers["Location"] == "/login"
    assert all_expenses() == before


@pytest.mark.parametrize("method", ["get", "post"])
def test_other_users_expense_returns_404_and_is_unchanged(
    signed_in, other_expense_id, method
):
    before = all_expenses()

    response = getattr(signed_in, method)(url(other_expense_id), data=CHANGED)

    assert response.status_code == 404
    assert "Someone else" not in response.get_data(as_text=True)
    assert all_expenses() == before


def test_invalid_post_to_other_users_expense_returns_404(
    signed_in, other_expense_id
):
    before = all_expenses()

    response = signed_in.post(
        url(other_expense_id), data={**CHANGED, "amount": "0"}
    )

    assert response.status_code == 404
    assert all_expenses() == before


@pytest.mark.parametrize("method", ["get", "post"])
def test_missing_expense_returns_404(signed_in, expense_id, method):
    before = all_expenses()

    response = getattr(signed_in, method)(url(MISSING_ID), data=CHANGED)

    assert response.status_code == 404
    assert all_expenses() == before


# --- The form ---


def test_form_is_prefilled_with_current_values(signed_in, expense_id):
    page = get_page(signed_in, expense_id)

    assert float(page.controls["amount"]["value"]) == ORIGINAL["amount"]
    assert page.selected == [ORIGINAL["category"]]
    assert page.controls["date"]["value"] == ORIGINAL["date"]
    assert page.controls["description"]["value"] == ORIGINAL["description"]


@pytest.mark.parametrize("category", CATEGORY_NAMES)
def test_current_category_is_preselected(signed_in, user_id, category):
    expense_id = add_expense(user_id, category=category)

    page = get_page(signed_in, expense_id)

    assert page.options == CATEGORY_NAMES
    assert page.selected == [category]


def test_missing_description_is_shown_as_an_empty_field(signed_in, user_id):
    expense_id = add_expense(user_id, description=None)

    page = get_page(signed_in, expense_id)

    assert page.controls["description"].get("value", "") == ""


def test_form_controls_match_the_spec(signed_in, expense_id):
    page = get_page(signed_in, expense_id)
    controls = page.controls

    [form] = [f for f in page.forms if f.get("action") == url(expense_id)]
    assert form["method"].upper() == "POST"
    assert controls["amount"]["type"] == "number"
    assert controls["amount"]["step"] == "0.01"
    assert controls["amount"]["min"] == "0.01"
    assert "required" in controls["amount"]
    assert controls["category"]["tag"] == "select"
    assert controls["date"]["type"] == "date"
    assert "required" in controls["date"]
    assert controls["description"]["type"] == "text"
    assert controls["description"]["maxlength"] == "200"
    assert "required" not in controls["description"]


def test_form_has_save_button_and_cancel_link(signed_in, expense_id):
    page = get_page(signed_in, expense_id)

    assert "Save Changes" in page.buttons
    assert any(
        href == "/profile" and text.lower() == "cancel"
        for href, text in page.links
    )


def test_form_uses_the_edit_template_which_extends_base(
    app, signed_in, expense_id
):
    names = []

    def record(sender, template, context, **extra):
        names.append(template.name)

    with template_rendered.connected_to(record, app):
        response = signed_in.get(url(expense_id))

    assert names == ["edit_expense.html"]
    assert "<nav" in response.get_data(as_text=True)
    source = app.jinja_loader.get_source(app.jinja_env, "edit_expense.html")[0]
    assert re.search(r"{%-?\s*extends\s+[\"']base\.html[\"']", source)


def test_form_page_has_no_inline_styles_hex_colours_or_other_currency(
    signed_in, expense_id
):
    html = signed_in.get(url(expense_id)).get_data(as_text=True)

    assert "<style" not in html
    assert not re.search(r"\sstyle\s*=", html)
    assert not re.search(r"#[0-9a-fA-F]{6}\b", html)
    assert "£" not in html
    assert "$" not in html


# --- Successful updates ---


def test_valid_post_redirects_to_profile_and_updates_the_row(
    signed_in, expense_id
):
    before = stored(expense_id)

    response = signed_in.post(url(expense_id), data=CHANGED)

    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"
    assert stored(expense_id) == {**before, **CHANGED, "amount": 99.0}


def test_update_does_not_add_or_alter_other_rows(
    signed_in, user_id, expense_id, other_expense_id
):
    sibling_id = add_expense(user_id, description="Sibling")
    sibling = stored(sibling_id)
    other = stored(other_expense_id)
    count = len(all_expenses())

    signed_in.post(url(expense_id), data=CHANGED)

    assert len(all_expenses()) == count
    assert stored(sibling_id) == sibling
    assert stored(other_expense_id) == other


def test_updated_values_appear_in_the_transaction_list(signed_in, expense_id):
    response = signed_in.post(
        url(expense_id), data=CHANGED, follow_redirects=True
    )

    assert response.request.path == "/profile"
    page = Page(response.get_data(as_text=True))
    [row] = [
        r for r in page.rows if (url(expense_id), "Edit") in r["links"]
    ]
    assert "Electricity" in row["text"]
    assert "Bills" in row["text"]
    assert "₹99" in row["text"]
    assert "Pharmacy visit" not in row["text"]


@pytest.mark.parametrize("category", CATEGORY_NAMES)
def test_every_listed_category_is_accepted(signed_in, expense_id, category):
    response = signed_in.post(
        url(expense_id), data={**CHANGED, "category": category}
    )

    assert response.status_code == 302
    assert stored(expense_id)["category"] == category


def test_smallest_amount_allowed_by_the_form_is_saved(signed_in, expense_id):
    response = signed_in.post(
        url(expense_id), data={**CHANGED, "amount": "0.01"}
    )

    assert response.status_code == 302
    assert stored(expense_id)["amount"] == 0.01


@pytest.mark.parametrize("description", ["", "   ", None])
def test_blank_or_omitted_description_is_saved_as_null(
    signed_in, expense_id, description
):
    data = {**CHANGED, "description": description}
    if description is None:
        del data["description"]

    response = signed_in.post(url(expense_id), data=data)

    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"
    assert stored(expense_id)["description"] is None


def test_description_is_stripped_before_saving(signed_in, expense_id):
    signed_in.post(
        url(expense_id), data={**CHANGED, "description": "  Team lunch  "}
    )

    assert stored(expense_id)["description"] == "Team lunch"


def test_sql_in_description_is_stored_as_plain_text(signed_in, expense_id):
    text = "x'); DROP TABLE expenses; --"

    signed_in.post(url(expense_id), data={**CHANGED, "description": text})

    assert stored(expense_id)["description"] == text


# --- Validation ---


@pytest.mark.parametrize(
    "field, value",
    [
        ("amount", None),
        ("amount", ""),
        ("amount", "0"),
        ("amount", "-0.01"),
        ("amount", "abc"),
        ("amount", "nan"),
        ("category", None),
        ("category", ""),
        ("category", "Travel"),
        ("category", "food"),
        ("date", None),
        ("date", ""),
        ("date", "tomorrow"),
        ("date", "18-04-2026"),
        ("date", "2026/04/18"),
        ("date", "2026-13-01"),
        ("date", "2026-02-30"),
        ("date", "2027-02-29"),
    ],
)
def test_invalid_input_rerenders_with_error_and_changes_nothing(
    signed_in, expense_id, field, value
):
    """A value of None means the field is left out of the request."""
    data = {**CHANGED, field: value}
    if value is None:
        del data[field]
    before = all_expenses()

    response = signed_in.post(url(expense_id), data=data)

    assert response.status_code == 200
    page = Page(response.get_data(as_text=True))
    assert any(f.get("action") == url(expense_id) for f in page.forms)
    assert error_text(signed_in, expense_id, response)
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
def test_submitted_values_are_retained_after_an_error(
    signed_in, expense_id, field, value
):
    data = {**CHANGED, field: value}

    response = signed_in.post(url(expense_id), data=data)
    page = Page(response.get_data(as_text=True))

    assert response.status_code == 200
    if field != "amount":
        assert page.controls["amount"]["value"] == data["amount"]
    elif value in ("", "0"):
        assert page.controls["amount"].get("value", "") == value
    if field != "category":
        assert page.selected == [data["category"]]
    if field != "date":
        assert page.controls["date"]["value"] == data["date"]
    assert page.controls["description"]["value"] == data["description"]


def test_cleared_description_stays_cleared_after_an_error(
    signed_in, expense_id
):
    response = signed_in.post(
        url(expense_id), data={**CHANGED, "amount": "0", "description": ""}
    )
    page = Page(response.get_data(as_text=True))

    assert page.controls["description"].get("value", "") == ""


# --- Profile page links ---


def test_profile_table_has_actions_column(signed_in, expense_id):
    page = Page(signed_in.get("/profile").get_data(as_text=True))

    assert "Actions" in page.headers


def test_each_profile_row_links_to_its_own_edit_page(
    signed_in, user_id, other_expense_id
):
    ids = {
        name: add_expense(user_id, description=name)
        for name in ("First row", "Second row", "Third row")
    }

    page = Page(signed_in.get("/profile").get_data(as_text=True))

    for name, expense_id in ids.items():
        [row] = [r for r in page.rows if name in r["text"]]
        assert (url(expense_id), "Edit") in row["links"]
    edit_links = [href for href, text in page.links if text == "Edit"]
    assert sorted(edit_links) == sorted(url(i) for i in ids.values())


def test_profile_without_expenses_has_no_edit_links(
    signed_in, other_expense_id
):
    response = signed_in.get("/profile")
    page = Page(response.get_data(as_text=True))

    assert response.status_code == 200
    assert not [href for href, _ in page.links if href.endswith("/edit")]
