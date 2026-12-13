import uuid

import httpx
import pytest

PASSWORD = "FilmFanPassword1"
INVALID_USERNAME_MESSAGE = "Username must contain 3-32 letters, digits or underscores."


@pytest.fixture
def guest_client(client):
    with httpx.Client(base_url=client.base_url, timeout=30, follow_redirects=False) as api_client:
        yield api_client


@pytest.fixture
def credentials():
    return {"username": "test_" + uuid.uuid4().hex[:20], "password": PASSWORD}


@pytest.fixture
def registered_user(guest_client, credentials):
    response = guest_client.post("/signup", json=credentials)
    assert response.status_code == 201
    return credentials


@pytest.fixture
def logged_in_user(guest_client, registered_user):
    response = guest_client.post("/login", json=registered_user)
    assert response.status_code == 200
    return registered_user


def test_signup_creates_account_without_logging_in(guest_client, credentials):
    response = guest_client.post("/signup", json=credentials)
    assert response.status_code == 201
    assert response.json() == {"username": credentials["username"]}
    assert "session" not in guest_client.cookies
    login_response = guest_client.post("/login", json=credentials)
    assert login_response.status_code == 200


@pytest.mark.parametrize("length", [3, 32])
def test_signup_accepts_username_boundaries(guest_client, length):
    username = uuid.uuid4().hex[:length]
    response = guest_client.post("/signup", json={"username": username, "password": PASSWORD})
    assert response.status_code == 201
    assert response.json() == {"username": username}


@pytest.mark.parametrize("username", ["", "ab", "a" * 33, "film fan", "film-fan", "filmæfan"])
def test_signup_rejects_invalid_username(guest_client, username):
    response = guest_client.post("/signup", json={"username": username, "password": PASSWORD})
    assert response.status_code == 400
    assert response.json() == {"detail": INVALID_USERNAME_MESSAGE}
    assert guest_client.post("/login", json={"username": username, "password": PASSWORD}).status_code == 401


@pytest.mark.parametrize("length", [15, 128])
def test_signup_accepts_password_boundaries(guest_client, credentials, length):
    credentials["password"] = "a" * length
    response = guest_client.post("/signup", json=credentials)
    assert response.status_code == 201
    assert response.json() == {"username": credentials["username"]}
    assert guest_client.post("/login", json=credentials).status_code == 200


@pytest.mark.parametrize("length", [0, 14, 129])
def test_signup_rejects_invalid_password(guest_client, credentials, length):
    response = guest_client.post("/signup", json={**credentials, "password": "a" * length})
    assert response.status_code == 400
    assert response.json() == {"detail": "Password must contain 15-128 characters."}
    assert guest_client.post("/signup", json=credentials).status_code == 201  # No account was created by the rejected request.


@pytest.mark.parametrize("uppercase", [False, True])
def test_signup_rejects_duplicate_username(guest_client, registered_user, uppercase):
    username = registered_user["username"].upper() if uppercase else registered_user["username"]
    response = guest_client.post("/signup", json={"username": username, "password": "AnotherPassword22"})
    assert response.status_code == 409
    assert response.json() == {"detail": "Username already exists."}
    assert guest_client.post("/login", json=registered_user).status_code == 200


def test_login_sets_session_cookie(guest_client, registered_user):
    response = guest_client.post("/login", json=registered_user)
    assert response.status_code == 200
    assert response.json() == {"username": registered_user["username"]}
    assert guest_client.cookies.get("session")
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "max-age=28800" in cookie
    assert "path=/" in cookie
    assert response.headers["cache-control"] == "no-store"
    page = guest_client.get("/")
    assert page.status_code == 200
    assert registered_user["username"] in page.text
    assert "no-store" in page.headers["cache-control"]


def test_login_accepts_username_with_different_case(guest_client, registered_user):
    response = guest_client.post("/login", json={**registered_user, "username": registered_user["username"].upper()})
    assert response.status_code == 200
    assert response.json() == {"username": registered_user["username"]}


@pytest.mark.parametrize("invalid_field", ["username", "password"])
def test_login_rejects_invalid_credentials(guest_client, registered_user, invalid_field):
    invalid_credentials = dict(registered_user)
    invalid_credentials[invalid_field] = "unknown_" + uuid.uuid4().hex[:20] if invalid_field == "username" else "WrongPassword123"
    response = guest_client.post("/login", json=invalid_credentials)
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid username or password."}
    assert "session" not in guest_client.cookies
    assert guest_client.get("/").status_code == 303


def test_logout_invalidates_session_and_clears_cookie(guest_client, logged_in_user):
    previous_token = guest_client.cookies.get("session")
    response = guest_client.post("/logout")
    assert response.status_code == 204
    assert response.content == b""
    assert "max-age=0" in response.headers["set-cookie"].lower()
    assert "session" not in guest_client.cookies
    page = guest_client.get("/")
    assert page.status_code == 303
    assert page.headers["location"] == "/login"
    guest_client.cookies.set("session", previous_token)
    assert guest_client.post("/ask", json={"question": "Who directed Festen?"}).status_code == 401


def test_logout_is_idempotent(guest_client, logged_in_user):
    assert guest_client.post("/logout").status_code == 204
    assert guest_client.post("/logout").status_code == 204


def test_login_replaces_previous_session(guest_client, logged_in_user):
    previous_token = guest_client.cookies.get("session")
    assert guest_client.post("/login", json=logged_in_user).status_code == 200
    assert guest_client.cookies.get("session") != previous_token
    with httpx.Client(base_url=guest_client.base_url, cookies={"session": previous_token}) as old_client:
        assert old_client.get("/").status_code == 303


@pytest.mark.parametrize("endpoint", ["/signup", "/login"])
def test_guest_can_open_auth_pages(guest_client, endpoint):
    response = guest_client.get(endpoint)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert 'id="username"' in response.text
    assert 'type="password"' in response.text


@pytest.mark.parametrize("endpoint", ["/signup", "/login"])
def test_logged_in_user_is_redirected_from_auth_pages(guest_client, logged_in_user, endpoint):
    response = guest_client.get(endpoint)
    assert response.status_code == 303
    assert response.headers["location"] == "/"


@pytest.mark.parametrize("token", [None, "invalid-session-token"])
def test_guest_cannot_access_question_page_or_api(guest_client, token):
    if token is not None:
        guest_client.cookies.set("session", token)
    page = guest_client.get("/")
    assert page.status_code == 303
    assert page.headers["location"] == "/login"
    response = guest_client.post("/ask", json={"question": "Who directed Festen?"})
    assert response.status_code == 401
    assert response.json() == {"detail": "Login required."}


@pytest.mark.parametrize("endpoint", ["/signup", "/login"])
@pytest.mark.parametrize("payload", [{}, {"username": "filmfan"}, {"password": PASSWORD}, {"username": 123, "password": PASSWORD}, {"username": "filmfan", "password": None}])
def test_auth_rejects_invalid_payload_without_echoing_password(guest_client, endpoint, payload):
    response = guest_client.post(endpoint, json=payload)
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid credentials request."}
    assert PASSWORD not in response.text


@pytest.mark.parametrize("endpoint", ["/signup", "/login"])
def test_auth_rejects_malformed_json(guest_client, endpoint):
    response = guest_client.post(endpoint, content='{"password": "FilmFanPassword1",', headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid credentials request."}
    assert PASSWORD not in response.text


@pytest.mark.parametrize("endpoint", ["/signup", "/login", "/logout", "/ask"])
def test_auth_rejects_cross_origin_post(guest_client, endpoint, credentials):
    response = guest_client.post(endpoint, json={**credentials, "question": "Who directed Festen?"}, headers={"Origin": "https://example.invalid"})
    assert response.status_code == 403
    assert response.json() == {"detail": "Cross-origin request rejected."}


def test_cross_origin_logout_does_not_invalidate_session(guest_client, logged_in_user):
    response = guest_client.post("/logout", headers={"Origin": "https://example.invalid"})
    assert response.status_code == 403
    assert guest_client.get("/").status_code == 200
