"""Analyzed climbs saved in a SQLite file, so a climber can look back at them later.

SQLite is a whole database in one file, built into Python (the sqlite3 module), so
there's no database server to run. Each function opens its own connection: jobs
finish in background threads, and a sqlite3 connection must stay in the thread
that made it.
"""
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

GRADES = [f"V{number}" for number in range(18)]  # V0 to V17

_SCHEMA = """
CREATE TABLE IF NOT EXISTS climbs (
    id INTEGER PRIMARY KEY,
    analyzed_at TEXT NOT NULL,  -- when, in UTC, as ISO 8601 text: sorts by time
    grade TEXT,                 -- V0 to V17, or NULL when not given
    filename TEXT,
    result TEXT NOT NULL        -- the analysis result as JSON, without poses
)
"""


def parse_grade(text):
    """The grade in standard form ("v5 " gives "V5"), or None for no grade.
    Raises ValueError for anything that isn't V0 to V17."""
    if text is None or not text.strip():
        return None
    match = re.fullmatch(r"[vV](\d{1,2})", text.strip())
    if match is None or f"V{int(match[1])}" not in GRADES:
        raise ValueError("The grade must be on the V scale, from V0 to V17.")
    return f"V{int(match[1])}"


def _connect(path):
    """A connection to the climbs file, creating the table the first time."""
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row  # rows can be read by column name
    db.execute(_SCHEMA)
    return db


def save_climb(path, result, grade=None, filename=None, analyzed_at=None):
    """Save one analysis result and return the new climb's id. The landmarks of
    every frame are left out: they're megabytes and the summary already has
    what they showed."""
    analyzed_at = analyzed_at or datetime.now(timezone.utc)
    kept = {key: value for key, value in result.items() if key != "poses"}
    # "with db" commits on success; closing() then closes the file.
    with closing(_connect(path)) as db, db:
        cursor = db.execute(
            "INSERT INTO climbs (analyzed_at, grade, filename, result) VALUES (?, ?, ?, ?)",
            (analyzed_at.isoformat(), grade, filename, json.dumps(kept)),
        )
        return cursor.lastrowid


def list_climbs(path):
    """Every saved climb, newest first."""
    with closing(_connect(path)) as db:
        rows = db.execute("SELECT * FROM climbs ORDER BY analyzed_at DESC, id DESC").fetchall()
    return [
        {
            "id": row["id"],
            "analyzed_at": row["analyzed_at"],
            "grade": row["grade"],
            "filename": row["filename"],
            "result": json.loads(row["result"]),
        }
        for row in rows
    ]
