"""Shared test setup: pytest loads this file before every test file."""
import os

import pytest

import backend.main
from backend.db import engine_for, metadata


@pytest.fixture(autouse=True)
def database_url(tmp_path, monkeypatch):
    """The database every test saves to, never the real data/climbs.db: a throwaway
    SQLite file, or with TEST_DATABASE_URL set (as in CI) a real Postgres, emptied
    before each test."""
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        engine = engine_for(url)
        metadata.drop_all(engine)
        metadata.create_all(engine)
    else:
        url = f"sqlite:///{tmp_path / 'climbs.db'}"
    monkeypatch.setattr(backend.main, "DATABASE_URL", url)
    return url


@pytest.fixture(autouse=True)
def no_failed_signins():
    """Each test starts with no wrong passwords counted against any username."""
    backend.main._failed_signins.clear()
    yield
    backend.main._failed_signins.clear()
