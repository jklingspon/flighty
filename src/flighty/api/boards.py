"""The lists behind the radar, throwaway, collapse, tip and recall pages."""

from dataclasses import dataclass

from flighty.analysis import recall
from flighty.api import schemas
from flighty.api.decoration import destination_place, shown, ticket
from flighty.app import App
from flighty.clock import SECONDS_PER_DAY, now, today
from flighty.db import placeholders
from flighty.db.rows import Fare, SentinelHit, StoredTip
from flighty.scan import area_sweep, sentinel
from flighty.trip import KIND_SQL, ONE_WAY, ROUND_TRIP

RECALL_ROWS_SHOWN = 40
COLLAPSES_SHOWN = 30
COLLAPSES_SHOWN_FOR_S = 7 * SECONDS_PER_DAY
NEWEST_COLLAPSES = (
    f"SELECT {SentinelHit.columns()} FROM (SELECT *, ROW_NUMBER() OVER "
    "(PARTITION BY origin, destination, cabin, depart_date, return_date ORDER BY at DESC) "
    "AS repeat FROM sentinel_hit WHERE at > ?) WHERE repeat = 1 ORDER BY at DESC LIMIT ?"
)
THROWAWAY_RATIO = 0.95
MOST_UNDERPRICED = 1
THROWAWAYS = (
    f"SELECT {Fare.columns('rt')}, ow.price AS one_way_price, "
    "MIN(rt.last_seen, ow.last_seen) AS seen_at FROM fare rt JOIN fare ow "
    "ON ow.origin = rt.origin AND ow.destination = rt.destination "
    "AND ow.depart_date = rt.depart_date AND ow.return_date = '' "
    "WHERE rt.return_date != '' AND rt.state != 'expired' AND ow.state != 'expired' "
    "AND rt.price < ow.price * ? AND rt.depart_date >= ? "
    "ORDER BY rt.price / ow.price LIMIT ?"
)


@dataclass(frozen=True)
class ThrowawayFare(Fare):
    """A round trip beside the one-way price of its outbound date, seen when the older one was."""

    one_way_price: float
    seen_at: int


def radar_board(app: App, origins: list[str], kind: str) -> list[schemas.RadarFare]:
    """The most underpriced fare to each destination. Any kind but a round trip means one way."""
    if not origins:
        return []
    fares = app.db.select(
        Fare,
        f"SELECT {Fare.columns()} FROM (SELECT {Fare.columns()}, ROW_NUMBER() OVER "
        "(PARTITION BY destination ORDER BY z) AS z_rank FROM fare "
        f"WHERE state != 'expired' AND {KIND_SQL} = ? "
        f"AND origin IN ({placeholders(origins)}) AND depart_date >= ?) "
        "WHERE z_rank = ? ORDER BY z",
        (_kind_shown(kind), *origins, today().isoformat(), MOST_UNDERPRICED),
    )
    return [_radar_fare(app, fare) for fare in fares]


def throwaway_board(app: App, limit: int) -> list[schemas.Throwaway]:
    """Round trips that cost less than the one-way on the same outbound date."""
    fares = app.db.select(ThrowawayFare, THROWAWAYS, (THROWAWAY_RATIO, today().isoformat(), limit))
    return [
        shown(
            schemas.Throwaway,
            fare,
            ticket(fare.trip, fare.carrier, fare.link),
            destination_place(app, fare.destination),
        )
        for fare in fares
    ]


def collapse_board(app: App) -> schemas.CollapseSweep:
    hits = app.db.select(
        SentinelHit, NEWEST_COLLAPSES, (now() - COLLAPSES_SHOWN_FOR_S, COLLAPSES_SHOWN)
    )
    cycle_age_s = sentinel.oldest_sweep_age_s(app.db, area_sweep.slots(app))
    return schemas.CollapseSweep(
        hits=[_collapse(app, hit) for hit in hits], cycle_age_s=cycle_age_s
    )


def tip_board(app: App, limit: int) -> list[StoredTip]:
    return app.db.select(
        StoredTip,
        f"SELECT {StoredTip.columns()} FROM tip "
        "ORDER BY (mistake AND destinations != '' AND published_at > ?) DESC, "
        "(matched != '' OR destinations != '') DESC, published_at DESC LIMIT ?",
        (now() - SECONDS_PER_DAY, limit),
    )


def recall_report(app: App) -> schemas.Recall:
    rows = recall.recall_rows(app.db)
    return schemas.Recall(
        rows=rows[:RECALL_ROWS_SHOWN],
        summary=recall.summary(rows),
        causes=recall.cause_counts(rows),
    )


def _kind_shown(kind: str) -> str:
    return ROUND_TRIP if kind == ROUND_TRIP else ONE_WAY


def _radar_fare(app: App, fare: Fare) -> schemas.RadarFare:
    return shown(
        schemas.RadarFare,
        fare,
        ticket(fare.trip, fare.carrier, fare.link),
        destination_place(app, fare.destination),
    )


def _collapse(app: App, hit: SentinelHit) -> schemas.Collapse:
    return shown(
        schemas.Collapse,
        hit,
        ticket(hit.trip),
        destination_place(app, hit.destination),
    )
