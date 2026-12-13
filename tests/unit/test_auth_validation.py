import pytest

from app.auth import valid_password, valid_username


@pytest.mark.parametrize("username, expected", [("danish_film_fan_7", True), ("", False), ("a", False), ("a" * 40, False), ("film fan", False)],
                         ids=["3 to 32 letters, digits or underscores", "empty", "1 to 2 characters", "33 or more characters", "contains a space"])
def test_username_partitions(username, expected):
    assert valid_username(username) is expected


@pytest.mark.parametrize("length, expected", [(2, False), (3, True), (32, True), (33, False)],
                         ids=["just below the minimum", "the minimum", "the maximum", "just above the maximum"])
def test_username_length_boundaries(length, expected):
    assert valid_username("a" * length) is expected


@pytest.mark.parametrize("length, expected", [(71, True), (0, False), (7, False), (200, False)],
                         ids=["15 to 128 characters", "empty", "1 to 14 characters", "129 or more characters"])
def test_password_partitions(length, expected):
    assert valid_password("a" * length) is expected


@pytest.mark.parametrize("length, expected", [(14, False), (15, True), (128, True), (129, False)],
                         ids=["just below the minimum", "the minimum", "the maximum", "just above the maximum"])
def test_password_length_boundaries(length, expected):
    assert valid_password("a" * length) is expected
