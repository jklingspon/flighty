"""Routes that list and edit watch rules and list their matches."""

import sqlite3

from fastapi import HTTPException

from flighty.api import requests, schemas, watching
from flighty.api.context import ModelRouter, RunningApp
from flighty.db import insert_into, set_by_name

RULE_COLUMNS = (
    "name",
    "origins",
    "destinations",
    "trip",
    "depart_from",
    "depart_to",
    "min_nights",
    "max_nights",
    "max_price",
    "max_stops",
    "enabled",
    "return_by",
    "weekdays",
    "leave_after",
    "leave_before",
    "max_hours",
    "avoid_airlines",
    "with_bag",
)
INSERT_RULE = insert_into("watch_rule", RULE_COLUMNS)
UPDATE_RULE = f"UPDATE watch_rule SET {set_by_name(RULE_COLUMNS)} WHERE id = :id"
NOT_FOUND = 404
router = ModelRouter()


@router.get("/api/rules")
def rules(app: RunningApp) -> list[schemas.WatchRule]:
    return watching.watch_rules(app)


@router.get("/api/rules/matches")
def rule_matches(app: RunningApp, limit: int = 60) -> list[schemas.WatchedTrip]:
    return watching.rule_matches(app, limit)


@router.post("/api/rules")
def create_rule(app: RunningApp, body: requests.RuleFields) -> list[schemas.WatchRule]:
    app.db.execute(INSERT_RULE, body.columns())
    return watching.watch_rules(app)


@router.put("/api/rules/{rule_id}")
def update_rule(
    app: RunningApp, rule_id: int, body: requests.RuleFields
) -> list[schemas.WatchRule]:
    with app.db.transaction():
        updated = app.db.execute(UPDATE_RULE, body.columns() | {"id": rule_id})
        app.db.execute("DELETE FROM rule_match WHERE rule_id = ?", (rule_id,))
    _require_found(updated, rule_id)
    return watching.watch_rules(app)


@router.delete("/api/rules/{rule_id}")
def delete_rule(app: RunningApp, rule_id: int) -> list[schemas.WatchRule]:
    with app.db.transaction():
        deleted = app.db.execute("DELETE FROM watch_rule WHERE id = ?", (rule_id,))
        app.db.execute("DELETE FROM rule_match WHERE rule_id = ?", (rule_id,))
    _require_found(deleted, rule_id)
    return watching.watch_rules(app)


def _require_found(changed: sqlite3.Cursor, rule_id: int) -> None:
    if changed.rowcount == 0:
        raise HTTPException(NOT_FOUND, f"no rule has the id {rule_id}")
