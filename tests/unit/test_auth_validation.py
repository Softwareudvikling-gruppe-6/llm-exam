import string

import pytest
from hypothesis import example, given, strategies as st

from app.auth import valid_password, valid_username

USERNAME_CHARACTERS = string.ascii_letters + string.digits + "_"


def has_other_characters(username):
    return not set(username) <= set(USERNAME_CHARACTERS)


@given(st.text(USERNAME_CHARACTERS, min_size=3, max_size=32))
@example("danish_film_fan_7")
def test_accepts_username_of_3_to_32_allowed_characters(username):
    assert valid_username(username)


@given(st.text(USERNAME_CHARACTERS, max_size=2))
@example("")
@example("a")
def test_rejects_username_shorter_than_3_characters(username):
    assert not valid_username(username)


@given(st.text(USERNAME_CHARACTERS, min_size=33))
@example("a" * 40)
def test_rejects_username_longer_than_32_characters(username):
    assert not valid_username(username)


@given(st.text(min_size=3, max_size=32).filter(has_other_characters))
@example("film fan")
def test_rejects_username_with_other_characters(username):
    assert not valid_username(username)


@pytest.mark.parametrize("length", [3, 32])
def test_accepts_username_at_the_length_boundaries(length):
    assert valid_username("a" * length)


@pytest.mark.parametrize("length", [2, 33])
def test_rejects_username_just_outside_the_length_boundaries(length):
    assert not valid_username("a" * length)


@given(st.text(min_size=15, max_size=128))
@example("a" * 71)
def test_accepts_password_of_15_to_128_characters(password):
    assert valid_password(password)


@given(st.text(max_size=14))
@example("")
@example("a" * 7)
def test_rejects_password_shorter_than_15_characters(password):
    assert not valid_password(password)


@given(st.text(min_size=129))
@example("a" * 200)
def test_rejects_password_longer_than_128_characters(password):
    assert not valid_password(password)


@pytest.mark.parametrize("length", [15, 128])
def test_accepts_password_at_the_length_boundaries(length):
    assert valid_password("a" * length)


@pytest.mark.parametrize("length", [14, 129])
def test_rejects_password_just_outside_the_length_boundaries(length):
    assert not valid_password("a" * length)
