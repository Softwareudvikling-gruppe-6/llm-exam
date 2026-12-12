import os
import uuid

import httpx
import pytest


@pytest.fixture(scope="session")
def client():
    with httpx.Client(base_url=os.getenv("TEST_API_URL", "http://localhost:8000"), timeout=300) as api_client:
        credentials = {"username": "api_" + uuid.uuid4().hex[:20], "password": "FilmFanPassword1"}
        assert api_client.post("/signup", json=credentials).status_code == 201
        assert api_client.post("/login", json=credentials).status_code == 200
        try:
            yield api_client
        finally:
            api_client.post("/logout")