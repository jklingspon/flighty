"""Everything the web interface shows about one route."""

import math
from functools import partial
from operator import attrgetter

from flighty.analysis import insight
from flighty.analysis.trip_length import best_by_length
from flighty.api import schemas
from flighty.api.decoration import place, shown, ticket
from flighty.app import App
from flighty.clock import SECONDS_PER_DAY, now, today
from flighty.db.rows import Fare, RouteStat, VerdictRate
from flighty.learn.booking_window import booking_curve, drop_probability
from flighty.learn.calibration import hit_rates
from flighty.learn.model import TimingModel, load_latest
from flighty.scan import flight_log, jobs
from flighty.scan.flight_log import TrackedFlight
from flighty.trip import KIND_SQL, ONE_WAY, ROUND_TRIP

TRACKED_FLIGHTS_SHOWN = 40
HISTORY_DAYS = 120
DAILY_LOWS = (
    "SELECT date(seen_at, 'unixepoch', 'localtime') AS day, "
    f"{KIND_SQL} AS kind, "
    "MIN(price) AS low, AVG(price) AS mean, COUNT(*) AS n FROM observation "
    "WHERE origin = ? AND destination = ? AND seen_at >= ? GROUP BY day, kind ORDER BY day"
)


def route_detail(app: App, origin: str, destination: str) -> schemas.RouteData:
    fares = _fares(app, origin, destination)
    round_trips = [fare for fare in fares if fare.return_date]
    one_ways = [fare for fare in fares if not fare.return_date]
    stats = _stats(app, origin, destination)
    cheapest_by_kind = {ROUND_TRIP: _cheapest(round_trips), ONE_WAY: _cheapest(one_ways)}
    return schemas.RouteData(
        origin=place(app, origin),
        destination=place(app, destination),
        distance_km=app.index.distance_km(origin, destination),
        stats={stat.kind: _kind_stats(app, stat) for stat in stats},
        round_trips=[_listed(app, fare) for fare in round_trips],
        one_ways=[_listed(app, fare) for fare in one_ways],
        lengths=best_by_length(round_trips),
        history=_history(app, origin, destination),
        timing=_timing(app, stats, cheapest_by_kind),
        trip_history=_trip_history(app, round_trips or one_ways),
        flights=_tracked_flights(app, origin, destination),
        sweep=jobs.progress(app.db, jobs.sweep_tag(origin, destination)),
    )


def _fares(app: App, origin: str, destination: str) -> list[Fare]:
    return app.db.select(
        Fare,
        f"SELECT {Fare.columns()} FROM fare "
        "WHERE origin = ? AND destination = ? AND state != 'expired' "
        "AND depart_date >= ? ORDER BY depart_date, return_date",
        (origin, destination, today().isoformat()),
    )


def _listed(app: App, fare: Fare) -> schemas.StoredFare:
    return shown(schemas.StoredFare, fare, ticket(app, fare.trip, fare.carrier, fare.link))


def _cheapest(fares: list[Fare]) -> Fare | None:
    return min(fares, key=attrgetter("price"), default=None)


def _stats(app: App, origin: str, destination: str) -> list[RouteStat]:
    return app.db.select(
        RouteStat,
        f"SELECT {RouteStat.columns()} FROM route_stat WHERE origin = ? AND destination = ?",
        (origin, destination),
    )


def _kind_stats(app: App, stat: RouteStat) -> schemas.RouteStat:
    route = (stat.origin, stat.destination, stat.kind)
    return schemas.RouteStat(
        n=stat.n,
        median=math.exp(stat.median_log),
        min_price=stat.min_price,
        expected=app.scorer.expected_price(*route),
        google_range=insight.typical_range(app.db, *route),
    )


def _history(app: App, origin: str, destination: str) -> list[schemas.HistoryDay]:
    since = now() - HISTORY_DAYS * SECONDS_PER_DAY
    return app.db.select(schemas.HistoryDay, DAILY_LOWS, (origin, destination, since))


def _timing(
    app: App, stats: list[RouteStat], cheapest_by_kind: dict[str, Fare | None]
) -> schemas.RouteTiming:
    """The booking curve and the buy or wait signal of the cheapest fare of each kind."""
    model = load_latest(app)
    if model is None:
        return schemas.RouteTiming(available=False)
    levels = {stat.kind: stat.median_log for stat in stats}
    judge = partial(_fare_timing, app, model, hit_rates(app.db, model.run_id))
    judged = {
        kind: judge(fare, levels[kind])
        for kind, fare in cheapest_by_kind.items()
        if fare is not None and kind in levels
    }
    return schemas.RouteTiming(available=True, **judged)


def _fare_timing(
    app: App, model: TimingModel, rates: dict[str, VerdictRate], fare: Fare, level: float
) -> schemas.Timing:
    return schemas.Timing(
        fare=_listed(app, fare),
        curve=booking_curve(app, model, fare, level),
        signal=drop_probability(app, model, fare, level, rates),
    )


def _trip_history(app: App, fares: list[Fare]) -> schemas.TripHistory | None:
    """Google's 60-day history of the cheapest stored trip that has one."""
    if not fares:
        return None
    histories = insight.trip_histories(app.db, fares[0].origin, fares[0].destination)
    for fare in sorted(fares, key=attrgetter("price")):
        points = histories.get((fare.depart_date, fare.return_date))
        if points:
            return schemas.TripHistory(
                fare=_listed(app, fare),
                points=[schemas.PricePoint(at=at, price=price) for at, price in points],
            )
    return None


def _tracked_flights(app: App, origin: str, destination: str) -> list[schemas.TrackedFlight]:
    flights = flight_log.route_flights(app.db, origin, destination, TRACKED_FLIGHTS_SHOWN)
    return [_tracked(app, flight) for flight in flights]


def _tracked(app: App, flight: TrackedFlight) -> schemas.TrackedFlight:
    return shown(
        schemas.TrackedFlight,
        flight,
        ticket(app, flight.trip, flight.carrier, flight.link),
        price=flight.last_price,
    )
