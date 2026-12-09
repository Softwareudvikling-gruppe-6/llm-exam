import os

import httpx
import pytest


@pytest.fixture(scope="session")
def client():
    with httpx.Client(
        base_url=os.getenv(
            "TEST_API_URL",
            "http://localhost:8000",
        ),
        timeout=300,
    ) as api_client:
        yield api_client