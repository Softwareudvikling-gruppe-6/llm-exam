import socket
import threading
import time
from unittest.mock import Mock

import pytest
import uvicorn


@pytest.fixture
def ui_app(monkeypatch):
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
        Mock(content="Thomas "),
        Mock(content="Vinterberg."),
    ]

    mock_search = Mock(return_value=[])

    monkeypatch.setattr(main, "llm", mock_llm)
    monkeypatch.setattr(main, "search", mock_search)
    monkeypatch.setattr(main, "index", Mock())

    return main, mock_llm, mock_search


@pytest.fixture
def live_server(ui_app):
    main, _, _ = ui_app

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

        config = uvicorn.Config(
            main.app,
            host="127.0.0.1",
            port=port,
            log_level="error",
            lifespan="off",
        )

        server = uvicorn.Server(config)

        thread = threading.Thread(
            target=server.run,
            kwargs={"sockets": [sock]},
            daemon=True,
        )

        thread.start()

        try:
            deadline = time.monotonic() + 10

            while not server.started:
                if time.monotonic() >= deadline:
                    pytest.fail("FastAPI server failed to start")

                time.sleep(0.05)

            yield f"http://127.0.0.1:{port}"

        finally:
            server.should_exit = True
            thread.join(timeout=5)


@pytest.fixture
def ui_page(page, live_server):
    page.route(
        "https://cdn.tailwindcss.com/**",
        lambda route: route.abort(),
    )

    page.goto(live_server)

    return page