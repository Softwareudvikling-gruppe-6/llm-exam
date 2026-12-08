import json

import pytest

from app.store import Index, open_db, replace_all, replace_all_raw


@pytest.fixture
def db(tmp_path):
    database = open_db(str(tmp_path / "test.db"))

    yield database

    database.close()


def test_open_db(db):
    columns = db.execute(
        "PRAGMA table_info(chunks)"
    ).fetchall()

    assert [column[1] for column in columns] == [
        "text", "embedding"
    ]


def test_replace_all(db):
    rows = [
        ("Festen", [1.0, 0.0]),
        ("Jagten", [0.0, 1.0]),
    ]

    replace_all(db, rows)

    stored = db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall()

    result = [
        (text, json.loads(embedding))
        for text, embedding in stored
    ]

    assert result == rows


def test_replace_existing_chunks(db):
    replace_all(db, [
        ("Old chunk", [1.0, 0.0])
    ])

    replace_all(db, [
        ("New chunk", [0.0, 1.0])
    ])

    stored = db.execute(
        "SELECT text FROM chunks"
    ).fetchall()

    assert stored == [("New chunk",)]


def test_replace_all_raw(db):
    rows = [
        ("Festen", json.dumps([1.0, 0.0])),
        ("Jagten", json.dumps([0.0, 1.0])),
    ]

    replace_all_raw(db, rows)

    stored = db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall()

    assert stored == rows


def test_database_persistence(tmp_path):
    path = str(tmp_path / "persistent.db")

    database = open_db(path)

    try:
        replace_all(database, [
            ("Jagten", [1.0, 0.0])
        ])
    finally:
        database.close()

    reopened = open_db(path)

    try:
        stored = reopened.execute(
            "SELECT text, embedding FROM chunks"
        ).fetchall()

        assert stored == [
            ("Jagten", json.dumps([1.0, 0.0]))
        ]
    finally:
        reopened.close()


@pytest.mark.parametrize("threshold, expected", [
    (0.0, ["Festen", "Jagten", "Pelle"]),
    (0.7, ["Festen", "Jagten"]),
    (0.9, ["Festen"]),
    (1.0, ["Festen"]),
])
def test_index_retrieves_stored_chunks(
    db, threshold, expected
):
    replace_all(db, [
        ("Festen", [1.0, 0.0]),
        ("Jagten", [1.0, 1.0]),
        ("Pelle", [0.0, 1.0]),
    ])

    index = Index(db)

    results = index.nearest(
        [1.0, 0.0],
        min_score=threshold,
    )

    assert [item["text"] for item in results] == expected


# Boundary Value Analysis (BVA)
@pytest.mark.parametrize("count, expected", [
    (0, 0),
    (9, 9),
    (10, 10),
    (11, 10),
])
def test_retrieval_result_limit(db, count, expected):
    replace_all(db, [
        (f"Chunk {i}", [1.0, 0.0])
        for i in range(count)
    ])

    index = Index(db)

    results = index.nearest(
        [1.0, 0.0],
        min_score=0.63,
    )

    assert len(results) == expected