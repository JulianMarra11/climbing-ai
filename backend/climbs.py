"""Analyzed climbs saved in the database (see backend/db.py), so a climber can look
back at them later. Each function takes the database URL, so tests can point it at
a throwaway file.
"""
import json
import re
from datetime import datetime, timezone

from sqlalchemy import Column, ForeignKey, Integer, String, Table, Text, insert, inspect, select, text

from backend import accounts  # noqa: F401 (defines the users table that climbs point to)
from backend.db import engine_for, metadata, upgrades

GRADES = [f"V{number}" for number in range(18)]  # V0 to V17

climbs_table = Table(
    "climbs", metadata,
    Column("id", Integer, primary_key=True),
    Column("analyzed_at", String(40), nullable=False),  # UTC, as ISO 8601 text: sorts by time
    Column("grade", String(3)),                         # V0 to V17, or NULL when not given
    Column("filename", Text),
    Column("result", Text, nullable=False),             # the analysis result as JSON, without poses
    # Whose climb it is. NULL for climbs saved before accounts existed: nobody sees those.
    Column("user_id", Integer, ForeignKey("users.id"), index=True),
)


def _add_owner_column(engine):
    """Climbs saved before accounts have no user_id column: add it, empty."""
    if "user_id" not in {column["name"] for column in inspect(engine).get_columns("climbs")}:
        with engine.begin() as db:
            db.execute(text("ALTER TABLE climbs ADD COLUMN user_id INTEGER REFERENCES users(id)"))


upgrades.append(_add_owner_column)


def parse_grade(text):
    """The grade in standard form ("v5 " gives "V5"), or None for no grade.
    Raises ValueError for anything that isn't V0 to V17."""
    if text is None or not text.strip():
        return None
    match = re.fullmatch(r"[vV](\d{1,2})", text.strip())
    if match is None or f"V{int(match[1])}" not in GRADES:
        raise ValueError("The grade must be on the V scale, from V0 to V17.")
    return f"V{int(match[1])}"


def save_climb(url, result, user_id, grade=None, filename=None, analyzed_at=None):
    """Save one analysis result as user_id's and return the new climb's id. The landmarks of
    every frame are left out: they're megabytes and the summary already has
    what they showed."""
    analyzed_at = analyzed_at or datetime.now(timezone.utc)
    kept = {key: value for key, value in result.items() if key != "poses"}
    # begin() commits when the block ends, or undoes everything if it fails.
    with engine_for(url).begin() as db:
        row = db.execute(insert(climbs_table).values(
            analyzed_at=analyzed_at.isoformat(), grade=grade, filename=filename,
            result=json.dumps(kept), user_id=user_id))
        return row.inserted_primary_key[0]


def list_climbs(url, user_id):
    """user_id's saved climbs, newest first."""
    if user_id is None:
        return []
    columns = [climbs_table.c[name] for name in ("id", "analyzed_at", "grade", "filename", "result")]
    query = (select(*columns).where(climbs_table.c.user_id == user_id)
             .order_by(climbs_table.c.analyzed_at.desc(), climbs_table.c.id.desc()))
    with engine_for(url).connect() as db:
        rows = db.execute(query).mappings().all()  # rows readable by column name
    return [{**row, "result": json.loads(row["result"])} for row in rows]


# The numbers compared across grades: the ones every climb has, with or without holds.
COMPARED = ["duration_s", "average_speed", "path_efficiency", "time_paused_s", "straight_arm_share"]


def _compared_numbers(result):
    """The compared numbers of one saved result. Straight arms is the two arms'
    average; anything missing or unknown is None."""
    metrics = result.get("metrics") or {}
    numbers = {name: metrics.get(name) for name in COMPARED}
    arms = numbers["straight_arm_share"]
    if isinstance(arms, dict):
        known = [share for share in arms.values() if share is not None]
        numbers["straight_arm_share"] = sum(known) / len(known) if known else None
    return numbers


def compare_grades(climbs):
    """For each grade climbed, easiest first: how many climbs, and the average of
    each compared number over the climbs where it's known (None if it never is).
    Climbs without a grade are left out."""
    by_grade = {}
    for climb in climbs:
        if climb["grade"] is not None:
            by_grade.setdefault(climb["grade"], []).append(_compared_numbers(climb["result"]))
    rows = []
    for grade in sorted(by_grade, key=GRADES.index):
        row = {"grade": grade, "climbs": len(by_grade[grade])}
        for name in COMPARED:
            known = [numbers[name] for numbers in by_grade[grade] if numbers[name] is not None]
            row[name] = round(sum(known) / len(known), 3) if known else None
        rows.append(row)
    return rows
