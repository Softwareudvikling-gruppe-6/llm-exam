
import csv
import json
import math
from pathlib import Path

import pytest

from app.store import Index, open_db


FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "ten_films.csv"
)


@pytest.fixture
def embedding_app():
    from app import main

    return main


@pytest.fixture
def db(tmp_path):
    database = open_db(str(tmp_path / "embeddings.db"))

    yield database

    database.close()


@pytest.fixture
def film_csv(tmp_path):
    with FIXTURE.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames
        film = next(reader)

    path = tmp_path / "film.csv"

    with path.open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(
            handle, fieldnames=fieldnames
        )
        writer.writeheader()
        writer.writerow(film)

    return path


def test_load_chunks_and_search(embedding_app, db, film_csv):
    embedding_app.load_chunks(db, film_csv)

    stored = db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall()

    stored_chunks = dict(stored)

    assert "Jagten (2012)." in stored_chunks

    assert (
        "Jagten (2012). directed by Thomas Vinterberg."
        in stored_chunks
    )

    dimensions = set()

    for text, raw_embedding in stored:
        vector = json.loads(raw_embedding)

        assert text
        assert vector
        assert all(math.isfinite(value) for value in vector)
        assert any(value != 0 for value in vector)

        dimensions.add(len(vector))

    query = embedding_app.embeddings.embed_query(
        "search_query: Who directed Jagten (2012)?"
    )

    assert dimensions == {len(query)}

    index = Index(db)

    results = index.nearest(
        query,
        min_score=0.63,
    )

    assert results

    assert all(
        result["text"] in stored_chunks
        for result in results
    )

    assert any(
        result["text"].startswith("Jagten (2012).")
        for result in results
    )


def test_reloading_unchanged_dataset(
    embedding_app, db, film_csv
):
    embedding_app.load_chunks(db, film_csv)

    original = db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall()

    assert original

    embedding_app.load_chunks(db, film_csv)

    reloaded = db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall()

    assert reloaded == original


def test_updating_dataset(
    embedding_app, db, film_csv
):
    embedding_app.load_chunks(db, film_csv)

    original = dict(db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall())

    with film_csv.open(
        encoding="utf-8", newline=""
    ) as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames
        film = next(reader)

    title = film["title"]
    year = film["year"]
    old_runtime = film["runtime"]
    new_runtime = str(int(old_runtime) + 1)

    old_chunk = f"{title} ({year}). {old_runtime} min."
    new_chunk = f"{title} ({year}). {new_runtime} min."

    assert old_chunk in original
    assert new_chunk not in original

    film["runtime"] = new_runtime

    with film_csv.open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(
            handle, fieldnames=fieldnames
        )
        writer.writeheader()
        writer.writerow(film)

    embedding_app.load_chunks(db, film_csv)

    updated = dict(db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall())

    assert set(updated) == (
        set(original) - {old_chunk}
    ) | {new_chunk}

    for text, embedding in original.items():
        if text != old_chunk:
            assert updated[text] == embedding

    new_vector = json.loads(updated[new_chunk])
    old_vector = json.loads(original[old_chunk])

    assert len(new_vector) == len(old_vector)
    assert all(math.isfinite(value) for value in new_vector)
    assert any(value != 0 for value in new_vector)
