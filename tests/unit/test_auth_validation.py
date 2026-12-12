import pytest

from app.auth import password_digest, session_digest, valid_password, valid_username


@pytest.mark.parametrize("length, expected", [(0, False), (2, False), (3, True), (4, True), (31, True), (32, True), (33, False)], ids=["empty", "below-min", "min", "above-min", "below-max", "max", "above-max"])
def test_username_length(length, expected):
    username = "a" * length
    assert valid_username(username) is expected  # FR-01: boundary value analysis.


@pytest.mark.parametrize("username, expected", [("filmfan", True), ("FILMFAN", True), ("123", True), ("___", True), ("Film_123", True), ("film fan", False), ("film-fan", False), ("film@fan", False), ("film\tfan", False), ("filmfan\n", False), ("filmæfan", False), (" filmfan", False), ("filmfan ", False)])
def test_username_characters(username, expected):
    assert valid_username(username) is expected  # FR-01: equivalence partitioning.


@pytest.mark.parametrize("length, expected", [(0, False), (14, False), (15, True), (16, True), (127, True), (128, True), (129, False)], ids=["empty", "below-min", "min", "above-min", "below-max", "max", "above-max"])
def test_password_length(length, expected):
    password = "a" * length
    assert valid_password(password) is expected  # FR-01: boundary value analysis.


@pytest.mark.parametrize("password", ["a" * 15, "1" * 15, "!" * 15, " " * 15, "æ" * 15])
def test_password_accepts_different_character_types(password):
    assert valid_password(password) is True  # FR-01: passwords only have length restrictions.


def test_password_digest_is_deterministic_for_same_password_and_salt():
    password = "FilmFanPassword1"
    salt = b"0123456789abcdef"
    first_digest = password_digest(password, salt)
    second_digest = password_digest(password, salt)
    assert first_digest == second_digest
    assert isinstance(first_digest, bytes)
    assert len(first_digest) == 32
    assert first_digest != password.encode("utf-8")


def test_password_digest_changes_when_password_changes():
    salt = b"0123456789abcdef"
    assert password_digest("FilmFanPassword1", salt) != password_digest("WrongPassword123", salt)


def test_password_digest_changes_when_salt_changes():
    password = "FilmFanPassword1"
    assert password_digest(password, b"0123456789abcdef") != password_digest(password, b"fedcba9876543210")


def test_session_digest_is_deterministic_and_does_not_store_raw_token():
    token = "example-session-token"
    digest = session_digest(token)
    assert digest == session_digest(token)
    assert digest != token
    assert len(digest) == 64
    assert all(character in "0123456789abcdef" for character in digest)


def test_different_session_tokens_have_different_digests():
    assert session_digest("first-session-token") != session_digest("second-session-token")
