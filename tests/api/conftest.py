import os

import httpx
import pytest

CREDENTIALS = {"username": "apitester", "password": "api-tester-password"}


def api_url():
    return os.getenv("TEST_API_URL", "http://localhost:8000")


@pytest.fixture(scope="session")
def client():
    with httpx.Client(base_url=api_url(), timeout=300) as api_client:
        created = api_client.post("/signup", json=CREDENTIALS)
        assert created.status_code in (201, 409), created.text
        logged_in = api_client.post("/login", json=CREDENTIALS)
        assert logged_in.status_code == 200, logged_in.text
        yield api_client
