import sqlite3
import time

import pytest

from app.auth import AuthStore, SESSION_SECONDS, password_digest, session_digest
from app.store import Index, open_db, replace_all

USERNAME = "filmfan"
PASSWORD = "FilmFanPassword1"


@pytest.fixture
def auth_store(tmp_path):
    store = AuthStore(tmp_path / "auth.sqlite")
    try:
        yield store
    finally:
        store.close()


def test_create_user_stores_salted_password_hash(auth_store):
    assert auth_store.create_user(USERNAME, PASSWORD) is True
    username, salt, digest = auth_store.database.execute("SELECT username, salt, password_hash FROM users").fetchone()
    assert username == USERNAME
    assert len(salt) == 16
    assert len(digest) == 32
    assert digest != PASSWORD.encode("utf-8")
    assert digest == password_digest(PASSWORD, salt)


@pytest.mark.parametrize("duplicate_username", ["filmfan", "FILMFAN", "FilmFan"])
def test_duplicate_username_does_not_replace_account(auth_store, duplicate_username):
    assert auth_store.create_user(USERNAME, PASSWORD) is True
    assert auth_store.create_user(duplicate_username, "DifferentPassword123") is False
    assert auth_store.database.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    assert auth_store.authenticate(USERNAME, PASSWORD) is not None
    assert auth_store.authenticate(USERNAME, "DifferentPassword123") is None


def test_same_password_has_different_salts_and_hashes(auth_store):
    auth_store.create_user(USERNAME, PASSWORD)
    auth_store.create_user("anotheruser", PASSWORD)
    first, second = auth_store.database.execute("SELECT salt, password_hash FROM users ORDER BY id").fetchall()
    assert first[0] != second[0]
    assert first[1] != second[1]


@pytest.mark.parametrize("username, password, expected_success", [("filmfan", PASSWORD, True), ("FILMFAN", PASSWORD, True), ("filmfan", "WrongPassword123", False), ("unknownuser", PASSWORD, False), ("filmfan", PASSWORD.lower(), False)])
def test_authenticate_credentials(auth_store, username, password, expected_success):
    auth_store.create_user(USERNAME, PASSWORD)
    user_id = auth_store.database.execute("SELECT id FROM users WHERE username = ?", (USERNAME,)).fetchone()[0]
    result = auth_store.authenticate(username, password)
    assert result == ((user_id, USERNAME) if expected_success else None)
    assert auth_store.database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


@pytest.fixture
def registered_user_id(auth_store):
    auth_store.create_user(USERNAME, PASSWORD)
    return auth_store.authenticate(USERNAME, PASSWORD)[0]


def test_create_session_stores_hash_and_expiry(auth_store, registered_user_id):
    before = int(time.time())
    token = auth_store.create_session(registered_user_id)
    after = int(time.time())
    token_hash, user_id, expires_at = auth_store.database.execute("SELECT token_hash, user_id, expires_at FROM sessions").fetchone()
    assert token_hash == session_digest(token)
    assert token_hash != token
    assert user_id == registered_user_id
    assert before + SESSION_SECONDS <= expires_at <= after + SESSION_SECONDS
    assert auth_store.get_username(token) == USERNAME


@pytest.mark.parametrize("token", [None, "", "invalid-token"])
def test_unknown_session_is_rejected(auth_store, token):
    assert auth_store.get_username(token) is None


def test_expired_session_is_rejected_and_removed_on_next_login(auth_store, registered_user_id):
    token = auth_store.create_session(registered_user_id)
    with auth_store.database:
        auth_store.database.execute("UPDATE sessions SET expires_at = ? WHERE token_hash = ?", (int(time.time()), session_digest(token)))
    assert auth_store.get_username(token) is None
    new_token = auth_store.create_session(registered_user_id)
    assert auth_store.get_username(new_token) == USERNAME
    assert auth_store.database.execute("SELECT token_hash FROM sessions").fetchall() == [(session_digest(new_token),)]


def test_logout_invalidates_only_the_target_session(auth_store, registered_user_id):
    token = auth_store.create_session(registered_user_id)
    other_token = auth_store.create_session(registered_user_id)
    assert token != other_token
    auth_store.delete_session(token)
    assert auth_store.get_username(token) is None
    assert auth_store.get_username(other_token) == USERNAME
    assert auth_store.database.execute("SELECT token_hash FROM sessions").fetchall() == [(session_digest(other_token),)]
    auth_store.delete_session(token)
    assert auth_store.get_username(other_token) == USERNAME


def test_login_replaces_previous_session(auth_store, registered_user_id):
    old_token = auth_store.create_session(registered_user_id)
    new_token = auth_store.create_session(registered_user_id, previous_token=old_token)
    assert new_token != old_token
    assert auth_store.get_username(old_token) is None
    assert auth_store.get_username(new_token) == USERNAME
    assert auth_store.database.execute("SELECT token_hash FROM sessions").fetchall() == [(session_digest(new_token),)]


def test_session_cannot_reference_nonexistent_user(auth_store):
    with pytest.raises(sqlite3.IntegrityError):
        auth_store.create_session(999)
    assert auth_store.database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_accounts_and_sessions_persist_after_reopening_database(tmp_path):
    path = tmp_path / "persistent.sqlite"
    store = AuthStore(path)
    try:
        store.create_user(USERNAME, PASSWORD)
        user = store.authenticate(USERNAME, PASSWORD)
        token = store.create_session(user[0])
    finally:
        store.close()
    reopened = AuthStore(path)
    try:
        assert reopened.authenticate(USERNAME, PASSWORD) == user
        assert reopened.get_username(token) == USERNAME
        reopened.delete_session(token)
    finally:
        reopened.close()
    reopened = AuthStore(path)
    try:
        assert reopened.get_username(token) is None
        assert reopened.authenticate(USERNAME, PASSWORD) == user
    finally:
        reopened.close()


def test_authentication_and_film_chunks_share_database_without_data_loss(tmp_path):
    path = tmp_path / "shared.sqlite"
    database = open_db(path)
    store = AuthStore(path)
    try:
        replace_all(database, [("Festen", [1.0, 0.0])])
        store.create_user(USERNAME, PASSWORD)
        user = store.authenticate(USERNAME, PASSWORD)
        token = store.create_session(user[0])
        assert Index(database).nearest([1.0, 0.0], min_score=0.63) == [{"text": "Festen", "score": 1.0}]
        replace_all(database, [("Jagten", [0.0, 1.0])])
        assert store.authenticate(USERNAME, PASSWORD) == user
        assert store.get_username(token) == USERNAME
        store.delete_session(token)
        assert Index(database).nearest([0.0, 1.0], min_score=0.63) == [{"text": "Jagten", "score": 1.0}]
    finally:
        store.close()
        database.close()
