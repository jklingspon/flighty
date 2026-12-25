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


def add_rule(app) -> None:
    app.db.execute(insert_into("watch_rule", tuple(RULE)), RULE)


def tokyo(price: float, back: str = "2099-03-19", stops: int = 0, source: str = "google") -> Quote:
    return Quote("LAX", "NRT", "2099-03-09", back, price, stops, "ZG", 700, "", source)


def announced(app, quote: Quote) -> int:
    return len(new_matches(app.db, load_rules(app.db, app.index), [quote]))


def test_matching_trip_is_announced_once_until_it_gets_cheaper(app):
    add_rule(app)
    assert announced(app, tokyo(650.0)) == 1
    assert announced(app, tokyo(648.0)) == 0
    assert announced(app, tokyo(600.0)) == 1


def test_trips_outside_the_rule_are_ignored(app):
    add_rule(app)
    assert announced(app, tokyo(750.0)) == 0
    assert announced(app, tokyo(650.0, back="2099-03-12")) == 0
    assert announced(app, tokyo(650.0, stops=2)) == 0
    assert announced(app, tokyo(650.0, back="")) == 0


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
