import csv
import json
import math
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.store import Index, open_db


FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "ten_films.csv"


@pytest.fixture
def embedding_app(monkeypatch):
    monkeypatch.setenv(
        "LLAMA_BASE_URL", "http://localhost:8080/v1"
    )
    monkeypatch.setenv(
        "EMBED_BASE_URL", "http://localhost:8081/v1"
    )
    monkeypatch.setenv("CHUNKS_DB", ":memory:")

    from app import main

    return main


@pytest.fixture
def db(tmp_path):
    database = open_db(str(tmp_path / "embeddings.db"))

    yield database

    database.close()


# Equivalence Partitioning (EP)
@pytest.mark.parametrize("text", [
    "search_query: Jagten",
    "search_query: Thomas Vinterberg",
    "search_document: Jagten is a Danish movie.",
])
def test_embedding_api_returns_vector(embedding_app, text):
    vector = embedding_app.embeddings.embed_query(text)

    assert isinstance(vector, list)
    assert len(vector) > 0
    assert all(math.isfinite(value) for value in vector)
    assert any(value != 0 for value in vector)


def test_embedding_dimensions(embedding_app):
    first = embedding_app.embeddings.embed_query(
        "search_query: Jagten"
    )

    second = embedding_app.embeddings.embed_query(
        "search_document: Danish movies"
    )

    assert len(first) == len(second)
    assert len(first) > 0


def test_load_chunks(embedding_app, db):
    embedding_app.load_chunks(db, FIXTURE)

    stored = db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall()

    with FIXTURE.open(encoding="utf-8", newline="") as handle:
        expected_chunks = [
            chunk
            for row in csv.DictReader(handle)
            for chunk in embedding_app.film_chunks(row)
        ]

    assert len(stored) == len(expected_chunks)
    assert len(stored) > 0

    assert [text for text, _ in stored] == expected_chunks

    dimensions = set()

    for text, raw_embedding in stored:
        vector = json.loads(raw_embedding)

        assert text
        assert isinstance(vector, list)
        assert len(vector) > 0
        assert all(math.isfinite(value) for value in vector)

        dimensions.add(len(vector))

    assert len(dimensions) == 1


@pytest.mark.parametrize("question, expected_title", [
    ("Jagten", "Jagten"),
    ("Thomas Vinterberg", "Jagten"),
])
def test_search_returns_relevant_chunks(
    embedding_app, db, monkeypatch, question, expected_title
):
    embedding_app.load_chunks(db, FIXTURE)

    monkeypatch.setattr(embedding_app, "index", Index(db))

    results = embedding_app.search(question, db)

    assert len(results) > 0
    assert len(results) <= 10

    assert all(result["score"] >= 0.63 for result in results)

    assert any(
        result["text"].startswith(expected_title + " (")
        for result in results
    )


def test_embedding_cache(embedding_app, db, monkeypatch):
    embedding_app.load_chunks(db, FIXTURE)

    original = db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall()

    def unexpected_api_call(*args, **kwargs):
        pytest.fail("Cached chunks should not be embedded again")

    monkeypatch.setattr(
        embedding_app.embeddings.__class__,
        "embed_query",
        unexpected_api_call,
    )

    embedding_app.load_chunks(db, FIXTURE)

    cached = db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall()

    assert len(original) > 0
    assert cached == original


# Cache invalidation and partial update testing
def test_partial_embedding_cache_update(
    embedding_app, db, monkeypatch, tmp_path
):
    embedding_app.load_chunks(db, FIXTURE)

    original = dict(db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall())

    assert len(original) > 0

    # Read the original CSV fixture
    with FIXTURE.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames
        rows = list(reader)

    # Change one film's runtime
    film = rows[0]

    title = film["title"]
    year = film["year"]
    old_runtime = film["runtime"]

    assert old_runtime

    new_runtime = str(int(old_runtime) + 1)

    old_chunk = f"{title} ({year}). {old_runtime} min."
    new_chunk = f"{title} ({year}). {new_runtime} min."

    assert old_chunk in original
    assert new_chunk not in original

    film["runtime"] = new_runtime

    # Write the modified dataset to a temporary CSV
    modified_csv = tmp_path / "modified_films.csv"

    with modified_csv.open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(
            handle, fieldnames=fieldnames
        )
        writer.writeheader()
        writer.writerows(rows)

    # Monitor calls while still using the real embedding server
    original_embed_query = embedding_app.embeddings.embed_query

    mock_embed_query = Mock(wraps=original_embed_query)

    monkeypatch.setattr(
        embedding_app.embeddings.__class__,
        "embed_query",
        mock_embed_query,
    )

    # Reload the modified dataset
    embedding_app.load_chunks(db, modified_csv)

    updated = dict(db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall())

    # Only the modified chunk should be embedded again
    mock_embed_query.assert_called_once_with(
        "search_document: " + new_chunk
    )

    # The obsolete chunk should be removed
    assert old_chunk not in updated

    # The new chunk should be stored
    assert new_chunk in updated

    # All other chunks should remain unchanged
    assert set(updated) == (
        set(original) - {old_chunk}
    ) | {new_chunk}

    for text, embedding in original.items():
        if text != old_chunk:
            assert updated[text] == embedding

    # Validate the newly generated embedding
    new_vector = json.loads(updated[new_chunk])
    old_vector = json.loads(original[old_chunk])

    assert isinstance(new_vector, list)
    assert len(new_vector) > 0
    assert len(new_vector) == len(old_vector)
    assert all(math.isfinite(value) for value in new_vector)
    assert any(value != 0 for value in new_vector)

    assert len(updated) == len(original)