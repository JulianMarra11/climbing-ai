"""Shared test setup: pytest loads this file before every test file."""
import pytest

import backend.main


@pytest.fixture(autouse=True)
def climbs_in_a_temporary_file(tmp_path, monkeypatch):
    """Save climbs to a throwaway file in every test, never to the real data/climbs.db."""
    monkeypatch.setattr(backend.main, "CLIMBS_DB", tmp_path / "climbs.db")
