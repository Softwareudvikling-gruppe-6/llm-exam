import os

import httpx
import pytest

CREDENTIALS = {"username": "uitester", "password": "ui-tester-password"}


def base_url():
    return os.getenv("TEST_API_URL", "http://localhost:8000").rstrip("/")


@pytest.fixture(scope="session")
def session_cookie():
    with httpx.Client(base_url=base_url(), timeout=30) as client:
        created = client.post("/signup", json=CREDENTIALS)
        assert created.status_code in (201, 409), created.text
        logged_in = client.post("/login", json=CREDENTIALS)
        assert logged_in.status_code == 200, logged_in.text
        token = logged_in.cookies.get("session")
        assert token
        return token


@pytest.fixture
def ui_page(page, session_cookie):
    page.context.add_cookies(
        [
            {
                "name": "session",
                "value": session_cookie,
                "url": base_url(),
                "httpOnly": True,
            }
        ]
    )
    page.goto(base_url(), wait_until="domcontentloaded")
    return page
