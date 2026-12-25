"""Routes that list, resolve and edit watch groups."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException

from flighty.api import requests, schemas
from flighty.api.context import ModelRouter, RunningApp, RunningScanner
from flighty.api.watching import group_list
from flighty.db import insert_into, set_by_name
from flighty.geo.groups import resolve_spec

GROUP_COLUMNS = ("name", "role", "spec", "weight", "enabled")
INSERT_GROUP = insert_into("watch_group", GROUP_COLUMNS)
UPDATE_GROUP = f"UPDATE watch_group SET {set_by_name(GROUP_COLUMNS)} WHERE id = :id"
NOT_FOUND = 404
CONFLICT = 409
router = ModelRouter()


@router.get("/api/groups")
def groups(app: RunningApp) -> list[schemas.Group]:
    return group_list(app)


@router.post("/api/groups/resolve")
def resolve(app: RunningApp, body: requests.SpecToResolve) -> schemas.Resolution:
    resolution = resolve_spec(app.index, body.spec)
    return schemas.Resolution(airports=resolution.airports, unresolved=resolution.unresolved)


@router.post("/api/groups")
def create_group(
    app: RunningApp, scanner: RunningScanner, body: requests.GroupFields
) -> list[schemas.Group]:
    with _taken_name_as_conflict(body.name):
        app.db.execute(INSERT_GROUP, body.columns())
    scanner.invalidate_arms()
    return group_list(app)


@router.put("/api/groups/{group_id}")
def update_group(
    app: RunningApp, scanner: RunningScanner, group_id: int, body: requests.GroupFields
) -> list[schemas.Group]:
    with _taken_name_as_conflict(body.name):
        updated = app.db.execute(UPDATE_GROUP, body.columns() | {"id": group_id})
    _require_found(updated, group_id)
    scanner.invalidate_arms()
    return group_list(app)


@router.delete("/api/groups/{group_id}")
def delete_group(app: RunningApp, scanner: RunningScanner, group_id: int) -> list[schemas.Group]:
    deleted = app.db.execute("DELETE FROM watch_group WHERE id = ?", (group_id,))
    _require_found(deleted, group_id)
    scanner.invalidate_arms()
    return group_list(app)


@contextmanager
def _taken_name_as_conflict(name: str) -> Iterator[None]:
    try:
        yield
    except sqlite3.IntegrityError as error:
        raise HTTPException(CONFLICT, f"a group named {name} exists already") from error


def _require_found(changed: sqlite3.Cursor, group_id: int) -> None:
    if changed.rowcount == 0:
        raise HTTPException(NOT_FOUND, f"no group has the id {group_id}")
