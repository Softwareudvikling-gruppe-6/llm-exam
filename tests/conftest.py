import os

os.environ.setdefault("LLAMA_BASE_URL", "http://test.invalid/v1")
os.environ.setdefault("EMBED_BASE_URL", "http://test.invalid/v1")

import pytest
from starlette.testclient import TestClient

pytest_plugins = ["tests.bdd.steps"]


@pytest.fixture()
def bdd_context():
    return {
        "question": "Who directed Festen?",
        "llm_called": False,
        "last_status": None,
        "last_answer": "",
        "last_sources": [],
        "collected_row": None,
        "chunks": [],
    }


@pytest.fixture()
def api_client(tmp_path, monkeypatch, bdd_context, request):
    monkeypatch.setenv("CHUNKS_DB", str(tmp_path / "chunks.sqlite"))
    films = tmp_path / "films.csv"
    monkeypatch.setenv("FILMS_CSV", str(films))
    import app.main as main

    use_llm = "llm" in request.node.keywords
    if use_llm:
        from tests.bdd.helpers import row_from_captures
        from tests.bdd.steps import write_csv

        write_csv(films, [row_from_captures(title) for title in ("Festen", "Idioterne", "Olsen-banden")])
        real = main.llm

        class TrackedLLM:
            def stream(self, prompt: str):
                bdd_context["llm_called"] = True
                yield from main._llm_stream(prompt)

        monkeypatch.setattr(main, "llm", TrackedLLM())
    else:
        class FakeEmb:
            def embed_query(self, text: str):
                from tests.bdd.helpers import fake_embedding

                return fake_embedding(text if text.startswith("search_") else f"search_document: {text}")

        class FakeLLM:
            def stream(self, prompt: str):
                bdd_context["llm_called"] = True
                yield type("Chunk", (), {"content": "Thomas Vinterberg directed the film."})()

        monkeypatch.setattr(main, "embeddings", FakeEmb())
        monkeypatch.setattr(main, "llm", FakeLLM())
    monkeypatch.setattr(main, "films_csv", films)
    main.db = main.open_db(os.environ["CHUNKS_DB"])
    main.index = None
    with TestClient(main.app) as client:
        yield client, main, films


def pytest_collection_modifyitems(items):
    skip = pytest.mark.skip(reason="Not implemented in the app yet")
    for item in items:
        if "todo" in item.keywords:
            item.add_marker(skip)