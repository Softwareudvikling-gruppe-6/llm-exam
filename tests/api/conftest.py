from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def api_app(monkeypatch):
    monkeypatch.setenv(
        "LLAMA_BASE_URL", "http://localhost:8080/v1"
    )
    monkeypatch.setenv(
        "EMBED_BASE_URL", "http://localhost:8081/v1"
    )
    monkeypatch.setenv("CHUNKS_DB", ":memory:")

    from app import main

    mock_llm = Mock()
    mock_llm.stream.return_value = [
        Mock(content="Thomas Vinterberg.")
    ]

    mock_search = Mock(return_value=[])

    monkeypatch.setattr(main, "llm", mock_llm)
    monkeypatch.setattr(main, "search", mock_search)
    monkeypatch.setattr(main, "index", Mock())

    return main, mock_llm, mock_search


@pytest.fixture
def client(api_app):
    main, _, _ = api_app

    with TestClient(main.app) as test_client:
        yield test_client