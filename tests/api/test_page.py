
def test_get_page(client):
    response = client.get("/")

    assert response.status_code == 200

    assert response.headers["content-type"].startswith(
        "text/html"
    )

    assert "<html" in response.text.lower()
