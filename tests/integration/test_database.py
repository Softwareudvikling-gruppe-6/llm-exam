import json

import pytest

from app.store import Index, open_db, replace_all, replace_all_raw


@pytest.fixture
def db():
    database = open_db(":memory:")

    yield database

    database.close()


def test_replace_all(db):
    rows = [
        ("Festen", [1.0, 0.0]),
        ("Jagten", [0.0, 1.0]),
    ]

    replace_all(db, rows)

    stored = db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall()

    assert [
        (text, json.loads(embedding))
        for text, embedding in stored
    ] == rows


def test_replace_existing_chunks(db):
    replace_all(db, [
        ("Old chunk", [1.0, 0.0]),
    ])

    replace_all(db, [
        ("New chunk", [0.0, 1.0]),
    ])

    stored = db.execute(
        "SELECT text, embedding FROM chunks"
    ).fetchall()

    assert stored == [
        ("New chunk", json.dumps([0.0, 1.0])),
    ]


def test_replace_all_raw(db):
    replace_all(db, [
        ("Old chunk", [1.0, 0.0]),
    ])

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
    path = tmp_path / "persistent.db"

    database = open_db(str(path))

    try:
        replace_all(database, [
            ("Jagten", [1.0, 0.0]),
        ])
    finally:
        database.close()

    reopened = open_db(str(path))

    try:
        results = Index(reopened).nearest(
            [1.0, 0.0],
            min_score=0.63,
        )

        assert results == [
            {"text": "Jagten", "score": 1.0},
        ]
    finally:
        reopened.close()


def test_empty_index(db):
    index = Index(db)

    assert index.nearest(
        [1.0, 0.0],
        min_score=0.63,
    ) == []


def test_results_sorted_by_highest_similarity(db):
    replace_all(db, [
        ("Medium similarity", [1.0, 1.0]),
        ("Low similarity", [0.0, 1.0]),
        ("High similarity", [1.0, 0.0]),
    ])

    results = Index(db).nearest(
        [1.0, 0.0],
        min_score=0.0,
    )

    assert [item["text"] for item in results] == [
        "High similarity",
        "Medium similarity",
        "Low similarity",
    ]

    assert [item["score"] for item in results] == pytest.approx([
        1.0,
        0.7071067812,
        0.0,
    ])


@pytest.mark.parametrize("threshold, expected_count", [
    (0.599999, 1),
    (0.6, 1),
    (0.600001, 0),
])
def test_similarity_threshold(db, threshold, expected_count):
    replace_all(db, [
        ("Test chunk", [3.0, 4.0]),
    ])

    results = Index(db).nearest(
        [1.0, 0.0],
        min_score=threshold,
    )

    assert len(results) == expected_count


@pytest.mark.parametrize("count", [9, 10, 11, 20])
def test_returns_top_ranked_results(db, count):
    replace_all(db, [
        (f"Chunk {i}", [100.0, float(i)])
        for i in reversed(range(count))
    ])

    results = Index(db).nearest(
        [1.0, 0.0],
        min_score=0.63,
    )

    assert [item["text"] for item in results] == [
        f"Chunk {i}"
        for i in range(min(count, 10))
    ]


@pytest.mark.parametrize("query, embedding", [
    ([0.0, 0.0], [1.0, 0.0]),
    ([1.0, 0.0], [0.0, 0.0]),
    ([0.0, 0.0], [0.0, 0.0]),
])
def test_zero_vectors(db, query, embedding):
    replace_all(db, [
        ("Test chunk", embedding),
    ])

    index = Index(db)

    assert index.nearest(query, min_score=0.0) == [
        {"text": "Test chunk", "score": 0.0},
    ]

    assert index.nearest(query, min_score=0.63) == []
