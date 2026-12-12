import os
import uuid

import pytest


@pytest.fixture
def ui_page(page):
    base_address = os.getenv("TEST_API_URL", "http://localhost:8000").rstrip("/")
    credentials = {"username": "ui_" + uuid.uuid4().hex[:20], "password": "FilmFanPassword1"}
    assert page.request.post(base_address + "/signup", data=credentials).status == 201
    assert page.request.post(base_address + "/login", data=credentials).status == 200
    page.goto(base_address + "/", wait_until="domcontentloaded")
    yield page
    page.request.post(base_address + "/logout")