
import csv
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import pytest


ROOT = Path(__file__).resolve().parents[2]
FILMS_CSV = ROOT / "tests" / "fixtures" / "ten_films.csv"


@contextmanager
def run_server(films_csv, database, log_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    env = os.environ.copy()

    env.setdefault(
        "LLAMA_BASE_URL",
        "http://localhost:8080/v1",
    )

    env.setdefault(
        "EMBED_BASE_URL",
        "http://localhost:8081/v1",
    )

    env["FILMS_CSV"] = str(films_csv)
    env["CHUNKS_DB"] = str(database)

    base_url = f"http://127.0.0.1:{port}"

    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )

        try:
            deadline = time.monotonic() + 60

            while time.monotonic() < deadline:
                if process.poll() is not None:
                    pytest.fail(
                        f"Server stopped. See {log_path}"
                    )

                try:
                    with urlopen(
                        base_url,
                        timeout=1,
                    ) as response:
                        if response.status == 200:
                            break

                except (URLError, TimeoutError):
                    time.sleep(0.2)

            else:
                pytest.fail(
                    f"Server failed to start. See {log_path}"
                )

            yield base_url

        finally:
            process.terminate()

            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


@pytest.fixture(scope="session")
def live_server(tmp_path_factory):
    directory = tmp_path_factory.mktemp("e2e")

    with run_server(
        FILMS_CSV,
        directory / "chunks.db",
        directory / "server.log",
    ) as base_url:
        yield base_url


@pytest.fixture(scope="session")
def empty_server(tmp_path_factory):
    directory = tmp_path_factory.mktemp("e2e_empty")
    empty_csv = directory / "empty_films.csv"

    with FILMS_CSV.open(
        encoding="utf-8",
        newline="",
    ) as handle:
        fieldnames = csv.DictReader(handle).fieldnames

    with empty_csv.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=fieldnames,
        )
        writer.writeheader()

    with run_server(
        empty_csv,
        directory / "chunks.db",
        directory / "server.log",
    ) as base_url:
        yield base_url


@pytest.fixture
def ui_page(page, live_server):
    page.goto(
        live_server,
        wait_until="domcontentloaded",
    )

    return page


@pytest.fixture
def empty_ui_page(page, empty_server):
    page.goto(
        empty_server,
        wait_until="domcontentloaded",
    )

    return page
