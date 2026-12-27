"""Routes that change settings, queue searches, plan chains and stream live events."""

import json
import queue
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from flighty.api import requests, schemas
from flighty.api.context import UNPROCESSABLE, ModelRouter, RunningApp
from flighty.api.fare_search import enqueue_live_searches
from flighty.app import App
from flighty.chain import planner
from flighty.chain.solver import Stay
from flighty.config import InvalidSettingError, SettingValue
from flighty.scan import jobs

KEEPALIVE_S = 20
router = ModelRouter()


@router.put("/api/settings")
def update_settings(app: RunningApp, body: dict[str, SettingValue]) -> dict[str, SettingValue]:
    try:
        app.settings.update(body)
    except InvalidSettingError as error:
        raise HTTPException(UNPROCESSABLE, str(error)) from error
    return app.settings.all()


@router.post("/api/route/sweep")
def sweep(app: RunningApp, body: requests.RouteSweep) -> schemas.Queued:
    _require_known_airports(app, body.origin, body.destination)
    queued = jobs.enqueue_route_sweep(app.db, app.settings, body.origin, body.destination)
    return schemas.Queued(queued=queued)


@router.post("/api/fare/check")
def check_fare(app: RunningApp, body: requests.FareCheck) -> schemas.Queued:
    """Queues a live search of the fare. Zero are queued when one is waiting already."""
    _require_known_airports(app, body.origin, body.destination)
    queued = jobs.enqueue_fare_check(app.db, body.trip(), app.settings.get("trip.max_stops"))
    return schemas.Queued(queued=queued)


@router.post("/api/fares/search")
def search_live(app: RunningApp, body: requests.FareFilter) -> schemas.Queued:
    """Queues live searches of the dates the filter covers and no recent search has priced."""
    return schemas.Queued(queued=enqueue_live_searches(app, body))


@router.post("/api/chains/solve")
def solve_chain(app: RunningApp, body: requests.ChainPlan) -> planner.ChainSolution:
    with _unknown_place_as_bad_request():
        return planner.solve(app, _chain_request(body))


@router.post("/api/chains/scan")
def scan_chain(app: RunningApp, body: requests.ChainPlan) -> schemas.ChainScan:
    request = _chain_request(body)
    with _unknown_place_as_bad_request():
        queued = planner.scan_missing_legs(app, request)
    return schemas.ChainScan(queued=queued, tag=request.tag)


@router.get("/api/events")
def events(app: RunningApp) -> StreamingResponse:
    return StreamingResponse(_event_lines(app), media_type="text/event-stream")


def _require_known_airports(app: App, origin: str, destination: str) -> None:
    if origin not in app.index or destination not in app.index:
        raise HTTPException(400, "unknown airport")


def _chain_request(plan: requests.ChainPlan) -> planner.ChainRequest:
    return planner.ChainRequest(
        home_spec=plan.home,
        stop_specs=tuple(stop.spec for stop in plan.stops),
        stays=tuple(Stay(stop.min_nights, stop.max_nights) for stop in plan.stops),
        start=plan.start,
        end=plan.end,
    )


@contextmanager
def _unknown_place_as_bad_request() -> Iterator[None]:
    try:
        yield
    except planner.UnknownPlaceError as error:
        raise HTTPException(400, str(error)) from error


def _event_lines(app: App) -> Iterator[str]:
    inbox = app.events.subscribe()
    try:
        while True:
            try:
                message = inbox.get(timeout=KEEPALIVE_S)
            except queue.Empty:
                yield ": keepalive\n\n"
            else:
                yield f"data: {json.dumps(message)}\n\n"
    finally:
        app.events.unsubscribe(inbox)
