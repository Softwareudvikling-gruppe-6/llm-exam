
import csv
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest


ROOT = Path(__file__).resolve().parents[2]

FILMS_CSV = (
    ROOT / "tests" / "fixtures" / "ten_films.csv"
)


@contextmanager
def run_api(films_csv, directory):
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
    env["CHUNKS_DB"] = str(directory / "chunks.db")

    base_url = f"http://127.0.0.1:{port}"
    log_path = directory / "server.log"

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
            with httpx.Client(
                base_url=base_url,
                timeout=300,
            ) as client:

                deadline = time.monotonic() + 60

                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        pytest.fail(
                            f"Server stopped. See {log_path}"
                        )

                    try:
                        response = client.get(
                            "/",
                            timeout=1,
                        )

                        if response.status_code == 200:
                            break

                    except httpx.RequestError:
                        pass

                    time.sleep(0.2)

                else:
                    pytest.fail(
                        f"Server failed to start. See {log_path}"
                    )

                yield client

        finally:
            process.terminate()

            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    directory = tmp_path_factory.mktemp("api")

    with run_api(FILMS_CSV, directory) as api_client:
        yield api_client


@pytest.fixture
def fresh_client(tmp_path):
    with run_api(FILMS_CSV, tmp_path) as api_client:
        yield api_client


@pytest.fixture(scope="session")
def empty_client(tmp_path_factory):
    directory = tmp_path_factory.mktemp("api_empty")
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

    with run_api(empty_csv, directory) as api_client:
        yield api_client
