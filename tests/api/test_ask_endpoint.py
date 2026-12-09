
import json
import math

import pytest


def ask(client, payload):
    with client.stream(
        "POST",
        "/ask",
        json=payload,
    ) as response:
        assert response.status_code == 200

        assert response.headers["content-type"].startswith(
            "application/x-ndjson"
        )

        events = [
            json.loads(line)
            for line in response.iter_lines()
            if line.strip()
        ]

    assert events

    assert all(
        isinstance(event, dict)
        for event in events
    )

    return events


def collect_answer(events):
    deltas = [
        event["delta"]
        for event in events
        if "delta" in event
    ]

    assert deltas

    assert all(
        isinstance(delta, str) and delta
        for delta in deltas
    )

    answer = "".join(deltas)

    assert answer.strip()

    return answer


def collect_statuses(events):
    return [
        event["status"]
        for event in events
        if "status" in event
    ]


def collect_sources(events):
    source_events = [
        event["sources"]
        for event in events
        if "sources" in event
    ]

    assert len(source_events) == 1

    sources = source_events[0]

    assert isinstance(sources, list)

    return sources


def assert_valid_sources(sources):
    assert 1 <= len(sources) <= 10

    for source in sources:
        assert isinstance(source, dict)

        assert isinstance(source["text"], str)
        assert source["text"].strip()

        score = source["score"]

        assert isinstance(score, (int, float))
        assert not isinstance(score, bool)
        assert math.isfinite(score)
        assert 0.63 <= score <= 1.0 + 1e-12

    scores = [
        source["score"]
        for source in sources
    ]

    assert scores == sorted(
        scores,
        reverse=True,
    )


def test_ask_without_rag(client):
    events = ask(client, {
        "question": "Reply with a short greeting.",
        "notes": False,
    })

    assert collect_statuses(events) == [
        "Generating the answer.",
    ]

    assert collect_sources(events) == []

    collect_answer(events)


def test_ask_with_rag(client):
    events = ask(client, {
        "question": "Who directed Jagten (2012)?",
        "notes": True,
    })

    statuses = collect_statuses(events)

    assert statuses[-2:] == [
        "Searching the notes.",
        "Generating the answer.",
    ]

    sources = collect_sources(events)

    assert_valid_sources(sources)

    assert any(
        "Jagten (2012)." in source["text"]
        and "Thomas Vinterberg" in source["text"]
        for source in sources
    )

    collect_answer(events)


def test_ask_without_relevant_sources(empty_client):
    events = ask(empty_client, {
        "question": "Who directed Jagten?",
        "notes": True,
    })

    assert events[-1] == {
        "answer": "The notes do not cover it.",
        "sources": [],
    }

    assert collect_sources(events) == []

    assert "Searching the notes." in collect_statuses(
        events
    )

    assert "Generating the answer." not in collect_statuses(
        events
    )

    assert not any(
        "delta" in event
        for event in events
    )


def test_default_rag_and_index_lifecycle(fresh_client):
    # Omitting notes must enable RAG by default.
    first_events = ask(fresh_client, {
        "question": "Who directed Jagten (2012)?",
    })

    assert collect_statuses(first_events) == [
        "Loading the notes.",
        "Searching the notes.",
        "Generating the answer.",
    ]

    first_sources = collect_sources(first_events)

    assert_valid_sources(first_sources)

    collect_answer(first_events)

    # A subsequent request should not report
    # another initialization of the notes.
    second_events = ask(fresh_client, {
        "question": "Who directed Jagten (2012)?",
        "notes": True,
    })

    assert collect_statuses(second_events) == [
        "Searching the notes.",
        "Generating the answer.",
    ]

    second_sources = collect_sources(second_events)

    assert_valid_sources(second_sources)

    collect_answer(second_events)


@pytest.mark.parametrize(
    "payload, invalid_field",
    [
        ({}, "question"),
        ({"question": None}, "question"),
        ({"question": 123}, "question"),
        (
            {
                "question": "Hello",
                "notes": "invalid",
            },
            "notes",
        ),
        (
            {
                "question": "Hello",
                "notes": None,
            },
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
    response = client.post(
        "/ask",
        json=payload,
    )

    assert response.status_code == 422

    assert response.headers["content-type"].startswith(
        "application/json"
    )

    errors = response.json()["detail"]

    assert isinstance(errors, list)

    assert any(
        error["loc"][-1] == invalid_field
        for error in errors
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
