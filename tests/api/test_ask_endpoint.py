import json
from time import perf_counter

import pytest


def parse_events(response):
    return [
        json.loads(line)
        for line in response.text.splitlines()
        if line.strip()
    ]


def collect_answer(events):
    return "".join(
        event.get("delta", "")
        for event in events
    )


# Positive API testing
# Decision Table Testing (DTT)
@pytest.mark.parametrize(
    "notes, sources, expected_answer",
    [
        (
            False,
            [],
            "Thomas Vinterberg.",
        ),
        (
            True,
            [],
            "The notes do not cover it.",
        ),
        (
            True,
            [{
                "text": "Jagten (2012). directed by Thomas Vinterberg.",
                "score": 0.95,
            }],
            "Thomas Vinterberg.",
        ),
    ],
    ids=[
        "rag_disabled",
        "rag_enabled_no_sources",
        "rag_enabled_with_sources",
    ],
)
def test_ask_positive(
    client, api_app, notes, sources, expected_answer
):
    _, _, mock_search = api_app

    mock_search.return_value = sources

    response = client.post("/ask", json={
        "question": "Who directed Jagten?",
        "notes": notes,
    })

    assert response.status_code == 200

    assert response.headers["content-type"].startswith(
        "application/x-ndjson"
    )

    events = parse_events(response)

    assert all(isinstance(event, dict) for event in events)

    if notes and not sources:
        assert {
            "answer": expected_answer,
            "sources": [],
        } in events
    else:
        assert {"sources": sources} in events
        assert collect_answer(events) == expected_answer


def test_ask_default_notes(client, api_app):
    _, _, mock_search = api_app

    response = client.post("/ask", json={
        "question": "Who directed Jagten?"
    })

    assert response.status_code == 200

    mock_search.assert_called_once()

    events = parse_events(response)

    assert {
        "answer": "The notes do not cover it.",
        "sources": [],
    } in events


# Negative API testing
# Equivalence Partitioning (EP)
@pytest.mark.parametrize(
    "payload, invalid_field",
    [
        ({}, "question"),
        ({"question": None}, "question"),
        ({"question": 123}, "question"),
        ({"question": []}, "question"),
        ({"question": {}}, "question"),
        (
            {"question": "Hello", "notes": "invalid"},
            "notes",
        ),
        (
            {"question": "Hello", "notes": None},
            "notes",
        ),
    ],
)
def test_ask_invalid_payload(
    client, api_app, payload, invalid_field
):
    _, mock_llm, mock_search = api_app

    response = client.post("/ask", json=payload)

    assert response.status_code == 422

    assert response.headers["content-type"].startswith(
        "application/json"
    )

    body = response.json()

    assert isinstance(body["detail"], list)

    assert any(
        error["loc"][-1] == invalid_field
        for error in body["detail"]
    )

    mock_llm.stream.assert_not_called()
    mock_search.assert_not_called()


def test_ask_invalid_json(client):
    response = client.post(
        "/ask",
        content='{"question":',
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)


def test_ask_missing_body(client):
    response = client.post("/ask")

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)


@pytest.mark.parametrize("method", [
    "GET",
    "PUT",
    "DELETE",
    "PATCH",
])
def test_ask_invalid_method(client, method):
    response = client.request(method, "/ask")

    assert response.status_code == 405
    assert response.json()["detail"] == "Method Not Allowed"


# Response time testing
@pytest.mark.parametrize("notes", [True, False])
def test_ask_response_time(client, notes):
    start = perf_counter()

    response = client.post("/ask", json={
        "question": "Who directed Jagten?",
        "notes": notes,
    })

    elapsed = perf_counter() - start

    assert response.status_code == 200
    assert elapsed < 2.0