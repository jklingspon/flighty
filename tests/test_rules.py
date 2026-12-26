from dataclasses import replace

import pytest

from flighty.alerts.rules import load_rules, new_matches, unconfirmed_matches
from flighty.db import insert_into
from flighty.providers import Quote

RULE = {
    "name": "Tokyo spring",
    "origins": "LAX, SAN",
    "destinations": "Tokyo",
    "trip": "rt",
    "depart_from": "2099-03-01",
    "depart_to": "2099-05-31",
    "min_nights": 7,
    "max_nights": 14,
    "max_price": 700.0,
    "max_stops": 1,
}


def add_rule(app, **limits: str | int) -> None:
    rule = RULE | limits
    app.db.execute(insert_into("watch_rule", tuple(rule)), rule)


def tokyo(price: float, back: str = "2099-03-19", stops: int = 0, source: str = "google") -> Quote:
    return Quote("LAX", "NRT", "2099-03-09", back, price, stops, "ZG", 700, "", source)


def announced(app, quote: Quote) -> int:
    return len(new_matches(app.db, load_rules(app.db, app.index), [quote]))


def test_matching_trip_is_announced_once_until_it_gets_cheaper(app):
    add_rule(app)
    assert announced(app, tokyo(650.0)) == 1
    assert announced(app, tokyo(648.0)) == 0
    assert announced(app, tokyo(600.0)) == 1


def test_another_city_month_or_trip_type_is_announced_whatever_was_cheap_before(app):
    add_rule(app)
    app.db.execute("UPDATE watch_rule SET destinations = 'Japan', trip = 'any'")
    one_way = replace(tokyo(330.0), return_date="")
    osaka = replace(tokyo(540.0), destination="KIX")
    in_april = replace(tokyo(600.0), depart_date="2099-04-09", return_date="2099-04-19")
    assert [announced(app, quote) for quote in (one_way, osaka, in_april)] == [1, 1, 1]
    assert announced(app, replace(tokyo(620.0), depart_date="2099-03-10")) == 1
    assert announced(app, replace(tokyo(615.0), depart_date="2099-03-08")) == 0


def test_several_fares_of_one_search_give_one_announcement(app):
    add_rule(app)
    found = [tokyo(690.0), tokyo(650.0), tokyo(600.0)]
    (match,) = new_matches(app.db, load_rules(app.db, app.index), found)
    assert match.quote.price == 600.0


def test_trips_outside_the_rule_are_ignored(app):
    add_rule(app)
    assert announced(app, tokyo(750.0)) == 0
    assert announced(app, tokyo(650.0, back="2099-03-12")) == 0
    assert announced(app, tokyo(650.0, stops=2)) == 0
    assert announced(app, tokyo(650.0, back="")) == 0


@pytest.mark.parametrize(
    ("limits", "refused"),
    [
        ({"return_by": "2099-03-18"}, {}),
        ({"weekdays": "fri, sat"}, {}),
        ({"leave_after": "09:00"}, {"t_depart": "06:30"}),
        ({"leave_before": "20:00"}, {"t_depart": "23:50"}),
        ({"max_hours": 11}, {"duration_min": 700}),
        ({"avoid_airlines": "F9, ZG"}, {}),
        ({"with_bag": 1, "max_price": 660.0}, {}),
    ],
)
def test_a_trip_beyond_a_limit_of_the_rule_is_ignored(app, limits, refused):
    add_rule(app, **limits)
    assert announced(app, replace(tokyo(650.0), **refused)) == 0


def test_a_trip_within_every_limit_is_announced(app):
    add_rule(
        app,
        return_by="2099-03-19",
        weekdays="mon, fri",
        leave_after="09:00",
        leave_before="20:00",
        max_hours=12,
        avoid_airlines="F9",
        with_bag=1,
        max_price=720.0,
    )
    assert announced(app, replace(tokyo(650.0), t_depart="09:40")) == 1


def test_a_detail_the_source_left_out_is_no_reason_to_ignore_a_trip(app):
    add_rule(app, leave_after="09:00", max_hours=11)
    assert announced(app, replace(tokyo(650.0), duration_min=None)) == 1


def test_match_is_dropped_when_the_price_rises_above_the_ceiling(app):
    add_rule(app)
    announced(app, tokyo(650.0))
    announced(app, tokyo(900.0))
    assert app.db.scalar("SELECT COUNT(*) FROM rule_match") == 0


def test_unconfirmed_sources_are_sent_for_a_live_check(app):
    add_rule(app)
    cached = tokyo(650.0, source="travelpayouts")
    watch_rules = load_rules(app.db, app.index)
    assert new_matches(app.db, watch_rules, [cached]) == []
    assert unconfirmed_matches(watch_rules, [cached]) == [cached]
