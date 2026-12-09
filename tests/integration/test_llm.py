import json

import pytest
from fastapi.testclient import TestClient
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.store import Index, open_db, replace_all


@pytest.fixture
def llm_app(monkeypatch, tmp_path):
    monkeypatch.setenv(
        "LLAMA_BASE_URL", "http://localhost:8080/v1"
    )
    monkeypatch.setenv(
        "EMBED_BASE_URL", "http://localhost:8081/v1"
    )
    monkeypatch.setenv("CHUNKS_DB", ":memory:")

    from app import main

    database = open_db(str(tmp_path / "llm_test.db"))

    test_llm = ChatOpenAI(
        model="local",
        api_key="local",
        base_url="http://localhost:8080/v1",
        max_tokens=64,
        temperature=0,
        timeout=120,
        max_retries=0,
    )

    test_embeddings = OpenAIEmbeddings(
        model="local",
        api_key="local",
        base_url="http://localhost:8081/v1",
        check_embedding_ctx_length=False,
        request_timeout=30,
        max_retries=0,
    )

    monkeypatch.setattr(main, "llm", test_llm)
    monkeypatch.setattr(main, "embeddings", test_embeddings)
    monkeypatch.setattr(main, "db", database)
    monkeypatch.setattr(main, "index", None)

    yield main

    database.close()


@pytest.fixture
def client(llm_app):
    with TestClient(llm_app.app) as test_client:
        yield test_client


def parse_events(response):
    assert response.status_code == 200

    assert response.headers["content-type"].startswith(
        "application/x-ndjson"
    )

    return [
        json.loads(line)
        for line in response.text.splitlines()
        if line.strip()
    ]


def assert_generated_answer(events):
    deltas = [
        event["delta"]
        for event in events
        if "delta" in event
    ]

    assert len(deltas) > 0
    assert all(isinstance(delta, str) for delta in deltas)

    answer = "".join(deltas).strip()

    assert answer

    return answer


# Application -> LLM API -> Streaming response
def test_ask_without_rag(client):
    response = client.post("/ask", json={
        "question": "Reply with only the word OK.",
        "notes": False,
    })

    events = parse_events(response)

    assert {"sources": []} in events

    answer = assert_generated_answer(events)

    assert answer.rstrip(".").casefold() == "ok", (
        f"Expected OK, but received: {answer!r}"
    )


# Application -> Embedding API -> SQLite -> LLM API
def test_ask_with_rag(client, llm_app):
    chunk = "Jagten (2012). directed by Thomas Vinterberg."

    vector = llm_app.embeddings.embed_query(
        "search_document: " + chunk
    )

    replace_all(llm_app.db, [(chunk, vector)])

    llm_app.index = Index(llm_app.db)

    response = client.post("/ask", json={
        "question": "Who directed Jagten (2012)?",
        "notes": True,
    })

    events = parse_events(response)

    sources = [
        source
        for event in events
        for source in event.get("sources", [])
    ]

    assert len(sources) == 1
    assert sources[0]["text"] == chunk
    assert sources[0]["score"] >= 0.63

    answer = assert_generated_answer(events)

    assert "thomas vinterberg" in answer.casefold(), (
        f"Expected Thomas Vinterberg, but received: {answer!r}"
    )