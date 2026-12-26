from flighty.analysis.traffic import busiest_first, busiest_for_one_search, main_airports_first
from stored import store_fare, store_row

EVERY_AIRPORT = ("CDG", "KIX", "LAX", "NRT", "OKD", "PDX", "SAN", "SEA")


def store_fares(app, origin: str, destination: str, count: int) -> None:
    for day in range(1, count + 1):
        store_fare(app, origin=origin, destination=destination, depart_date=f"2099-03-{day:02d}")


def list_in_explore(app, destination: str, count: int) -> None:
    for day in range(1, count + 1):
        store_row(
            app,
            "observation",
            seen_at=day,
            source="google-explore",
            origin="LAX",
            destination=destination,
            depart_date=f"2099-03-{day:02d}",
            price=500.0,
        )


def test_airports_with_more_stored_fares_come_first(app):
    store_fares(app, "LAX", "NRT", count=3)
    store_fares(app, "SAN", "NRT", count=1)
    assert busiest_first(app.db, ["SAN", "SEA", "LAX"], "origin") == ["LAX", "SAN", "SEA"]


def test_airports_with_equally_many_fares_are_in_code_order(app):
    store_fares(app, "SAN", "NRT", count=2)
    store_fares(app, "LAX", "NRT", count=2)
    assert busiest_first(app.db, ["SEA", "SAN", "PDX", "LAX"], "origin") == [
        "LAX",
        "SAN",
        "PDX",
        "SEA",
    ]


def test_fares_are_counted_on_the_side_of_the_role(app):
    store_fares(app, "SAN", "NRT", count=2)
    store_fares(app, "NRT", "KIX", count=1)
    assert busiest_first(app.db, ["SAN", "NRT"], "origin") == ["SAN", "NRT"]
    assert busiest_first(app.db, ["SAN", "NRT", "KIX"], "destination") == ["NRT", "KIX", "SAN"]


def test_one_search_takes_the_seven_busiest_airports(app):
    store_fares(app, "SEA", "NRT", count=2)
    chosen = busiest_for_one_search(app.db, EVERY_AIRPORT, "origin")
    assert chosen == ("SEA", "CDG", "KIX", "LAX", "NRT", "OKD", "PDX")


def test_no_airports_give_an_empty_search_side(app):
    assert busiest_for_one_search(app.db, [], "destination") == ()


def test_a_large_airport_comes_first_whatever_was_searched(app):
    store_fares(app, "SAN", "OKD", count=9)
    list_in_explore(app, "KIX", count=2)
    list_in_explore(app, "NRT", count=5)
    ranked = main_airports_first(app.db, app.index, ["OKD", "KIX", "CDG", "NRT"])
    assert ranked == ["NRT", "KIX", "CDG", "OKD"]
