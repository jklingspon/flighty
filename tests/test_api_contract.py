import dataclasses
from pathlib import Path
from types import UnionType
from typing import get_args, get_type_hints

import pytest
from fastapi.routing import APIRoute
from pydantic import BaseModel

from flighty.analysis.audit import MatchRate
from flighty.analysis.deal_outcomes import DealOutcomes
from flighty.analysis.recall import RecallRow
from flighty.analysis.trip_length import LengthOption
from flighty.api import schemas
from flighty.api.server import ROUTERS
from flighty.chain import planner
from flighty.db.rows import (
    ArmRecord,
    FittedPrior,
    LoggedProbe,
    ModelRun,
    RecallCause,
    StoredTip,
)
from flighty.learn import booking_window
from flighty.scan.jobs import Progress
from flighty.scan.scanner import LaneHealth
from flighty.scan.split import PricedPart, SplitPlan
from typescript_types import TypeScriptTypes

TYPES = TypeScriptTypes(Path(__file__).parent.parent / "web" / "src" / "lib" / "types.ts")
PLACE_DETAILS = {"country", "continent", "lat", "lon"}
HUNT_TICKET = {"airline", "nights", "bag_fee"}
TICKET = {*HUNT_TICKET, "zone"}
SPLIT_PART_KEY = {"rule_id", "depart_date", "return_date", "plan", "part"}
CONTRACT = [
    (
        schemas.Deal,
        "Deal",
        {
            "carrier",
            "source",
            "next_verify_at",
            "verify_interval_s",
            "misses",
            "alerted_at",
            "alerted_price",
            "discord_message_id",
        },
    ),
    (schemas.CheaperNearby, "Deal.cheaper_nearby", {"destination", "depart_date", "return_date"}),
    (schemas.Fare, "Fare", {"carrier"}),
    (schemas.StoredFare, "Fare", {"carrier", "first_seen"}),
    (schemas.RadarFare, "RadarFare", {"carrier"}),
    (schemas.FareSearch, "FareSearch", set()),
    (schemas.OneWayPair, "OneWayPair", set()),
    (Progress, "FareSearch.progress", set()),
    (schemas.Throwaway, "Throwaway", {"carrier", "first_seen"}),
    (StoredTip, "Tip", {"price", "first_seen"}),
    (schemas.Collapse, "Collapse", {*TICKET, *PLACE_DETAILS}),
    (schemas.CollapseSweep, "CollapseSweep", set()),
    (
        schemas.WatchedTrip,
        "WatchedTrip",
        {"rule_id", "max_price", "carrier", "alerted_price", *PLACE_DETAILS},
    ),
    (
        schemas.HuntCell,
        "HuntCell",
        {"rule_id", "searched_at", "city", *HUNT_TICKET, *PLACE_DETAILS},
    ),
    (SplitPlan, "SplitPlan", {"depart_date", "return_date"}),
    (PricedPart, "SplitPart", {"searched_at", "through_price", *SPLIT_PART_KEY}),
    (schemas.Hunt, "Hunt", set()),
    (schemas.TripLeg, "TripLeg", set()),
    (schemas.CompleteTrip, "CompleteTrip", {"city"}),
    (schemas.GroupBest, "GroupBest", set()),
    (schemas.SeasonMonth, "SeasonMonth", set()),
    (schemas.GroupSeason, "GroupSeason", set()),
    (schemas.HiddenCityFare, "HiddenCityFare", {"carrier", "first_seen"}),
    (schemas.HiddenCityTrip, "HiddenCityTrip", {"carrier", "first_seen", "back_carrier"}),
    (schemas.HiddenCityBoard, "HiddenCityBoard", set()),
    (schemas.GatewayTrip, "GatewayTrip", set()),
    (schemas.Booking, "Booking", set()),
    (schemas.GatewayLeg, "GatewayTrip.leg", set()),
    (schemas.HomeFare, "GatewayTrip.from_home", set()),
    (schemas.Group, "Group", set()),
    (schemas.Place, "Airport", {"name", "city", "country"}),
    (schemas.Place, "RoutePlace", {"iata", "name", "lat", "lon"}),
    (schemas.WatchRule, "StoredWatchRule", set()),
    (schemas.Overview, "Overview", {"probes_today", "now"}),
    (schemas.RouteStat, "RouteStat", {"median"}),
    (LengthOption, "TripLength", set()),
    (schemas.HistoryDay, "HistoryDay", {"mean", "n"}),
    (schemas.TripHistory, "TripHistory", set()),
    (schemas.PricePoint, "TripHistory.points", set()),
    (schemas.Timing, "Timing", {"fare"}),
    (booking_window.BookingCurve, "Timing.curve", set()),
    (booking_window.CurvePoint, "CurvePoint", set()),
    (booking_window.BestWindow, "Timing.curve.best_window", set()),
    (booking_window.DropSignal, "Timing.signal", set()),
    (schemas.RouteTiming, "RouteData.timing", {"available"}),
    (
        schemas.TrackedFlight,
        "TrackedFlight",
        {"origin", "destination", "cabin", "carrier", "nights", "bag_fee", "price"},
    ),
    (schemas.RouteData, "RouteData", set()),
    (Progress, "RouteData.sweep", {"finished"}),
    (Progress, "ChainSolution.progress", {"finished"}),
    (planner.ChainSolution, "ChainSolution", {"nodes", "tag"}),
    (planner.Coverage, "ChainSolution.coverage", set()),
    (planner.PlannedItinerary, "Itinerary", set()),
    (planner.PlannedLeg, "ChainLeg", set()),
    (schemas.ProviderStatus, "ProviderStatus", {"quotes"}),
    (LoggedProbe, "Probe", {"kind"}),
    (ArmRecord, "ScanArm", set()),
    (schemas.QueuedJobs, "QueuedJobs", set()),
    (ModelRun, "TimingModel", {"id", "path"}),
    (FittedPrior, "DistancePrior", {"intercept", "updated_at"}),
    (MatchRate, "SourceAudit", {"matched"}),
    (DealOutcomes, "DealOutcomes", set()),
    (schemas.SystemData, "SystemData", set()),
    (RecallRow, "RecallRow", {"source", "mistake", "detected_at"}),
    (RecallCause, "RecallRow.cause", set()),
    (schemas.Recall, "Recall", set()),
]
ANSWERS_WITHOUT_A_TYPESCRIPT_TYPE = {
    schemas.AirportMatch,
    schemas.Resolution,
    schemas.Queued,
    schemas.ChainScan,
    schemas.Health,
    LaneHealth,
}


def emitted_fields(model: type) -> set[str]:
    if issubclass(model, BaseModel):
        return set(model.model_fields)
    return {field.name for field in dataclasses.fields(model)}


def is_model(annotation: object) -> bool:
    is_class = isinstance(annotation, type)
    return is_class and (issubclass(annotation, BaseModel) or dataclasses.is_dataclass(annotation))


def models_within(annotation: object, found: set[type]) -> set[type]:
    """Every response model that the annotation names, directly or through its fields."""
    if is_model(annotation) and annotation not in found:
        found.add(annotation)
        for field_type in get_type_hints(annotation).values():
            models_within(field_type, found)
    if isinstance(annotation, UnionType) or get_args(annotation):
        for argument in get_args(annotation):
            models_within(argument, found)
    return found


def answered_models() -> set[type]:
    found: set[type] = set()
    for router in ROUTERS:
        for route in router.routes:
            if isinstance(route, APIRoute):
                models_within(route.response_model, found)
    return found


def contract_id(entry: tuple) -> str:
    model, type_name, _ = entry
    return f"{model.__name__} as {type_name}"


@pytest.mark.parametrize(("model", "type_name", "unread"), CONTRACT, ids=map(contract_id, CONTRACT))
def test_a_response_model_emits_the_fields_its_typescript_type_reads(model, type_name, unread):
    read_by_the_interface = TYPES.fields(type_name)
    assert not unread & read_by_the_interface
    assert emitted_fields(model) == read_by_the_interface | unread


def test_every_model_a_route_answers_with_is_under_the_contract():
    under_contract = {model for model, _, _ in CONTRACT}
    assert answered_models() - under_contract == ANSWERS_WITHOUT_A_TYPESCRIPT_TYPE


def test_every_route_declares_what_it_answers_with():
    undeclared = [
        route.path
        for router in ROUTERS
        for route in router.routes
        if isinstance(route, APIRoute) and route.response_model is None
    ]
    assert undeclared == ["/api/events"]


def test_a_changed_typescript_field_breaks_the_contract(tmp_path):
    renamed = tmp_path / "types.ts"
    renamed.write_text("export type Recall = { rows: RecallRow[]; totals: number };\n")
    assert TypeScriptTypes(renamed).fields("Recall") != emitted_fields(schemas.Recall)


def test_typescript_types_are_read_through_intersections_and_generics(tmp_path):
    declared = tmp_path / "types.ts"
    declared.write_text(
        "type Named = { name: string; tags?: string[] };\n"
        "export type Stored = Named &\n  { id: number; place: { lat: number } | null };\n"
        "export type Draft = Omit<Stored, 'id'> & { id: null };\n"
        "export type Label = Pick<Stored, 'id' | 'name'>;\n"
    )
    types = TypeScriptTypes(declared)
    assert types.fields("Stored") == {"name", "tags", "id", "place"}
    assert types.fields("Stored.place") == {"lat"}
    assert types.fields("Draft") == {"name", "tags", "id", "place"}
    assert types.fields("Label") == {"id", "name"}
