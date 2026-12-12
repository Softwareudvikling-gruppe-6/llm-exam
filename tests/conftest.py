import os

os.environ.setdefault("LLAMA_BASE_URL", "http://test.invalid/v1")
os.environ.setdefault("EMBED_BASE_URL", "http://test.invalid/v1")

import httpx2
import pytest
from starlette.testclient import TestClient

pytest_plugins = ["tests.bdd.steps"]

# Empty OpenAI chat stream. Used when a test is not marked llm, so the suite
# talks to the LLM HTTP API and does not replace a function inside the app.
_EMPTY_CHAT = (
    b'data: {"id":"x","object":"chat.completion.chunk","choices":[{"index":0,"delta":{"content":""},"finish_reason":"stop"}]}\n\n'
    b"data: [DONE]\n\n"
)


@pytest.fixture()
def bdd_context(tmp_path):
    return {
        "llm_called": False,
        "last_status": None,
        "last_answer": "",
        "last_sources": [],
        "film_row": None,
        "chunks": [],
        "last_collected_title": None,
    }


@pytest.fixture()
def api_client(tmp_path, monkeypatch, bdd_context, request):
    monkeypatch.setenv("CHUNKS_DB", str(tmp_path / "chunks.sqlite"))
    films = tmp_path / "films.csv"
    monkeypatch.setenv("FILMS_CSV", str(films))
    from app import main

    use_llm = "llm" in request.node.keywords
    real_send = httpx2.Client.send
    llm_base = os.environ["LLAMA_BASE_URL"].rstrip("/")

    def send(self, req, *args, **kwargs):
        if req.url.path.endswith("/chat/completions") and str(req.url).startswith(llm_base):
            bdd_context["llm_called"] = True
            if not use_llm:
                return httpx2.Response(
                    200,
                    headers={"content-type": "text/event-stream"},
                    content=_EMPTY_CHAT,
                    request=req,
                )
        return real_send(self, req, *args, **kwargs)

    monkeypatch.setattr(httpx2.Client, "send", send)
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