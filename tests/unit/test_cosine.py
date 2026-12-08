import pytest

from app.store import cosine


# Equivalence Partitioning (EP)
@pytest.mark.parametrize("left, right, expected", [
    ([1, 0], [1, 0], 1.0),
    ([1, 0], [0, 1], 0.0),
    ([1, 0], [-1, 0], -1.0),
    ([1, 0], [5, 0], 1.0),
    ([1, 0], [1, 1], 0.7071067812),
    ([1, 0], [-1, 1], -0.7071067812),
])
def test_cosine_equivalence_partitioning(left, right, expected):
    assert cosine(left, right) == pytest.approx(expected)


# Boundary Value Analysis (BVA)
@pytest.mark.parametrize("left, right, expected", [
    ([0, 0], [1, 0], 0.0),
    ([0.000001, 0], [1, 0], 1.0),
    ([-0.000001, 0], [1, 0], -1.0),
])
def test_cosine_boundary_values(left, right, expected):
    assert cosine(left, right) == pytest.approx(expected)


# Decision Table Testing (DTT)
@pytest.mark.parametrize("left, right, expected", [
    ([1, 0], [1, 0], 1.0),
    ([0, 0], [1, 0], 0.0),
    ([1, 0], [0, 0], 0.0),
    ([0, 0], [0, 0], 0.0),
])
def test_cosine_decision_table(left, right, expected):
    assert cosine(left, right) == pytest.approx(expected)