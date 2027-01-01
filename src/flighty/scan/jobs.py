"""Persistent queue of one-off probes requested by deals, sweeps and the chain builder."""

import itertools
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from operator import attrgetter
from typing import TYPE_CHECKING, Any

from flighty.analysis.audit import AuditedFare
from flighty.clock import (
    SECONDS_PER_HOUR,
    SECONDS_PER_MINUTE,
    date_pair,
    days_from_today,
    now,
    today,
)
from flighty.config import Settings
from flighty.db import Database, insert_into, named
from flighty.db.rows import Deal
from flighty.providers import ECONOMY, AreaRequest, Quote, SearchRequest
from flighty.scan.trip_length import sample_nights, sweep_lengths
from flighty.trip import Trip

if TYPE_CHECKING:
    from flighty.tips.reader import Tip

SEARCH = "search"
SKIPLAGGED = "skiplagged"
AREA = "area"
NEIGHBOR_DAY_OFFSETS = (-3, -2, -1, 1, 2, 3)
NEIGHBOR_PRIORITY = 5.0
SWEEP_PRIORITY = 8.0
SWEEP_STEP_DAYS = 10
SWEEP_EXTRA_LEAD_DAYS = 2
FOLLOW_UP_PRIORITY = 2.0
FOLLOW_UP_TAG_PREFIX = "follow:"
AUDIT_PRIORITY = 6.0
AUDIT_TAG_PREFIX = "audit:"
REQUESTED_TAG_PREFIX = "search:"
NEAREST_PRIORITY = 11.0
CONFIRM_PRIORITY = 10.5
REQUESTED_PRIORITY = 9.5
CONFIRMED_PER_AREA = 3
CONFIRMED_PER_SEARCH = 15
MATCH_PRIORITY = 9.0
MATCH_TAG_PREFIX = "match:"
MATCH_CHECK_HOLDS_S = 12 * SECONDS_PER_HOUR
ONE_WAY_MATCH_PRIORITY = 1.5
SALE_PRIORITY = 4.0
TIP_PRIORITY = 10.0
ELSEWHERE_TIP_PRIORITY = 3.8
TIP_CHECK_WEEKS = (3, 6, 9, 13, 18, 24, 30, 38)
TIP_CHECK_NIGHTS = (7, 10)
COLLAPSE_CHECK_NIGHTS = (None, 7, 10)
MAX_ATTEMPTS = 3
RETRY_AFTER_S = 10 * SECONDS_PER_MINUTE
NEXT_QUEUED = (
    "SELECT id, tag, payload, priority FROM job "
    "WHERE state = 'queued' AND kind = ? AND retry_at <= ? ORDER BY priority DESC, id LIMIT 1"
)
RETRY_OR_GIVE_UP = (
    "UPDATE job SET attempts = attempts + 1, retry_at = :retry_at, "
    "state = CASE WHEN attempts + 1 < :max_attempts THEN 'queued' ELSE 'failed' END "
    "WHERE id = :id"
)
Route = tuple[str, str]
Payload = dict[str, Any]


@dataclass(frozen=True)
class NewJob:
    kind: str
    payload: str
    priority: float
    tag: str
    created_at: int


ENQUEUE = insert_into("job", ("kind", "payload", "priority", "tag", "created_at"))


@dataclass(frozen=True)
class SearchJob:
    id: int
    tag: str
    request: SearchRequest
    audited: AuditedFare | None
    priority: float

    @property
    def is_urgent(self) -> bool:
        return self.priority >= REQUESTED_PRIORITY


@dataclass(frozen=True)
class Listing:
    """Every flight of one route on one day."""

    origin: str
    destination: str
    depart_date: str


@dataclass(frozen=True)
class SkiplaggedJob:
    id: int
    tag: str
    origin: str
    destination: str
    depart_date: str


@dataclass(frozen=True)
class AreaJob:
    id: int
    tag: str
    request: AreaRequest


@dataclass(frozen=True)
class FinishedSearch:
    """A search job that succeeded: its tag, its request and the quotes it found."""

    tag: str
    request: SearchRequest
    quotes: list[Quote]


@dataclass(frozen=True)
class Progress:
    queued: int
    finished: int


def enqueue_search(db: Database, request: SearchRequest, priority: float, tag: str) -> None:
    enqueue_searches(db, [request], priority, tag)


def enqueue_searches(
    db: Database, requests: Iterable[SearchRequest], priority: float, tag: str
) -> None:
    """Queues the searches under one tag in a single write."""
    created_at = now()
    queued = [
        NewJob(SEARCH, json.dumps(asdict(request)), priority, tag, created_at)
        for request in requests
    ]
    db.executemany(ENQUEUE, [named(job) for job in queued])


def enqueue_skiplagged(db: Database, origin: str, destination: str, depart_date: str) -> None:
    payload = {"origin": origin, "destination": destination, "depart_date": depart_date}
    tag = f"skiplag:{origin}-{destination}:{depart_date}"
    if not is_queued(db, tag):
        job = NewJob(SKIPLAGGED, json.dumps(payload), NEIGHBOR_PRIORITY, tag, now())
        db.execute(ENQUEUE, named(job))


def enqueue_day_listings(db: Database, listings: Iterable[Listing], tag: str) -> None:
    """Asks Skiplagged for every flight of each route and day."""
    created_at = now()
    queued = [
        NewJob(SKIPLAGGED, json.dumps(asdict(listing)), REQUESTED_PRIORITY, tag, created_at)
        for listing in listings
    ]
    db.executemany(ENQUEUE, [named(job) for job in queued])


def enqueue_area_searches(db: Database, requests: Iterable[AreaRequest], tag: str) -> None:
    created_at = now()
    queued = [
        NewJob(AREA, json.dumps(asdict(request)), REQUESTED_PRIORITY, tag, created_at)
        for request in requests
    ]
    db.executemany(ENQUEUE, [named(job) for job in queued])


def drop_queued(db: Database, tag_prefix: str) -> None:
    db.execute("DELETE FROM job WHERE state = 'queued' AND tag LIKE ?", (tag_prefix + "%",))


def is_queued(db: Database, tag: str) -> bool:
    return bool(db.scalar("SELECT 1 FROM job WHERE tag = ? AND state = 'queued'", (tag,)))


def was_queued_since(db: Database, tag: str, t_since: int) -> bool:
    return bool(db.scalar("SELECT 1 FROM job WHERE tag = ? AND created_at >= ?", (tag, t_since)))


def next_search_job(db: Database) -> SearchJob | None:
    queued = db.one(NEXT_QUEUED, (SEARCH, now()))
    if queued is None:
        return None
    payload = json.loads(queued["payload"])
    request = search_request_from(payload)
    audited = _audited(request, payload)
    return SearchJob(queued["id"], queued["tag"], request, audited, queued["priority"])


def next_skiplagged_job(db: Database) -> SkiplaggedJob | None:
    queued = db.one(NEXT_QUEUED, (SKIPLAGGED, now()))
    if queued is None:
        return None
    return SkiplaggedJob(queued["id"], queued["tag"], **json.loads(queued["payload"]))


def next_area_job(db: Database) -> AreaJob | None:
    queued = db.one(NEXT_QUEUED, (AREA, now()))
    if queued is None:
        return None
    payload = json.loads(queued["payload"])
    stay = tuple(payload["nights"]) if payload["nights"] else None
    return AreaJob(queued["id"], queued["tag"], AreaRequest(**payload | {"nights": stay}))


def finish_job(db: Database, job_id: int, ok: bool) -> None:
    """Marks a job done, or keeps it for a later attempt when its request got no answer."""
    if ok:
        db.execute("UPDATE job SET state = 'done' WHERE id = ?", (job_id,))
        return
    retry = {"id": job_id, "retry_at": now() + RETRY_AFTER_S, "max_attempts": MAX_ATTEMPTS}
    db.execute(RETRY_OR_GIVE_UP, retry)


def search_request_from(payload: Payload) -> SearchRequest:
    return SearchRequest(
        origins=tuple(payload["origins"]),
        destinations=tuple(payload["destinations"]),
        depart_date=payload["depart_date"],
        return_date=payload["return_date"],
        max_stops=payload["max_stops"],
        layover_airports=tuple(payload["layover_airports"]),
        cabin=payload.get("cabin", ECONOMY),
    )


def progress(db: Database, tag: str) -> Progress:
    rows = db.query("SELECT state, COUNT(*) AS n FROM job WHERE tag = ? GROUP BY state", (tag,))
    counts = {row["state"]: row["n"] for row in rows}
    finished = counts.get("done", 0) + counts.get("failed", 0)
    return Progress(queued=counts.get("queued", 0), finished=finished)


def enqueue_neighbors(db: Database, deal: Deal, max_stops: int) -> int:
    depart = date.fromisoformat(deal.depart_date)
    nights = deal.trip.nights
    date_pairs = [
        date_pair(depart + timedelta(days=offset), nights) for offset in NEIGHBOR_DAY_OFFSETS
    ]
    if nights is not None:
        date_pairs += [
            date_pair(depart, nights + offset)
            for offset in NEIGHBOR_DAY_OFFSETS
            if nights + offset > 0
        ]
    route = (deal.origin, deal.destination)
    return _enqueue_sweep(db, route, date_pairs, max_stops, NEIGHBOR_PRIORITY)


def enqueue_route_sweep(db: Database, settings: Settings, origin: str, destination: str) -> int:
    first = days_from_today(settings.get("trip.min_lead_days") + SWEEP_EXTRA_LEAD_DAYS)
    horizon_days = settings.get("trip.horizon_days") - settings.get("trip.min_lead_days")
    departures = [
        first + timedelta(days=offset) for offset in range(0, horizon_days, SWEEP_STEP_DAYS)
    ]
    lengths = sweep_lengths(settings)
    date_pairs = [date_pair(depart, None) for depart in departures]
    date_pairs += [date_pair(depart, nights) for depart in departures for nights in lengths]
    max_stops = settings.get("trip.max_stops")
    return _enqueue_sweep(db, (origin, destination), date_pairs, max_stops, SWEEP_PRIORITY)


def enqueue_audit(db: Database, fare: AuditedFare, max_stops: int) -> None:
    request = _single_route_request(fare.trip, max_stops)
    payload = asdict(request) | {"audited": {"source": fare.source, "price": fare.price}}
    tag = AUDIT_TAG_PREFIX + fare.source
    job = NewJob(SEARCH, json.dumps(payload), AUDIT_PRIORITY, tag, now())
    db.execute(ENQUEUE, named(job))


def queued_audits(db: Database) -> int:
    return db.scalar(
        "SELECT COUNT(*) FROM job WHERE state = 'queued' AND tag LIKE ?",
        (AUDIT_TAG_PREFIX + "%",),
    )


def enqueue_fare_check(db: Database, trip: Trip, max_stops: int) -> int:
    """A search the user asked for on one stored fare. Returns how many were queued."""
    tag = f"check:{trip.origin}-{trip.destination}"
    if is_queued(db, tag):
        return 0
    enqueue_search(db, _single_route_request(trip, max_stops), REQUESTED_PRIORITY, tag)
    return 1


def enqueue_confirmations(db: Database, quotes: list[Quote], max_stops: int, tag: str) -> None:
    """Live searches of the cheapest trips an area search found, up to a limit per tag."""
    trips = dict.fromkeys(quote.trip for quote in sorted(quotes, key=attrgetter("price")))
    wanted = [_single_route_request(trip, max_stops) for trip in trips][:CONFIRMED_PER_AREA]
    queued = {
        search_request_from(json.loads(row["payload"]))
        for row in db.query("SELECT payload FROM job WHERE tag = ? AND kind = ?", (tag, SEARCH))
    }
    confirmed = db.scalar(
        "SELECT COUNT(*) FROM job WHERE tag = ? AND priority = ?", (tag, CONFIRM_PRIORITY)
    )
    new = [request for request in wanted if request not in queued]
    enqueue_searches(db, new[: CONFIRMED_PER_SEARCH - confirmed], CONFIRM_PRIORITY, tag)


def enqueue_match_check(db: Database, trip: Trip, max_stops: int) -> int:
    """A live search for a cached fare that a watch rule wants, at most twice a day per trip."""
    dates = f"{trip.depart_date}/{trip.return_date}"
    tag = f"{MATCH_TAG_PREFIX}{trip.origin}-{trip.destination}:{dates}"
    if was_queued_since(db, tag, now() - MATCH_CHECK_HOLDS_S):
        return 0
    enqueue_search(db, _single_route_request(trip, max_stops), MATCH_PRIORITY, tag)
    return 1


def enqueue_tip_check(db: Database, tip: "Tip", origins: list[str], max_stops: int) -> None:
    """Prices a published deal's destination across the horizon, on a different weekday each."""
    first_day = today()
    stays = itertools.cycle(TIP_CHECK_NIGHTS)
    date_pairs = [
        date_pair(first_day + timedelta(weeks=weeks, days=weekday_shift), nights)
        for weekday_shift, (weeks, nights) in enumerate(zip(TIP_CHECK_WEEKS, stays, strict=False))
    ]
    requests = [
        SearchRequest(tuple(origins), tip.destinations, depart_date, return_date, max_stops)
        for depart_date, return_date in date_pairs
    ]
    priority = TIP_PRIORITY if tip.worth_an_alert else ELSEWHERE_TIP_PRIORITY
    enqueue_searches(db, requests, priority, f"tip:{tip.id}")


def enqueue_collapse_check(db: Database, hit_id: int, quote: Quote, max_stops: int) -> None:
    """Live searches of a sentinel collapse: the same day one way, and round trips.

    The round trip that collapsed is searched, or two usual lengths when a one-way did.
    """
    depart = date.fromisoformat(quote.depart_date)
    stays = (None, quote.trip.nights) if quote.return_date else COLLAPSE_CHECK_NIGHTS
    date_pairs = [date_pair(depart, nights) for nights in stays]
    requests = [
        SearchRequest(
            origins=(quote.origin,),
            destinations=(quote.destination,),
            depart_date=depart_date,
            return_date=return_date,
            max_stops=max_stops,
            cabin=quote.cabin,
        )
        for depart_date, return_date in date_pairs
    ]
    enqueue_searches(db, requests, TIP_PRIORITY, f"sentinel:{hit_id}")


def enqueue_sale_siblings(db: Database, deal: Deal, routes: list[Route], max_stops: int) -> None:
    """Airline sales span routes, so a deal's dates are searched on its sibling routes."""
    requests = [
        SearchRequest((origin,), (destination,), deal.depart_date, deal.return_date, max_stops)
        for origin, destination in routes
    ]
    enqueue_searches(db, requests, SALE_PRIORITY, f"sale:{deal.id}")


def enqueue_one_way_match(db: Database, round_trip: Trip, max_stops: int) -> None:
    """Prices the one-way on a round trip's outbound date, once per route and date."""
    tag = f"throwaway:{round_trip.origin}-{round_trip.destination}:{round_trip.depart_date}"
    was_queued_before = db.scalar("SELECT 1 FROM job WHERE tag = ?", (tag,))
    if was_queued_before:
        return
    request = _single_route_request(round_trip.outbound, max_stops)
    enqueue_search(db, request, ONE_WAY_MATCH_PRIORITY, tag)


def enqueue_round_trip_follow_up(
    db: Database, settings: Settings, origin: str, destination: str, depart_date: str
) -> None:
    """Prices a round trip on a route whose one-way fare looked cheap in Explore."""
    back = date.fromisoformat(depart_date) + timedelta(days=sample_nights(settings))
    request = SearchRequest(
        (origin,), (destination,), depart_date, back.isoformat(), settings.get("trip.max_stops")
    )
    enqueue_search(db, request, FOLLOW_UP_PRIORITY, f"{FOLLOW_UP_TAG_PREFIX}{origin}-{destination}")


def queued_follow_ups(db: Database) -> int:
    return db.scalar(
        "SELECT COUNT(*) FROM job WHERE state = 'queued' AND tag LIKE ?",
        (FOLLOW_UP_TAG_PREFIX + "%",),
    )


def sweep_tag(origin: str, destination: str) -> str:
    return f"sweep:{origin}-{destination}"


def _single_route_request(trip: Trip, max_stops: int) -> SearchRequest:
    """An economy search of the trip's route and dates, whatever cabin the trip names."""
    return SearchRequest(
        (trip.origin,), (trip.destination,), trip.depart_date, trip.return_date, max_stops
    )


def _audited(request: SearchRequest, payload: Payload) -> AuditedFare | None:
    """The stored price an audit search is to be compared with, when the job is an audit."""
    stored = payload.get("audited")
    if stored is None:
        return None
    trip = Trip(
        request.origins[0], request.destinations[0], request.depart_date, request.return_date
    )
    return AuditedFare(stored["source"], stored["price"], trip)


def _enqueue_sweep(
    db: Database,
    route: Route,
    date_pairs: list[tuple[str, str]],
    max_stops: int,
    priority: float,
) -> int:
    """Queues one search of the route per date pair that is still ahead."""
    origin, destination = route
    earliest = today().isoformat()
    future_pairs = [pair for pair in date_pairs if pair[0] > earliest]
    requests = [
        SearchRequest((origin,), (destination,), depart_date, return_date, max_stops)
        for depart_date, return_date in future_pairs
    ]
    enqueue_searches(db, requests, priority, sweep_tag(origin, destination))
    return len(future_pairs)
