import math

from flighty.clock import now
from flighty.geo.groups import seed_default_groups

TOKYO_FROM_LAX_USD = 800.0
TOKYO_FROM_SAN_USD = 1500.0


def remember_typical_price(app, origin: str, price: float) -> None:
    app.db.execute(
        "INSERT OR REPLACE INTO route_stat VALUES (?1, 'NRT', 'rt', 200, ?2, ?2, 0.1, ?3, ?4)",
        (origin, math.log(price), price, now()),
    )


def test_a_fare_is_scored_against_the_cheapest_home_airport(app):
    seed_default_groups(app.db)
    remember_typical_price(app, "LAX", TOKYO_FROM_LAX_USD)
    remember_typical_price(app, "SAN", TOKYO_FROM_SAN_USD)
    from_san = app.scorer.score("SAN", "NRT", "rt", 918.0)
    from_lax = app.scorer.score("LAX", "NRT", "rt", 918.0)
    assert from_san.expected < 900
    assert from_san.z > 0
    assert math.isclose(from_san.expected, from_lax.expected)


def test_the_spread_stays_that_of_the_fare_s_own_route(app):
    seed_default_groups(app.db)
    remember_typical_price(app, "LAX", TOKYO_FROM_LAX_USD)
    app.db.execute(
        "INSERT INTO route_stat VALUES ('SAN', 'NRT', 'rt', 200, ?1, ?1, 0.4, ?2, ?3)",
        (math.log(TOKYO_FROM_SAN_USD), TOKYO_FROM_SAN_USD, now()),
    )
    steady = app.scorer.score("LAX", "NRT", "rt", 400.0)
    volatile = app.scorer.score("SAN", "NRT", "rt", 400.0)
    assert math.isclose(steady.expected, volatile.expected)
    assert steady.z < volatile.z < 0


def test_a_home_airport_without_prices_of_its_own_does_not_set_the_typical_price(app):
    seed_default_groups(app.db)
    remember_typical_price(app, "SAN", TOKYO_FROM_SAN_USD)
    from_san = app.scorer.score("SAN", "NRT", "rt", 918.0)
    from_lax = app.scorer.score("LAX", "NRT", "rt", 918.0)
    assert from_san.expected > 1400
    assert math.isclose(from_lax.expected, from_san.expected)


def test_an_airport_outside_the_home_groups_is_scored_on_its_own_route(app):
    seed_default_groups(app.db)
    remember_typical_price(app, "LAX", TOKYO_FROM_LAX_USD)
    remember_typical_price(app, "SEA", TOKYO_FROM_SAN_USD)
    from_seattle = app.scorer.score("SEA", "NRT", "rt", 918.0)
    assert from_seattle.expected > 1400
