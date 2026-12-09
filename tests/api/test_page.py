from time import perf_counter

import pytest


def test_get_page(client):
    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "<html" in response.text.lower()


def test_page_response_time(client):
    start = perf_counter()

    response = client.get("/")

    elapsed = perf_counter() - start

    assert response.status_code == 200
    assert elapsed < 2.0


# Negative API testing
@pytest.mark.parametrize("method", [
    "POST",
    "PUT",
    "DELETE",
    "PATCH",
])
def test_page_invalid_method(client, method):
    response = client.request(method, "/")

    assert response.status_code == 405
    assert response.json()["detail"] == "Method Not Allowed"


def test_nonexistent_endpoint(client):
    response = client.get("/nonexistent")

    assert response.status_code == 404
    assert response.json()["detail"] == "Not Found"