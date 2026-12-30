# Spec: Registration

## Overview
Make the existing registration page functional. Today `GET /register` renders a
form that posts to `/register`, but no route accepts the POST, so submitting it
returns 405. This step validates the submitted name, email and password, stores
a new user with a hashed password, and sends them to the sign-in page. It builds
on the Step 1 data layer and provides the accounts that later authentication and
expense features need.

## Depends on
- Step 1: Database setup (`users` table, `get_db()`, `init_db()`)

## Routes
- `GET /register` — show the registration form — public (already implemented)
- `POST /register` — validate input and create the user — public
- `GET /login` — existing route; shows a success message when reached with
  `?registered=1` — public

Behaviour of `POST /register`:

| Case | Response |
|---|---|
| Valid input, new email | Create user, redirect to `url_for('login', registered=1)` |
| Missing or blank field | Re-render form with error, status 400 |
| Password shorter than 8 characters | Re-render form with error, status 400 |
| Email already registered | Re-render form with error, status 400 |

Registration does not sign the user in. Sessions, login handling and logout are
out of scope, and the other stub routes stay unchanged.

## Database changes
No schema changes. The `users` table in `database/db.py` already has the needed
columns and a `UNIQUE` constraint on `email`.

New helper in `database/db.py`:

- `create_user(name, email, password)` — hashes the password, inserts the row
  and returns the new user id. Returns `None` if the email already exists
  (catch `sqlite3.IntegrityError`). Closes its connection in all cases.

The `UNIQUE` constraint is case-sensitive, so emails must be trimmed and
lowercased before they are stored.

## Templates
- **Create:** none
- **Modify:**
  - `templates/register.html` — use `url_for('register')` for the form action,
    keep the submitted name and email after an error (never the password), add
    `minlength="8"` to the password input
  - `templates/login.html` — show the success message, and use `url_for('login')`
    for the form action in place of the hardcoded `/login`

## Files to change
- `app.py` — accept `GET` and `POST` on `/register`; import `request`,
  `redirect` and `url_for`
- `database/db.py` — add `create_user()`
- `templates/register.html`
- `templates/login.html`
- `static/css/style.css` — add an `.auth-success` class

## Files to create
None.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- All DB logic stays in `database/db.py`
- Use `url_for()` for every internal link and form action
- Validate on the server; browser validation alone is not enough
- Trim name and email; do not trim or alter the password
- No `session`, `flash` or `secret_key` in this step

## Definition of done
- [ ] `/register` loads with status 200
- [ ] Valid details redirect to `/login?registered=1` and show a success message
- [ ] The new row in `users` has a lowercased email and a hashed password
- [ ] Registering the same email again, in any letter case, shows an error and
      adds no row
- [ ] `demo@spendly.com` is rejected as already registered
- [ ] A blank name (spaces only) shows an error and adds no row
- [ ] A password under 8 characters is rejected by the server, even with browser
      validation bypassed
- [ ] After an error, name and email stay filled in and password is empty
- [ ] `/login` without `?registered=1` shows no success message
- [ ] The app starts without errors on port 5001
