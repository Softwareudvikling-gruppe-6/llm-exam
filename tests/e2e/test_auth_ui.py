import os
import uuid
from urllib.parse import urlparse

import pytest
from playwright.sync_api import expect

PASSWORD = "FilmFanPassword1"


@pytest.fixture
def base_address():
    return os.getenv("TEST_API_URL", "http://localhost:8000").rstrip("/")


@pytest.fixture
def credentials():
    return {"username": "ui_" + uuid.uuid4().hex[:20], "password": PASSWORD}


@pytest.fixture
def registered_user(page, base_address, credentials):
    response = page.request.post(base_address + "/signup", data=credentials)
    assert response.status == 201
    return credentials


def fill_credentials(page, credentials):
    page.get_by_label("Username").fill(credentials["username"])
    page.get_by_label("Password").fill(credentials["password"])


def login(page, base_address, credentials):
    page.goto(base_address + "/login", wait_until="domcontentloaded")
    fill_credentials(page, credentials)
    page.get_by_role("button", name="Login", exact=True).click()
    expect(page).to_have_url(base_address + "/")
    expect(page.get_by_text("Logged in as " + credentials["username"], exact=True)).to_be_visible()


def test_signup_then_login_through_browser(page, base_address, credentials):
    page.goto(base_address + "/", wait_until="domcontentloaded")
    expect(page).to_have_url(base_address + "/login")
    page.get_by_role("link", name="Sign up").click()
    expect(page).to_have_url(base_address + "/signup")
    expect(page.get_by_label("Password")).to_have_attribute("type", "password")
    fill_credentials(page, credentials)
    page.get_by_role("button", name="Sign up", exact=True).click()
    expect(page).to_have_url(base_address + "/login?registered=1")
    expect(page.locator("#auth-status")).to_have_text("Account created. You can now log in.")
    fill_credentials(page, credentials)
    page.get_by_role("button", name="Login", exact=True).click()
    expect(page).to_have_url(base_address + "/")
    expect(page.get_by_text("Logged in as " + credentials["username"], exact=True)).to_be_visible()
    expect(page.get_by_label("Question")).to_be_visible()


def test_duplicate_signup_stays_on_signup_page(page, base_address, registered_user):
    page.goto(base_address + "/signup", wait_until="domcontentloaded")
    fill_credentials(page, {**registered_user, "password": "AnotherPassword22"})
    page.get_by_role("button", name="Sign up", exact=True).click()
    expect(page.locator("#auth-status")).to_have_text("Username already exists.")
    expect(page).to_have_url(base_address + "/signup")
    login(page, base_address, registered_user)


@pytest.mark.parametrize("field, value, validity_flag", [("Username", "ab", "tooShort"), ("Username", "film fan", "patternMismatch"), ("Password", "a" * 14, "tooShort"), ("Password", "", "valueMissing")])
def test_signup_browser_validation_blocks_invalid_input(page, base_address, credentials, field, value, validity_flag):
    page.goto(base_address + "/signup", wait_until="domcontentloaded")
    fill_credentials(page, credentials)
    invalid_input = page.get_by_label(field)
    invalid_input.fill("")
    if value:
        invalid_input.press_sequentially(value)
    requests = []
    page.on("request", lambda request: requests.append(request) if request.method == "POST" and urlparse(request.url).path == "/signup" else None)
    page.get_by_role("button", name="Sign up", exact=True).click()
    assert invalid_input.evaluate("(element, flag) => element.validity[flag]", validity_flag)
    assert invalid_input.evaluate("element => element.validationMessage")
    expect(page).to_have_url(base_address + "/signup")
    assert not requests
    assert page.request.post(base_address + "/signup", data=credentials).status == 201  # No account was created by the rejected form.


def test_signup_rejects_overlong_password(page, base_address, credentials):
    page.goto(base_address + "/signup", wait_until="domcontentloaded")
    fill_credentials(page, {**credentials, "password": "a" * 129})
    page.get_by_role("button", name="Sign up", exact=True).click()
    expect(page.locator("#auth-status")).to_have_text("Password must contain 15-128 characters.")
    expect(page).to_have_url(base_address + "/signup")
    assert page.request.post(base_address + "/signup", data=credentials).status == 201


@pytest.mark.parametrize("field", ["username", "password"])
def test_invalid_login_stays_on_login_page(page, base_address, registered_user, field):
    page.goto(base_address + "/login", wait_until="domcontentloaded")
    invalid_value = "unknown_" + uuid.uuid4().hex[:20] if field == "username" else "WrongPassword123"
    fill_credentials(page, {**registered_user, field: invalid_value})
    page.get_by_role("button", name="Login", exact=True).click()
    expect(page.locator("#auth-status")).to_have_text("Invalid username or password.")
    expect(page).to_have_url(base_address + "/login")
    assert not any(cookie["name"] == "session" for cookie in page.context.cookies())


def test_login_persists_after_reload(page, base_address, registered_user):
    login(page, base_address, registered_user)
    page.reload(wait_until="domcontentloaded")
    expect(page).to_have_url(base_address + "/")
    expect(page.get_by_text("Logged in as " + registered_user["username"], exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Logout")).to_be_visible()


def test_logout_prevents_access_to_question_page(page, base_address, registered_user):
    login(page, base_address, registered_user)
    page.get_by_role("button", name="Logout").click()
    expect(page).to_have_url(base_address + "/login")
    assert not any(cookie["name"] == "session" for cookie in page.context.cookies())
    page.goto(base_address + "/", wait_until="domcontentloaded")
    expect(page).to_have_url(base_address + "/login")
    expect(page.get_by_label("Question")).to_have_count(0)


def test_guest_is_redirected_to_login(page, base_address):
    page.goto(base_address + "/", wait_until="domcontentloaded")
    expect(page).to_have_url(base_address + "/login")
    expect(page.get_by_label("Username")).to_be_visible()
    expect(page.get_by_label("Question")).to_have_count(0)


def test_invalidated_session_redirects_on_ask(page, base_address, registered_user):
    login(page, base_address, registered_user)
    session = next(cookie for cookie in page.context.cookies() if cookie["name"] == "session")
    assert page.request.post(base_address + "/logout").status == 204
    page.context.add_cookies([session])  # Reuse the now-invalid cookie while the original page is still open.
    page.get_by_label("Question").fill("Who directed Festen?")
    page.get_by_role("button", name="Ask", exact=True).click()
    expect(page).to_have_url(base_address + "/login")
