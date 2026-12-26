"""Expected price per route: route history shrunk toward a distance prior.

Prices are compared with the carry-on fee of their airline included. A fare from one home airport
is scored against the lowest expectation among the home airports whose own prices are known.
"""

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from itertools import chain
from statistics import median
from typing import NamedTuple

import numpy as np

from flighty.analysis.insight import PriceRange, Route, typical_ranges
from flighty.analysis.season import Seasons
from flighty.bags import CARRY_ON_FEE_SQL, price_with_bag
from flighty.clock import SECONDS_PER_DAY, now
from flighty.db import Database, named, upsert_into, value_rows
from flighty.db.rows import Fare, FittedPrior, RouteStat
from flighty.geo import AirportIndex, log_km
from flighty.geo.groups import enabled_airports
from flighty.providers import HORIZON_SOURCE, Quote
from flighty.trip import KIND_SQL, ONE_WAY, ROUND_TRIP

HISTORY_DAYS = 120
SHRINKAGE_OBSERVATIONS = 6
MAD_TO_SIGMA = 1.4826
MIN_SIGMA = 0.15
MIN_ROUTES_FOR_REFIT = 30
MIN_OBSERVATIONS_PER_ROUTE = 3
FALLBACK_KM = 3000.0
INSIGHT_HISTORY_CREDIT = 8
HOME_AIRPORTS_FRESH_S = 60
ROUTE_KEY = ("origin", "destination", "kind")
STORE_ROUTE_STAT = upsert_into(RouteStat.TABLE, RouteStat.column_names(), key=ROUTE_KEY)
STORE_PRIOR = upsert_into(FittedPrior.TABLE, FittedPrior.column_names(), key=("kind",))


class SeenPrice(NamedTuple):
    depart_date: str
    price: float
    with_bag: float


@dataclass(frozen=True)
class DistancePrior:
    intercept: float
    slope: float
    sigma: float

    def log_price(self, km: float) -> float:
        return self.intercept + self.slope * log_km(km)


DEFAULT_PRIORS = {
    ONE_WAY: DistancePrior(intercept=0.25, slope=0.64, sigma=0.45),
    ROUND_TRIP: DistancePrior(intercept=0.78, slope=0.64, sigma=0.45),
}


@dataclass(frozen=True)
class Score:
    expected: float
    z: float
    history: int


class Expectation(NamedTuple):
    """What a route is expected to cost, as a log price with its spread and history size."""

    mean: float
    sigma: float
    history: int

    @property
    def is_known(self) -> bool:
        """False when the route has too few prices and rests on its distance."""
        return self.history >= MIN_OBSERVATIONS_PER_ROUTE

    def in_month(self, offset: float) -> "Expectation":
        return self._replace(mean=self.mean + offset)

    def score(self, price: float) -> Score:
        z = (math.log(price) - self.mean) / self.sigma
        return Score(expected=math.exp(self.mean), z=z, history=self.history)


class Scorer:
    def __init__(self, db: Database, index: AirportIndex) -> None:
        self._db = db
        self._index = index
        self._priors = dict(DEFAULT_PRIORS)
        self._home: tuple[str, ...] = ()
        self._home_read_at = 0
        self.reload_priors()

    def reload_priors(self) -> None:
        self.seasons = Seasons(self._db, self._index)
        fitted = self._db.select(FittedPrior, f"SELECT {FittedPrior.columns()} FROM distance_prior")
        for prior in fitted:
            self._priors[prior.kind] = DistancePrior(prior.intercept, prior.slope, prior.sigma)

    def score(self, origin: str, destination: str, kind: str, price: float) -> Score:
        route = (origin, destination, kind)
        return self.expectations([route])[route].score(price)

    def score_quotes(self, quotes: Sequence[Quote | Fare]) -> list[Score]:
        """Each quote against the typical price of its route in its month of departure."""
        expectations = self.expectations({quote.route for quote in quotes})
        return [
            expectations[quote.route]
            .in_month(self.seasons.offset(quote.route, quote.depart_date))
            .score(price_with_bag(quote))
            for quote in quotes
        ]

    def prior_price(self, origin: str, destination: str, kind: str) -> float:
        km = self._index.distance_km(origin, destination) or FALLBACK_KM
        return math.exp(self._priors[kind].log_price(km))

    def expected_price(self, origin: str, destination: str, kind: str) -> float:
        route = (origin, destination, kind)
        return math.exp(self.expectations([route])[route].mean)

    def expectations(self, routes: Collection[Route]) -> dict[Route, Expectation]:
        """Each route's own spread, centred on the cheapest home airport's typical price."""
        home = self._home_airports()
        from_home = {route: _same_trip_from(home, route) for route in routes if route[0] in home}
        alternatives = {route for same_trip in from_home.values() for route in same_trip}
        own = self._own_expectations({*routes, *alternatives})
        return {route: _centred_on_cheapest(own, route, from_home.get(route)) for route in routes}

    def _home_airports(self) -> tuple[str, ...]:
        if now() - self._home_read_at > HOME_AIRPORTS_FRESH_S:
            self._home = tuple(enabled_airports(self._db, self._index, "origin"))
            self._home_read_at = now()
        return self._home

    def _own_expectations(self, routes: Collection[Route]) -> dict[Route, Expectation]:
        stats = route_stats(self._db, routes)
        ranges = typical_ranges(self._db, routes)
        return {
            route: _shrunk_toward(self._prior(route, ranges.get(route)), stats.get(route))
            for route in routes
        }

    def _prior(self, route: Route, google_range: PriceRange | None) -> Expectation:
        """Google's typical range when known, which also counts as route history."""
        origin, destination, kind = route
        if google_range is None:
            km = self._index.distance_km(origin, destination) or FALLBACK_KM
            return Expectation(self._priors[kind].log_price(km), self._priors[kind].sigma, 0)
        log_low, log_high = math.log(google_range[0]), math.log(google_range[1])
        sigma = max((log_high - log_low) / 2, MIN_SIGMA)
        return Expectation((log_low + log_high) / 2, sigma, INSIGHT_HISTORY_CREDIT)


def route_stats(db: Database, routes: Collection[Route]) -> dict[Route, RouteStat]:
    """The stored statistics of the routes that have any, read in one query."""
    if not routes:
        return {}
    stats = db.select(
        RouteStat,
        f"SELECT {RouteStat.columns()} FROM route_stat "
        f"WHERE (origin, destination, kind) IN (VALUES {value_rows(routes)})",
        tuple(chain.from_iterable(routes)),
    )
    return {(stat.origin, stat.destination, stat.kind): stat for stat in stats}


def refresh_route_stats(db: Database, routes: Collection[Route], seasons: Seasons) -> None:
    """Recomputes the statistics of the routes from their recent observations, in one read."""
    updated_at = now()
    refreshed = [
        _route_stat(route, prices, seasons, updated_at)
        for route, prices in _recent_prices(db, set(routes)).items()
    ]
    db.executemany(STORE_ROUTE_STAT, [named(stat) for stat in refreshed])


def refit_distance_priors(db: Database, index: AirportIndex) -> dict[str, int]:
    fitted = {}
    for kind in DEFAULT_PRIORS:
        points = _route_points(db, index, kind)
        if len(points) < MIN_ROUTES_FOR_REFIT:
            continue
        prior = _fit_prior(points)
        fit = FittedPrior(kind, prior.intercept, prior.slope, prior.sigma, len(points), now())
        db.execute(STORE_PRIOR, named(fit))
        fitted[kind] = len(points)
    return fitted


def _same_trip_from(home: tuple[str, ...], route: Route) -> list[Route]:
    """The route's destination and kind from every home airport other than the destination."""
    _, destination, kind = route
    return [(origin, destination, kind) for origin in home if origin != destination]


def _centred_on_cheapest(
    own: dict[Route, Expectation], route: Route, same_trip_from_home: list[Route] | None
) -> Expectation:
    if same_trip_from_home is None:
        return own[route]
    known = [own[same_trip] for same_trip in same_trip_from_home if own[same_trip].is_known]
    cheapest_mean = min((expectation.mean for expectation in known), default=own[route].mean)
    return own[route]._replace(mean=cheapest_mean)


def _recent_prices(db: Database, routes: Collection[Route]) -> dict[Route, list[SeenPrice]]:
    """The lowest price per trip and day, so a trip watched closely does not outweigh the rest.

    The cheapest dates of a horizon sweep are left out, since they would lower every median.
    """
    if not routes:
        return {}
    since = now() - HISTORY_DAYS * SECONDS_PER_DAY
    rows = db.query(
        f"WITH wanted(origin, destination, kind) AS (VALUES {value_rows(routes)}) "
        "SELECT wanted.origin, wanted.destination, wanted.kind, observation.depart_date, "
        f"MIN(observation.price), MIN(observation.price + {CARRY_ON_FEE_SQL}) "
        "FROM wanted JOIN observation ON observation.origin = wanted.origin "
        "AND observation.destination = wanted.destination AND observation.seen_at >= ? "
        f"WHERE {KIND_SQL} = wanted.kind AND observation.source != ? "
        "GROUP BY wanted.origin, wanted.destination, wanted.kind, observation.depart_date, "
        "observation.return_date, observation.seen_at / ?",
        (*chain.from_iterable(routes), since, HORIZON_SOURCE, SECONDS_PER_DAY),
    )
    prices: dict[Route, list[SeenPrice]] = {}
    for origin, destination, kind, *seen in rows:
        prices.setdefault((origin, destination, kind), []).append(SeenPrice(*seen))
    return prices


def _route_stat(
    route: Route, prices: list[SeenPrice], seasons: Seasons, updated_at: int
) -> RouteStat:
    """The medians without and with a bag, and the spread once the season is taken out."""
    origin, destination, kind = route
    without_season = [
        math.log(seen.with_bag) - seasons.offset(route, seen.depart_date) for seen in prices
    ]
    center = median(without_season)
    return RouteStat(
        origin=origin,
        destination=destination,
        kind=kind,
        n=len(prices),
        median_log=median(math.log(seen.price) for seen in prices),
        bag_median_log=median(math.log(seen.with_bag) for seen in prices),
        mad_log=median(abs(log_price - center) for log_price in without_season),
        min_price=min(seen.price for seen in prices),
        updated_at=updated_at,
    )


def _shrunk_toward(prior: Expectation, stat: RouteStat | None) -> Expectation:
    """The route's own median and spread, weighted by how many observations stand behind them."""
    if stat is None or stat.bag_median_log is None:
        return prior
    weight = stat.n / (stat.n + SHRINKAGE_OBSERVATIONS)
    mean = weight * stat.bag_median_log + (1 - weight) * prior.mean
    route_sigma = MAD_TO_SIGMA * stat.mad_log
    sigma = weight * route_sigma + (1 - weight) * prior.sigma
    return Expectation(mean, max(sigma, MIN_SIGMA), max(stat.n, prior.history))


def _route_points(db: Database, index: AirportIndex, kind: str) -> list[tuple[float, float]]:
    rows = db.query(
        "SELECT origin, destination, bag_median_log FROM route_stat "
        "WHERE kind = ? AND n >= ? AND bag_median_log IS NOT NULL",
        (kind, MIN_OBSERVATIONS_PER_ROUTE),
    )
    points = []
    for row in rows:
        km = index.distance_km(row["origin"], row["destination"])
        if km:
            points.append((log_km(km), row["bag_median_log"]))
    return points


def _fit_prior(points: list[tuple[float, float]]) -> DistancePrior:
    log_distance, log_price = np.array(points).T
    slope, intercept = np.polyfit(log_distance, log_price, 1)
    residuals = log_price - (intercept + slope * log_distance)
    sigma = max(float(np.std(residuals)), 2 * MIN_SIGMA)
    return DistancePrior(float(intercept), float(slope), sigma)
