from flighty.analysis import baseline
from flighty.analysis.baseline import refresh_route_stats, route_stats
from flighty.api import route_detail
from flighty.clock import SECONDS_PER_DAY, now
from flighty.providers import Quote
from flighty.scan import sentinel
from flighty.scan.maintenance import OBSERVATION_RETENTION_DAYS, Maintenance

ROUTE = ("SAN", "NRT", "ow")
SWEPT_ROUTES = (("LAX", "NRT", "economy"), ("LAX", "NRT", "business"), ("LAX", "CDG", "economy"))
SWEEPS_STORED = sentinel.HISTORY_USED + 12


def observe(app, days_ago: float, price: float) -> None:
    app.db.execute(
        "INSERT INTO observation(seen_at, source, origin, destination, depart_date, price) "
        "VALUES (?, 'google', 'SAN', 'NRT', '2099-03-01', ?)",
        (now() - int(days_ago * SECONDS_PER_DAY), price),
    )


def observed_prices(app) -> list[float]:
    rows = app.db.query("SELECT price FROM observation ORDER BY price")
    return [row["price"] for row in rows]


def sweep_price(route: tuple[str, str, str], sweep: int) -> dict:
    origin, destination, cabin = route
    return {
        "origin": origin,
        "destination": destination,
        "cabin": cabin,
        "seen_at": sweep,
        "source": "google",
        "depart_date": "2099-03-01",
        "return_date": "",
        "price": float(sweep),
    }


def store_sweeps(app) -> None:
    prices = [sweep_price(route, sweep) for route in SWEPT_ROUTES for sweep in range(SWEEPS_STORED)]
    app.db.executemany(sentinel.STORE_PRICE, prices)


def sweep_moments(app, route: tuple[str, str, str]) -> list[int]:
    rows = app.db.query(
        "SELECT seen_at FROM sentinel_price WHERE origin = ? AND destination = ? AND cabin = ? "
        "ORDER BY seen_at",
        route,
    )
    return [row["seen_at"] for row in rows]


def collapse_to(price: float) -> Quote:
    return Quote("LAX", "NRT", "2099-03-01", "", price, 0, "NH", 700, "", "google")


def test_observations_past_the_retention_are_dropped_and_newer_ones_kept(app):
    observe(app, days_ago=OBSERVATION_RETENTION_DAYS + 1, price=100.0)
    observe(app, days_ago=OBSERVATION_RETENTION_DAYS - 1, price=200.0)
    observe(app, days_ago=0, price=300.0)
    Maintenance(app).prune_price_history()
    assert observed_prices(app) == [200.0, 300.0]


def test_retention_covers_every_reader_of_old_observations():
    assert OBSERVATION_RETENTION_DAYS >= baseline.HISTORY_DAYS
    assert OBSERVATION_RETENTION_DAYS >= route_detail.HISTORY_DAYS
    assert OBSERVATION_RETENTION_DAYS >= 365


def test_pruning_leaves_the_route_statistics_as_they_were(app):
    for days_ago in range(0, 2 * OBSERVATION_RETENTION_DAYS, 20):
        observe(app, days_ago, price=400.0 + days_ago)
    refresh_route_stats(app.db, [ROUTE], app.scorer.seasons)
    before = route_stats(app.db, [ROUTE])[ROUTE]
    Maintenance(app).prune_price_history()
    refresh_route_stats(app.db, [ROUTE], app.scorer.seasons)
    after = route_stats(app.db, [ROUTE])[ROUTE]
    assert (after.n, after.median_log, after.mad_log, after.min_price) == (
        before.n,
        before.median_log,
        before.mad_log,
        before.min_price,
    )


def test_each_swept_route_keeps_the_newest_prices_a_collapse_is_judged_against(app):
    store_sweeps(app)
    Maintenance(app).prune_price_history()
    newest = list(range(SWEEPS_STORED - sentinel.HISTORY_USED, SWEEPS_STORED))
    for route in SWEPT_ROUTES:
        assert sweep_moments(app, route) == newest


def test_a_collapse_is_judged_the_same_after_pruning(app):
    store_sweeps(app)
    half_the_usual = collapse_to(float(SWEEPS_STORED) / 4)
    before = sentinel.judge_sweep(app, [half_the_usual])
    Maintenance(app).prune_price_history()
    after = sentinel.judge_sweep(app, [half_the_usual])
    assert [collapse.usual for collapse in after] == [collapse.usual for collapse in before]
    assert len(after) == 1


def test_a_route_with_little_history_loses_nothing(app):
    app.db.execute(
        "INSERT INTO sentinel_price(origin, destination, cabin, seen_at, depart_date, price) "
        "VALUES ('SAN', 'SEA', 'economy', 1, '2099-03-01', 90.0)"
    )
    Maintenance(app).prune_price_history()
    assert sweep_moments(app, ("SAN", "SEA", "economy")) == [1]
