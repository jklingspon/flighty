"""Routes that read the boards of the web interface."""

from typing import Annotated

from fastapi import Query, Response

from flighty.api import requests, schemas
from flighty.api.best_now import best_now_board
from flighty.api.boards import (
    collapse_board,
    radar_board,
    recall_report,
    throwaway_board,
    tip_board,
)
from flighty.api.context import ModelRouter, RunningApp, RunningScanner
from flighty.api.deal_board import deal_board
from flighty.api.fare_search import find_fares
from flighty.api.hidden_city import hidden_city_board, skiplag_board
from flighty.api.other_gateways import gateway_board
from flighty.api.route_detail import route_detail
from flighty.api.seasons import season_board
from flighty.api.status import overview_counts, system_status
from flighty.api.watching import hunt_progress
from flighty.config import SettingValue
from flighty.db.rows import StoredTip
from flighty.geo.groups import enabled_airports
from flighty.trip import ROUND_TRIP

OK = 200
UNAVAILABLE = 503
router = ModelRouter()


@router.get("/api/overview")
def overview(app: RunningApp) -> schemas.Overview:
    return overview_counts(app)


@router.get("/api/deals")
def deals(app: RunningApp, state: str = "active", limit: int = 200) -> list[schemas.Deal]:
    return deal_board(app, state, limit)


@router.get("/api/radar")
def radar(app: RunningApp, origins: str = "", kind: str = ROUND_TRIP) -> list[schemas.RadarFare]:
    requested = [code.strip().upper() for code in origins.split(",") if code.strip()]
    return radar_board(app, requested or enabled_airports(app.db, app.index, "origin"), kind)


@router.get("/api/fares")
def fares(app: RunningApp, wanted: Annotated[requests.FareFilter, Query()]) -> schemas.FareSearch:
    return find_fares(app, wanted)


@router.get("/api/route")
def route(app: RunningApp, origin: str, destination: str) -> schemas.RouteData:
    return route_detail(app, origin.upper(), destination.upper())


@router.get("/api/hidden-city")
def hidden_city(app: RunningApp) -> schemas.HiddenCityBoard:
    return hidden_city_board(app)


@router.get("/api/skiplag")
def skiplag(app: RunningApp, limit: int = 200) -> list[schemas.HiddenCityFare]:
    return skiplag_board(app, limit)


@router.get("/api/throwaways")
def throwaways(app: RunningApp, limit: int = 100) -> list[schemas.Throwaway]:
    return throwaway_board(app, limit)


@router.get("/api/gateway-trips")
def gateway_trips(app: RunningApp) -> list[schemas.GatewayTrip]:
    return gateway_board(app)


@router.get("/api/hunts")
def hunts(app: RunningApp) -> list[schemas.Hunt]:
    return hunt_progress(app)


@router.get("/api/best-now")
def best_now(app: RunningApp) -> list[schemas.GroupBest]:
    return best_now_board(app)


@router.get("/api/seasons")
def seasons(app: RunningApp, kind: str = ROUND_TRIP) -> list[schemas.GroupSeason]:
    return season_board(app, kind)


@router.get("/api/recall")
def recall(app: RunningApp) -> schemas.Recall:
    return recall_report(app)


@router.get("/api/collapses")
def collapses(app: RunningApp) -> schemas.CollapseSweep:
    return collapse_board(app)


@router.get("/api/tips")
def tips(app: RunningApp, limit: int = 40) -> list[StoredTip]:
    return tip_board(app, limit)


@router.get("/api/health", responses={UNAVAILABLE: {"model": schemas.Health}})
def health(scanner: RunningScanner, response: Response) -> schemas.Health:
    """Answers 503 once a scanner lane has stalled. Reads no table, so it is cheap to poll."""
    lanes = scanner.lane_health()
    is_healthy = all(lane.ok for lane in lanes)
    response.status_code = OK if is_healthy else UNAVAILABLE
    return schemas.Health(ok=is_healthy, lanes=lanes)


@router.get("/api/system")
def system(app: RunningApp, scanner: RunningScanner) -> schemas.SystemData:
    return system_status(app, scanner.arm_count())


@router.get("/api/airports")
def airports(app: RunningApp, q: str) -> list[schemas.AirportMatch]:
    return [
        schemas.AirportMatch(
            iata=found.iata, city=found.city, country=found.country, name=found.name
        )
        for found in app.index.search(q)
    ]


@router.get("/api/settings")
def settings(app: RunningApp) -> dict[str, SettingValue]:
    return app.settings.all()
