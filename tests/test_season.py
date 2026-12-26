import math

import pytest

from flighty.analysis.baseline import refresh_route_stats
from flighty.analysis.season import HIGHEST_OFFSET, LOWEST_OFFSET, Seasons, refit_month_offsets
from flighty.api.seasons import season_board
from flighty.clock import now
from flighty.providers import Quote
from stored import store_row

TOKYO, OSAKA, PARIS = ("SAN", "NRT", "ow"), ("SAN", "KIX", "ow"), ("SAN", "CDG", "ow")
WINTER, SUMMER = "2099-01-15", "2099-07-15"
TRIPS_PER_MONTH = 12


def observe(app, destination: str, month: str, price: float, source: str = "google") -> None:
    app.db.executemany(
        "INSERT INTO observation(seen_at, source, origin, destination, depart_date, price) "
        "VALUES (?, ?, 'SAN', ?, ?, ?)",
        [
            (now(), source, destination, f"2099-{month}-{day:02d}", price)
            for day in range(1, TRIPS_PER_MONTH + 1)
        ],
    )


def fit(app) -> Seasons:
    refresh_route_stats(app.db, [TOKYO, OSAKA, PARIS], app.scorer.seasons)
    refit_month_offsets(app.db, app.index)
    return Seasons(app.db, app.index)


def test_a_month_is_as_dear_as_its_prices_are_against_the_whole_year(app):
    for month, price in (("01", 540.0), ("04", 600.0), ("07", 900.0)):
        observe(app, "NRT", month, price)
    seasons = fit(app)
    assert seasons.offset(TOKYO, WINTER) == pytest.approx(math.log(540 / 600), abs=0.03)
    assert seasons.offset(TOKYO, SUMMER) == pytest.approx(math.log(900 / 600), abs=0.06)
    assert seasons.offset(TOKYO, "2099-10-01") == 0.0


def test_a_destination_without_prices_follows_its_country(app):
    observe(app, "NRT", "04", 600.0)
    observe(app, "NRT", "07", 900.0)
    seasons = fit(app)
    assert seasons.offset(OSAKA, SUMMER) > 0.1
    assert seasons.offset(PARIS, SUMMER) == 0.0


def test_a_sale_of_a_whole_month_lowers_the_typical_price_only_a_little(app):
    for month, price in (("01", 200.0), ("04", 600.0), ("07", 6000.0)):
        observe(app, "NRT", month, price)
    seasons = fit(app)
    assert seasons.offset(TOKYO, WINTER) == LOWEST_OFFSET
    assert seasons.offset(TOKYO, SUMMER) == HIGHEST_OFFSET


def test_the_cheapest_dates_of_a_horizon_teach_nothing_about_a_month(app):
    observe(app, "NRT", "04", 600.0)
    observe(app, "NRT", "10", 60.0, source="kiwi")
    assert fit(app).offset(TOKYO, "2099-10-01") == 0.0


def test_a_thin_route_teaches_nothing(app):
    app.db.execute(
        "INSERT INTO observation(seen_at, source, origin, destination, depart_date, price) "
        "VALUES (?, 'google', 'SAN', 'NRT', ?, 400.0)",
        (now(), WINTER),
    )
    assert fit(app).offset(TOKYO, WINTER) == 0.0


def test_the_same_price_is_a_bargain_in_july_and_ordinary_in_january(app):
    observe(app, "NRT", "01", 480.0)
    observe(app, "NRT", "04", 650.0)
    observe(app, "NRT", "07", 900.0)
    fit(app)
    app.scorer.reload_priors()
    refresh_route_stats(app.db, [TOKYO], app.scorer.seasons)
    quotes = [
        Quote("SAN", "NRT", day, "", 480.0, 0, "NH", 700, "", "google") for day in (WINTER, SUMMER)
    ]
    january, july = app.scorer.score_quotes(quotes)
    assert january.z > -1
    assert july.z < -2
    assert july.expected > january.expected


def test_each_group_shows_how_dear_its_months_are(app):
    store_row(app, "watch_group", name="Japan", role="destination", spec="NRT, KIX")
    store_row(app, "watch_group", name="France", role="destination", spec="CDG")
    for month, price in (("01", 300.0), ("04", 600.0), ("07", 900.0)):
        observe(app, "NRT", month, price)
    fit(app)
    (japan,) = season_board(app, "ow")
    changes = {month.month: month.change for month in japan.months}
    assert japan.group == "Japan"
    assert changes["01"] == pytest.approx(-0.5, abs=0.05)
    assert changes["07"] == pytest.approx(0.5, abs=0.05)
    assert changes["10"] is None
    assert season_board(app, "rt") == []
