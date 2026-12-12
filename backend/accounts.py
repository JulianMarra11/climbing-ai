"""Accounts: usernames, passwords and sign-in sessions, stored in the database.

Passwords are never stored, only an argon2 hash of them: a slow, salted one-way
function, so a leaked database doesn't hand out passwords and guessing them back
costs a lot per guess. Signing in gives a random session token that the browser
keeps in a cookie; the database keeps only a SHA-256 of it, so a leaked database
can't be used to sign in as anyone either.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import Column, ForeignKey, Integer, String, Table, delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from backend.db import engine_for, metadata

MIN_PASSWORD = 8
MAX_PASSWORD = 128  # hashing a huge "password" would be free work for an attacker
SESSION_DAYS = 30

users_table = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True),
    Column("username", String(30), nullable=False, unique=True),  # stored in lower case
    Column("password_hash", String(200), nullable=False),
    Column("created_at", String(40), nullable=False),
)

sessions_table = Table(
    "sessions", metadata,
    Column("token_hash", String(64), primary_key=True),  # SHA-256 of the cookie's token
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("expires_at", String(40), nullable=False),
)

_hasher = PasswordHasher()
# Checked against when the username doesn't exist, so a wrong username takes as long
# as a wrong password and the timing doesn't tell which usernames are taken.
_NOBODY = _hasher.hash("no account has this password")


class UsernameTaken(ValueError):
    pass


def parse_username(text):
    """The username in standard form (trimmed, lower case). Raises ValueError unless
    it's 3 to 30 letters, digits, _ or -."""
    username = (text or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{3,30}", username):
        raise ValueError("Usernames are 3 to 30 letters, digits, _ or -.")
    return username


def check_password(password):
    """Raises ValueError unless the password is a sensible length."""
    if not MIN_PASSWORD <= len(password or "") <= MAX_PASSWORD:
        raise ValueError(f"Passwords are {MIN_PASSWORD} to {MAX_PASSWORD} characters.")


def _now():
    return datetime.now(timezone.utc)


def create_user(url, username, password):
    """Make an account and return its id. Raises ValueError for a bad username or
    password, and UsernameTaken if someone has it already."""
    username = parse_username(username)
    check_password(password)
    try:
        with engine_for(url).begin() as db:
            row = db.execute(insert(users_table).values(
                username=username, password_hash=_hasher.hash(password),
                created_at=_now().isoformat()))
            return row.inserted_primary_key[0]
    except IntegrityError as error:  # the unique username column refused it
        raise UsernameTaken("That username is taken.") from error


def authenticate(url, username, password):
    """The user's id if the username and password match, else None."""
    try:
        username = parse_username(username)
    except ValueError:
        username = None
    with engine_for(url).connect() as db:
        user = db.execute(select(users_table).where(users_table.c.username == username)).mappings().first()
    try:
        _hasher.verify(user["password_hash"] if user else _NOBODY, password or "")
    except VerifyMismatchError:
        return None
    if user is None:
        return None
    if _hasher.check_needs_rehash(user["password_hash"]):
        # Hashed with older, weaker settings: upgrade it now that we know the password.
        with engine_for(url).begin() as db:
            db.execute(update(users_table).where(users_table.c.id == user["id"])
                       .values(password_hash=_hasher.hash(password)))
    return user["id"]


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(url, user_id):
    """Sign a user in: returns a new random token for their cookie."""
    token = secrets.token_urlsafe(32)
    with engine_for(url).begin() as db:
        db.execute(insert(sessions_table).values(
            token_hash=_token_hash(token), user_id=user_id,
            expires_at=(_now() + timedelta(days=SESSION_DAYS)).isoformat()))
    return token


def user_for_session(url, token):
    """{"id", "username"} of whoever this cookie's token signs in, or None if it's
    unknown or expired."""
    if not token:
        return None
    query = (select(users_table.c.id, users_table.c.username, sessions_table.c.expires_at)
             .join(sessions_table, sessions_table.c.user_id == users_table.c.id)
             .where(sessions_table.c.token_hash == _token_hash(token)))
    with engine_for(url).connect() as db:
        row = db.execute(query).mappings().first()
    if row is None or datetime.fromisoformat(row["expires_at"]) <= _now():
        return None
    return {"id": row["id"], "username": row["username"]}


def end_session(url, token):
    """Sign out: the token stops working."""
    if token:
        with engine_for(url).begin() as db:
            db.execute(delete(sessions_table).where(sessions_table.c.token_hash == _token_hash(token)))
