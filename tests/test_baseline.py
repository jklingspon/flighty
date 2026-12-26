import math
from itertools import permutations

from flighty.analysis import audit
from flighty.analysis.baseline import (
    DEFAULT_PRIORS,
    HISTORY_DAYS,
    MIN_ROUTES_FOR_REFIT,
    refit_distance_priors,
    refresh_route_stats,
    route_stats,
)
from flighty.clock import SECONDS_PER_DAY, now
from flighty.geo import log_km
from flighty.geo.groups import seed_default_groups
from flighty.providers import Quote
from flighty.scan.ingest import ingest_quotes

TRUE_INTERCEPT = 1.4
TRUE_SLOPE = 0.55
TOKYO_ONE_WAY = ("SAN", "NRT", "ow")
TOKYO_ROUND_TRIP = ("SAN", "NRT", "rt")


def observe(app, price: float, back: str = "", days_ago: int = 0, origin: str = "SAN") -> None:
    app.db.execute(
        "INSERT INTO observation(seen_at, source, origin, destination, depart_date, return_date, "
        "price) VALUES (?, 'google', ?, 'NRT', '2099-03-01', ?, ?)",
        (now() - days_ago * SECONDS_PER_DAY, origin, back, price),
    )


def remember_routes_on_the_true_line(app, routes: int) -> None:
    pairs = list(permutations(sorted(airport.iata for airport in app.index.all()), 2))[:routes]
    for origin, destination in pairs:
        km = app.index.distance_km(origin, destination)
        median_log = TRUE_INTERCEPT + TRUE_SLOPE * log_km(km)
        app.db.execute(
            "INSERT INTO route_stat VALUES (?1, ?2, 'ow', 20, ?3, ?3, 0.1, 100, 0)",
            (origin, destination, median_log),
        )


def test_route_statistics_are_the_median_spread_and_lowest_of_recent_prices(app):
    for days_ago, price in enumerate((400.0, 500.0, 800.0)):
        observe(app, price, days_ago=days_ago)
    refresh_route_stats(app.db, [TOKYO_ONE_WAY], app.scorer.seasons)
    stat = route_stats(app.db, [TOKYO_ONE_WAY])[TOKYO_ONE_WAY]
    assert (stat.n, stat.min_price) == (3, 400.0)
    assert math.isclose(stat.median_log, math.log(500.0))
    assert math.isclose(stat.mad_log, math.log(500.0 / 400.0))


def test_a_trip_seen_many_times_in_a_day_counts_once_at_its_lowest(app):
    for price in (400.0, 390.0, 395.0):
        observe(app, price)
    refresh_route_stats(app.db, [TOKYO_ONE_WAY], app.scorer.seasons)
    stat = route_stats(app.db, [TOKYO_ONE_WAY])[TOKYO_ONE_WAY]
    assert stat.n == 1
    assert math.isclose(stat.median_log, math.log(390.0))


def test_an_even_number_of_prices_has_the_mean_of_the_middle_two_as_median(app):
    for days_ago, price in enumerate((400.0, 500.0, 600.0, 900.0)):
        observe(app, price, days_ago=days_ago)
    refresh_route_stats(app.db, [TOKYO_ONE_WAY], app.scorer.seasons)
    stat = route_stats(app.db, [TOKYO_ONE_WAY])[TOKYO_ONE_WAY]
    assert math.isclose(stat.median_log, (math.log(500.0) + math.log(600.0)) / 2)


def test_one_ways_and_round_trips_of_a_route_are_kept_apart(app):
    observe(app, 500.0)
    observe(app, 900.0, back="2099-03-09")
    observe(app, 950.0, back="2099-03-10")
    refresh_route_stats(app.db, [TOKYO_ONE_WAY, TOKYO_ROUND_TRIP], app.scorer.seasons)
    stats = route_stats(app.db, [TOKYO_ONE_WAY, TOKYO_ROUND_TRIP])
    assert (stats[TOKYO_ONE_WAY].n, stats[TOKYO_ONE_WAY].min_price) == (1, 500.0)
    assert (stats[TOKYO_ROUND_TRIP].n, stats[TOKYO_ROUND_TRIP].min_price) == (2, 900.0)


def test_only_the_asked_routes_are_refreshed_and_old_prices_are_left_out(app):
    observe(app, 500.0)
    observe(app, 100.0, days_ago=HISTORY_DAYS + 1)
    observe(app, 450.0, origin="LAX")
    refresh_route_stats(app.db, [TOKYO_ONE_WAY], app.scorer.seasons)
    everything = route_stats(app.db, [TOKYO_ONE_WAY, ("LAX", "NRT", "ow")])
    assert list(everything) == [TOKYO_ONE_WAY]
    assert everything[TOKYO_ONE_WAY].min_price == 500.0


def test_the_cheapest_dates_of_a_horizon_do_not_lower_the_usual_price(app):
    observe(app, 500.0)
    cheapest_date = Quote("SAN", "NRT", "2099-04-01", "", 340.0, 0, "ZG", 700, "", "kiwi")
    ingest_quotes(app, [cheapest_date])
    refresh_route_stats(app.db, [TOKYO_ONE_WAY], app.scorer.seasons)
    stat = route_stats(app.db, [TOKYO_ONE_WAY])[TOKYO_ONE_WAY]
    assert (stat.n, stat.min_price) == (1, 500.0)


def test_no_routes_means_no_statistics_and_no_query_error(app):
    refresh_route_stats(app.db, [], app.scorer.seasons)
    assert route_stats(app.db, []) == {}
    assert app.scorer.expectations([]) == {}


def test_a_batch_is_scored_as_each_route_would_be_alone(app):
    seed_default_groups(app.db)
    for origin in ("SAN", "LAX"):
        for price in (700.0, 760.0, 820.0):
            observe(app, price, origin=origin)
        refresh_route_stats(app.db, [(origin, "NRT", "ow")], app.scorer.seasons)
    routes = [TOKYO_ONE_WAY, ("LAX", "NRT", "ow"), ("SEA", "CDG", "rt"), ("SAN", "KIX", "ow")]
    together = app.scorer.expectations(routes)
    for route in routes:
        assert together[route].score(500.0) == app.scorer.score(*route, 500.0)


def test_priors_are_refitted_to_the_routes_once_there_are_enough(app):
    remember_routes_on_the_true_line(app, MIN_ROUTES_FOR_REFIT)
    assert refit_distance_priors(app.db, app.index) == {"ow": MIN_ROUTES_FOR_REFIT}
    fitted = app.db.one("SELECT intercept, slope, n FROM distance_prior WHERE kind = 'ow'")
    assert math.isclose(fitted["intercept"], TRUE_INTERCEPT, abs_tol=1e-6)
    assert math.isclose(fitted["slope"], TRUE_SLOPE, abs_tol=1e-6)


def test_a_refitted_prior_changes_the_price_expected_without_history(app):
    before = app.scorer.prior_price("SEA", "CDG", "ow")
    remember_routes_on_the_true_line(app, MIN_ROUTES_FOR_REFIT)
    refit_distance_priors(app.db, app.index)
    app.scorer.reload_priors()
    km = app.index.distance_km("SEA", "CDG")
    after = app.scorer.prior_price("SEA", "CDG", "ow")
    assert math.isclose(after, math.exp(TRUE_INTERCEPT + TRUE_SLOPE * log_km(km)))
    assert not math.isclose(after, before)


def test_too_few_routes_leave_the_default_priors(app):
    remember_routes_on_the_true_line(app, MIN_ROUTES_FOR_REFIT - 1)
    assert refit_distance_priors(app.db, app.index) == {}
    assert app.db.scalar("SELECT COUNT(*) FROM distance_prior") == 0
    km = app.index.distance_km("SEA", "CDG")
    default = math.exp(DEFAULT_PRIORS["ow"].log_price(km))
    assert math.isclose(app.scorer.prior_price("SEA", "CDG", "ow"), default)


def cached_quote(day: int = 1) -> Quote:
    depart = f"2099-03-{day:02d}"
    return Quote("LAX", "CDG", depart, "", 400.0 + day, 1, "TP", 900, "", "travelpayouts")


def test_fresh_fares_of_cached_sources_are_sampled_for_an_audit(app):
    cached = [cached_quote(day) for day in range(1, 6)]
    live = Quote("LAX", "NRT", "2099-03-01", "", 700.0, 0, "NH", 700, "", "google")
    ingest_quotes(app, [*cached, live])
    sampled = audit.fares_to_audit(app.db)
    assert len(sampled) == audit.SAMPLES_PER_SLICE
    assert {fare.source for fare in sampled} == {"travelpayouts"}
    assert {fare.trip.destination for fare in sampled} == {"CDG"}


def test_stale_fares_are_not_audited(app):
    ingest_quotes(app, [cached_quote()])
    app.db.execute("UPDATE fare SET last_seen = ?", (now() - 2 * audit.FRESH_WITHIN_S,))
    assert audit.fares_to_audit(app.db) == []
