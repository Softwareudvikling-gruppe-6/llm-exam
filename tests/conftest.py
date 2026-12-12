import os

os.environ.setdefault("LLAMA_BASE_URL", "http://test.invalid/v1")
os.environ.setdefault("EMBED_BASE_URL", "http://test.invalid/v1")

import pytest
from starlette.testclient import TestClient

pytest_plugins = ["tests.bdd.steps"]


@pytest.fixture()
def bdd_context(tmp_path):
    return {
        "llm_called": False,
        "last_status": None,
        "last_answer": "",
        "last_sources": [],
        "film_row": None,
        "chunks": [],
        "collect_raw": tmp_path / "collect_raw",
        "last_collected_title": None,
    }


@pytest.fixture()
def api_client(tmp_path, monkeypatch, bdd_context, request):
    monkeypatch.setenv("CHUNKS_DB", str(tmp_path / "chunks.sqlite"))
    films = tmp_path / "films.csv"
    monkeypatch.setenv("FILMS_CSV", str(films))
    import app.main as main

    use_llm = "llm" in request.node.keywords

    def empty_stream(_prompt):
        bdd_context["llm_called"] = True
        return
        yield  # pragma: no cover

    if use_llm:
        def tracked_stream(prompt: str):
            bdd_context["llm_called"] = True
            yield from main._base_llm_stream(prompt)

        monkeypatch.setattr(main, "_llm_stream", tracked_stream)
    else:
        monkeypatch.setattr(main, "_llm_stream", empty_stream)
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