"""Tests for Step 9, derived from .claude/specs/09-delete-expense.md.

The spec places delete_expense in database/queries.py. That file does not
exist; the helper lives in database/db.py.
"""

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from flask import template_rendered

import database.db as db

STYLESHEET = Path(__file__).resolve().parent.parent / "static/css/profile.css"
MISSING_ID = 999999


class Rows(HTMLParser):
    """Collects the table body rows of a page with their links and forms."""

    def __init__(self, html):
        super().__init__()
        self.rows = []  # {"text": str, "links": [...], "forms": [...]}
        self.forms = []  # every form on the page
        self._row = None
        self._form = None
        self._link = None
        self._button = None
        self._in_tbody = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "tbody":
            self._in_tbody = True
        elif tag == "tr" and self._in_tbody:
            self._row = {"text": "", "links": [], "forms": []}
        elif tag == "form":
            self._form = {"attrs": attrs, "buttons": []}
            self.forms.append(self._form)
            if self._row is not None:
                self._row["forms"].append(self._form)
        elif tag == "a":
            self._link = [attrs.get("href"), ""]
        elif tag == "button":
            self._button = {"attrs": attrs, "text": ""}

    def handle_data(self, data):
        if self._row is not None:
            self._row["text"] += data
        if self._link is not None:
            self._link[1] += data
        if self._button is not None:
            self._button["text"] += data

    def handle_endtag(self, tag):
        if tag == "tbody":
            self._in_tbody = False
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None
        elif tag == "form":
            self._form = None
        elif tag == "a" and self._link is not None:
            if self._row is not None:
                href, text = self._link
                self._row["links"].append((href, text.strip()))
            self._link = None
        elif tag == "button" and self._button is not None:
            self._button["text"] = self._button["text"].strip()
            if self._form is not None:
                self._form["buttons"].append(self._button)
            self._button = None


def add_expense(user_id, description):
    return db.insert_expense(
        user_id, 12.5, "Health", "2026-03-05", description
    )


def all_expenses():
    """Every stored row, read directly so no helper under test is used."""
    conn = db.get_db()
    try:
        rows = conn.execute("SELECT * FROM expenses ORDER BY id").fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def without(rows, expense_id):
    return [row for row in rows if row["id"] != expense_id]


def url(expense_id):
    return f"/expenses/{expense_id}/delete"


def profile_page(client):
    response = client.get("/profile")
    assert response.status_code == 200
    return Rows(response.get_data(as_text=True))


def delete_forms(page):
    return [
        form
        for form in page.forms
        if re.fullmatch(r"/expenses/\d+/delete", form["attrs"].get("action", ""))
    ]


@pytest.fixture
def user_id(app):
    return db.create_user("Delete Case", "delete@example.com", "password123")


@pytest.fixture
def other_id(app):
    return db.create_user("Other Case", "other@example.com", "password123")


@pytest.fixture
def expense_id(user_id):
    return add_expense(user_id, "Doomed expense")


@pytest.fixture
def sibling_id(user_id):
    return add_expense(user_id, "Surviving expense")


@pytest.fixture
def other_expense_id(other_id):
    return add_expense(other_id, "Someone else's secret")


@pytest.fixture
def signed_in(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


# --- delete_expense ---


def test_delete_expense_removes_only_the_owned_row(
    user_id, expense_id, sibling_id, other_expense_id
):
    before = all_expenses()

    db.delete_expense(expense_id, user_id)

    assert all_expenses() == without(before, expense_id)


def test_delete_expense_by_wrong_user_leaves_the_row(expense_id, other_id):
    before = all_expenses()

    db.delete_expense(expense_id, other_id)

    assert all_expenses() == before


def test_delete_expense_with_missing_id_changes_nothing(user_id, expense_id):
    before = all_expenses()

    db.delete_expense(MISSING_ID, user_id)

    assert all_expenses() == before


def test_delete_expense_closes_its_connection(
    monkeypatch, user_id, expense_id
):
    opened = []
    real_get_db = db.get_db

    def recording_get_db():
        conn = real_get_db()
        opened.append(conn)
        return conn

    monkeypatch.setattr(db, "get_db", recording_get_db)

    db.delete_expense(expense_id, user_id)

    assert opened
    for conn in opened:
        with pytest.raises(db.sqlite3.ProgrammingError):
            conn.execute("SELECT 1")


# --- Access control and methods ---


@pytest.mark.parametrize("target", ["existing", "missing"])
def test_logged_out_post_redirects_to_login_and_changes_nothing(
    client, expense_id, target
):
    before = all_expenses()

    response = client.post(
        url(expense_id if target == "existing" else MISSING_ID)
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/login"
    assert all_expenses() == before


def test_other_users_expense_returns_404_and_is_kept(
    signed_in, other_expense_id
):
    before = all_expenses()

    response = signed_in.post(url(other_expense_id))

    assert response.status_code == 404
    assert all_expenses() == before


def test_missing_expense_returns_404_and_changes_nothing(
    signed_in, expense_id
):
    before = all_expenses()

    response = signed_in.post(url(MISSING_ID))

    assert response.status_code == 404
    assert all_expenses() == before


def test_deleting_the_same_expense_twice_returns_404(
    signed_in, expense_id, sibling_id
):
    signed_in.post(url(expense_id))
    after_first = all_expenses()

    response = signed_in.post(url(expense_id))

    assert response.status_code == 404
    assert all_expenses() == after_first


@pytest.mark.parametrize("target", ["own", "other", "missing"])
def test_get_returns_405_and_deletes_nothing_when_logged_in(
    signed_in, expense_id, other_expense_id, target
):
    ids = {"own": expense_id, "other": other_expense_id, "missing": MISSING_ID}
    before = all_expenses()

    response = signed_in.get(url(ids[target]))

    assert response.status_code == 405
    assert all_expenses() == before


def test_get_returns_405_and_deletes_nothing_when_logged_out(
    client, expense_id
):
    before = all_expenses()

    response = client.get(url(expense_id))

    assert response.status_code == 405
    assert all_expenses() == before


# --- Successful deletion ---


def test_post_redirects_to_profile_and_removes_only_that_row(
    signed_in, expense_id, sibling_id, other_expense_id
):
    before = all_expenses()

    response = signed_in.post(url(expense_id))

    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"
    assert all_expenses() == without(before, expense_id)


def test_successful_delete_renders_no_template(app, signed_in, expense_id):
    names = []

    def record(sender, template, context, **extra):
        names.append(template.name)

    with template_rendered.connected_to(record, app):
        response = signed_in.post(url(expense_id))

    assert response.status_code == 302
    assert names == []


def test_deleted_expense_no_longer_appears_on_profile(
    signed_in, expense_id, sibling_id
):
    assert any(
        "Doomed expense" in row["text"]
        for row in profile_page(signed_in).rows
    )

    response = signed_in.post(url(expense_id), follow_redirects=True)

    assert response.status_code == 200
    assert response.request.path == "/profile"
    html = response.get_data(as_text=True)
    assert "Doomed expense" not in html
    assert "Surviving expense" in html


def test_deleting_the_last_expense_leaves_no_delete_buttons(
    signed_in, expense_id
):
    response = signed_in.post(url(expense_id), follow_redirects=True)

    assert response.status_code == 200
    assert response.request.path == "/profile"
    html = response.get_data(as_text=True)
    assert "Doomed expense" not in html
    assert delete_forms(Rows(html)) == []


# --- Profile page ---


def test_each_profile_row_has_edit_and_delete_for_its_own_expense(
    signed_in, user_id, other_expense_id
):
    ids = {
        name: add_expense(user_id, name)
        for name in ("First row", "Second row", "Third row")
    }

    page = profile_page(signed_in)

    for name, expense_id in ids.items():
        [row] = [r for r in page.rows if name in r["text"]]
        assert (f"/expenses/{expense_id}/edit", "Edit") in row["links"]
        [form] = row["forms"]
        assert form["attrs"]["action"] == url(expense_id)
        assert [b["text"] for b in form["buttons"]] == ["Delete"]
    assert len(delete_forms(page)) == len(ids)


def test_delete_form_posts_with_a_submit_button_and_confirm_dialog(
    signed_in, expense_id
):
    """A handler that returns confirm() is what makes Cancel block the POST."""
    [form] = delete_forms(profile_page(signed_in))

    assert form["attrs"]["method"].upper() == "POST"
    assert (
        form["attrs"].get("onsubmit", "").rstrip("; ")
        == "return confirm('Delete this expense?')"
    )
    [button] = form["buttons"]
    assert button["attrs"].get("type") == "submit"
    assert "btn-delete" in button["attrs"].get("class", "").split()


def test_delete_form_has_no_inline_design_values(signed_in, expense_id):
    [form] = delete_forms(profile_page(signed_in))

    style = form["attrs"].get("style", "").replace(" ", "").rstrip(";")
    assert style in ("", "display:inline")
    for button in form["buttons"]:
        assert "style" not in button["attrs"]


def test_profile_shows_rupees_and_no_other_currency(signed_in, expense_id):
    html = signed_in.get("/profile").get_data(as_text=True)

    assert "₹" in html
    assert "£" not in html
    assert "$" not in html


def test_btn_delete_style_uses_css_variables_and_no_hex_colours():
    css = re.sub(
        r"/\*.*?\*/", "", STYLESHEET.read_text(encoding="utf-8"), flags=re.S
    )
    blocks = [
        body
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        if re.search(r"\.btn-delete(?![\w-])", selector)
    ]

    assert blocks, "profile.css has no .btn-delete rule"
    assert any("var(--" in body for body in blocks)
    for body in blocks:
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", body)
