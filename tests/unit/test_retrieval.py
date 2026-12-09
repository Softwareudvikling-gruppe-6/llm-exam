import json
from unittest.mock import Mock

import pytest

from app.store import Index


def create_index(rows):
    mock_db = Mock()

    mock_db.execute.return_value = [
        (text, json.dumps(vector))
        for text, vector in rows
    ]

    return Index(mock_db)


def test_empty_index():
    index = create_index([])

    assert index.nearest([1, 0], min_score=0.63) == []


def test_results_sorted_by_highest_similarity():
    index = create_index([
        ("Medium similarity", [1, 1]),
        ("Low similarity", [0, 1]),
        ("High similarity", [1, 0]),
    ])

    result = index.nearest([1, 0], min_score=0.0)

    assert [item["text"] for item in result] == [
        "High similarity",
        "Medium similarity",
        "Low similarity",
    ]

    assert [item["score"] for item in result] == pytest.approx([
        1.0,
        0.7071067812,
        0.0,
    ])


# Boundary Value Analysis (BVA)
@pytest.mark.parametrize("threshold, expected_count", [
    (0.599999, 1),
    (0.6, 1),
    (0.600001, 0),
])
def test_similarity_threshold(threshold, expected_count):
    index = create_index([
        ("Test chunk", [3, 4]),
    ])

    result = index.nearest(
        [1, 0],
        min_score=threshold,
    )

    assert len(result) == expected_count


# Boundary Value Analysis (BVA)
@pytest.mark.parametrize("number_of_chunks, expected_count", [
    (0, 0),
    (1, 1),
    (9, 9),
    (10, 10),
    (11, 10),
    (20, 10),
])
def test_maximum_results(number_of_chunks, expected_count):
    index = create_index([
        (f"Chunk {i}", [1, 0])
        for i in range(number_of_chunks)
    ])

    result = index.nearest([1, 0], min_score=0.63)

    assert len(result) == expected_count


# Decision Table Testing (DTT)
@pytest.mark.parametrize(
    "query, embedding, expected_score",
    [
        ([1, 0], [1, 0], 1.0),
        ([0, 0], [1, 0], 0.0),
        ([1, 0], [0, 0], 0.0),
        ([0, 0], [0, 0], 0.0),
    ],
    ids=[
        "both_non_zero",
        "zero_query",
        "zero_embedding",
        "both_zero",
    ],
)
def test_zero_vectors(query, embedding, expected_score):
    index = create_index([
        ("Test chunk", embedding),
    ])

    result = index.nearest(query, min_score=0.0)

    assert len(result) == 1
    assert result[0]["text"] == "Test chunk"
    assert result[0]["score"] == pytest.approx(expected_score)

    if expected_score == 0.0:
        assert index.nearest(query, min_score=0.63) == []


# Ranking and result limitation
def test_returns_top_ten_ranked_results():
    index = create_index([
        (f"Chunk {i}", [10, i])
        for i in reversed(range(12))
    ])

    result = index.nearest([1, 0], min_score=0.63)

    assert len(result) == 10

    assert [item["text"] for item in result] == [
        f"Chunk {i}" for i in range(10)
    ]

    scores = [item["score"] for item in result]

    assert scores == sorted(scores, reverse=True)

    assert scores[0] == pytest.approx(1.0)