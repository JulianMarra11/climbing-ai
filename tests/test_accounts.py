from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

from backend import accounts
from backend.accounts import (UsernameTaken, authenticate, create_user, end_session, parse_username,
                              sessions_table, start_session, user_for_session, users_table)
from backend.db import engine_for


@pytest.mark.parametrize("text, username", [
    ("julian", "julian"),
    ("  Julian_11 ", "julian_11"),  # trimmed, lower case
    ("abc", "abc"),
    ("a" * 30, "a" * 30),
])
def test_usernames_are_read_in_standard_form(text, username):
    assert parse_username(text) == username


@pytest.mark.parametrize("text", ["ab", "a" * 31, "has space", "émile", "a.b", "", None])
def test_bad_usernames_are_refused(text):
    with pytest.raises(ValueError, match="3 to 30"):
        parse_username(text)


def test_an_account_signs_in_with_its_password(database_url):
    user_id = create_user(database_url, "Julian", "correct horse")

    assert authenticate(database_url, "julian", "correct horse") == user_id
    assert authenticate(database_url, " JULIAN ", "correct horse") == user_id  # usernames ignore case


def test_a_wrong_password_or_username_does_not_sign_in(database_url):
    create_user(database_url, "julian", "correct horse")

    assert authenticate(database_url, "julian", "wrong horse") is None
    assert authenticate(database_url, "nobody", "correct horse") is None
    assert authenticate(database_url, "x", "correct horse") is None  # not even a valid username


def test_the_password_itself_is_never_stored(database_url):
    create_user(database_url, "julian", "correct horse")

    with engine_for(database_url).connect() as db:
        stored = db.execute(select(users_table.c.password_hash)).scalar_one()
    assert "correct horse" not in stored
    assert stored.startswith("$argon2id$")


def test_a_username_can_only_be_taken_once(database_url):
    create_user(database_url, "julian", "correct horse")

    with pytest.raises(UsernameTaken):
        create_user(database_url, "JULIAN", "another one")


@pytest.mark.parametrize("password", ["short", "x" * 129, ""])
def test_passwords_must_be_8_to_128_characters(database_url, password):
    with pytest.raises(ValueError, match="8 to 128"):
        create_user(database_url, "julian", password)


def test_a_session_token_signs_in_until_it_ends(database_url):
    user_id = create_user(database_url, "julian", "correct horse")
    token = start_session(database_url, user_id)

    assert user_for_session(database_url, token) == {"id": user_id, "username": "julian"}
    end_session(database_url, token)
    assert user_for_session(database_url, token) is None


def test_unknown_or_missing_tokens_sign_in_nobody(database_url):
    assert user_for_session(database_url, "made-up-token") is None
    assert user_for_session(database_url, None) is None


def test_only_a_hash_of_the_token_is_stored(database_url):
    token = start_session(database_url, create_user(database_url, "julian", "correct horse"))

    with engine_for(database_url).connect() as db:
        stored = db.execute(select(sessions_table.c.token_hash)).scalar_one()
    assert token not in stored
    assert len(stored) == 64  # SHA-256 in hex


def test_an_expired_session_signs_in_nobody(database_url):
    token = start_session(database_url, create_user(database_url, "julian", "correct horse"))
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    with engine_for(database_url).begin() as db:
        db.execute(update(sessions_table).values(expires_at=yesterday))

    assert user_for_session(database_url, token) is None


def test_sessions_last_30_days(database_url):
    start_session(database_url, create_user(database_url, "julian", "correct horse"))

    with engine_for(database_url).connect() as db:
        expires = datetime.fromisoformat(db.execute(select(sessions_table.c.expires_at)).scalar_one())
    assert timedelta(days=29, hours=23) < expires - datetime.now(timezone.utc) <= timedelta(days=30)
    assert accounts.SESSION_DAYS == 30
