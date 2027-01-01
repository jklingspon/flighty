"""Rows written into the test database and read back from it."""

import json
from typing import Any

from factories import stored_fare
from flighty.app import App
from flighty.db import insert_into, named
from flighty.db.rows import Fare
from flighty.providers import AreaRequest, SearchRequest
from flighty.scan import jobs

STORE_FARE = insert_into(Fare.TABLE, Fare.column_names())


def store_fare(app: App, **fields: Any) -> Fare:
    fare = stored_fare(**fields)
    app.db.execute(STORE_FARE, named(fare))
    return fare


def store_row(app: App, table: str, **columns: Any) -> int:
    cursor = app.db.execute(insert_into(table, tuple(columns)), columns)
    return cursor.lastrowid


def queued_searches(app: App) -> list[SearchRequest]:
    rows = app.db.query(
        "SELECT payload FROM job WHERE state = 'queued' AND kind = 'search' ORDER BY id"
    )
    return [jobs.search_request_from(json.loads(row["payload"])) for row in rows]


def queued_areas(app: App) -> list[AreaRequest]:
    rows = app.db.query("SELECT payload FROM job WHERE kind = 'area' ORDER BY id")
    payloads = [json.loads(row["payload"]) for row in rows]
    return [
        AreaRequest(**payload | {"nights": payload["nights"] and tuple(payload["nights"])})
        for payload in payloads
    ]


def queued_listings(app: App) -> list[jobs.Listing]:
    rows = app.db.query(
        "SELECT payload FROM job WHERE state = 'queued' AND kind = 'skiplagged' ORDER BY id"
    )
    return [jobs.Listing(**json.loads(row["payload"])) for row in rows]
