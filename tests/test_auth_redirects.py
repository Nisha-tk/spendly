def test_logged_out_home_shows_landing_page(client):
    assert client.get("/").status_code == 200


def test_login_redirects_to_profile(client):
    response = client.post(
        "/login", data={"email": "demo@spendly.com", "password": "demo123"}
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"


def test_signed_in_home_redirects_to_profile(client):
    client.post("/login", data={"email": "demo@spendly.com", "password": "demo123"})

    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"


def test_stale_session_home_shows_landing_page_and_is_cleared(client):
    with client.session_transaction() as session:
        session["user_id"] = 999999

    assert client.get("/").status_code == 200
    with client.session_transaction() as session:
        assert "user_id" not in session
