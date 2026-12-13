import os

import pytest


@pytest.fixture
def ui_page(page):
    page.goto(
        os.getenv(
            "TEST_API_URL",
            "http://localhost:8000",
        ),
        wait_until="domcontentloaded",
    )

    return page