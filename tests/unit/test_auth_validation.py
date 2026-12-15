import string

import pytest
from hypothesis import example, given, strategies

from app.auth import valid_password, valid_username

ALLOWED_CHARACTERS = string.ascii_letters + string.digits + "_"

allowed_character = strategies.sampled_from(ALLOWED_CHARACTERS)
any_character = strategies.characters()


def follows_username_rule(username):
    return 3 <= len(username) <= 32 and set(username) <= set(ALLOWED_CHARACTERS)


@given(strategies.text(allowed_character, min_size=3, max_size=32))
@example("danish_film_fan_7")
def test_accepts_username_of_3_to_32_letters_digits_or_underscores(username):
    assert valid_username(username)


@given(
    strategies.text(allowed_character | any_character, max_size=40).filter(
        lambda username: not follows_username_rule(username)
    )
)
@example("")
@example("a")
@example("a" * 40)
@example("film fan")
def test_rejects_any_other_username(username):
    assert not valid_username(username)


@pytest.mark.parametrize("length", [3, 32])
def test_accepts_username_at_the_length_boundaries(length):
    assert valid_username("a" * length)


@pytest.mark.parametrize("length", [2, 33])
def test_rejects_username_just_outside_the_length_boundaries(length):
    assert not valid_username("a" * length)


@given(strategies.text(min_size=15, max_size=128))
@example("a" * 71)
def test_accepts_password_of_15_to_128_characters(password):
    assert valid_password(password)


@given(strategies.text(max_size=14))
@example("")
@example("a" * 7)
def test_rejects_password_shorter_than_15_characters(password):
    assert not valid_password(password)


@given(strategies.text(min_size=129))
@example("a" * 200)
def test_rejects_password_longer_than_128_characters(password):
    assert not valid_password(password)


@pytest.mark.parametrize("length", [15, 128])
def test_accepts_password_at_the_length_boundaries(length):
    assert valid_password("a" * length)


@pytest.mark.parametrize("length", [14, 129])
def test_rejects_password_just_outside_the_length_boundaries(length):
    assert not valid_password("a" * length)
