import json

import pytest


@pytest.mark.parametrize(
    "notes",
    [False, True],
    ids=["without_rag", "with_rag"],
)
def test_ask(client, notes):
    response = client.post(
        "/ask",
        json={
            "question": "Who directed Jagten (2012)?",
            "notes": notes,
        },
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/x-ndjson"
    )

    events = [
        json.loads(line)
        for line in response.text.splitlines()
        if line.strip()
    ]

    answer = "".join(
        event.get("delta", "") for event in events
    )

    sources = [
        source
        for event in events
        for source in event.get("sources", [])
    ]

    assert answer.strip()

    if notes:
        assert "thomas vinterberg" in answer.casefold()
        assert sources

        assert any(
            "thomas vinterberg" in source["text"].casefold()
            for source in sources
        )
    else:
        assert sources == []


def test_rag_enabled_by_default(client):
    response = client.post(
        "/ask",
        json={
            "question": "Who directed Jagten (2012)?",
        },
    )

    assert response.status_code == 200

    events = [
        json.loads(line)
        for line in response.text.splitlines()
        if line.strip()
    ]

    sources = [
        source
        for event in events
        for source in event.get("sources", [])
    ]

    assert sources

    assert any(
        "thomas vinterberg" in source["text"].casefold()
        for source in sources
    )


@pytest.mark.parametrize(
    "payload, invalid_field",
    [
        ({}, "question"),
        ({"question": None}, "question"),
        ({"question": 123}, "question"),
        (
            {"question": "Hello", "notes": "invalid"},
            "notes",
        ),
        (
            {"question": "Hello", "notes": None},
            "notes",
        ),
    ],
    ids=[
        "missing_question",
        "null_question",
        "invalid_question_type",
        "invalid_notes_type",
        "null_notes",
    ],
)
def test_ask_invalid_payload(
    client,
    payload,
    invalid_field,
):
    response = client.post("/ask", json=payload)

    assert response.status_code == 422

    assert any(
        error["loc"][-1] == invalid_field
        for error in response.json()["detail"]
    )


def test_ask_invalid_json(client):
    response = client.post(
        "/ask",
        content='{"question":',
        headers={
            "Content-Type": "application/json",
        },
    )

    assert response.status_code == 422

    assert isinstance(
        response.json()["detail"],
        list,
    )


def test_ask_rejects_get_request(client):
    response = client.get("/ask")

    assert response.status_code == 405
    assert "POST" in response.headers["allow"]