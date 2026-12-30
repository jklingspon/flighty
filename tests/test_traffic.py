from flighty.analysis.traffic import main_airports_first, main_for_one_search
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


def test_a_large_airport_comes_first_whatever_was_searched(app):
    store_fares(app, "OKD", "SAN", count=9)
    list_in_explore(app, "KIX", count=2)
    list_in_explore(app, "NRT", count=5)
    ranked = main_airports_first(app.db, ["OKD", "KIX", "CDG", "NRT"])
    assert ranked == ["NRT", "KIX", "CDG", "OKD"]


def test_airports_no_region_search_lists_follow_the_fares_from_each(app):
    store_fares(app, "SEA", "NRT", count=1)
    store_fares(app, "SAN", "NRT", count=2)
    assert main_airports_first(app.db, ["LAX", "PDX", "SAN", "SEA"]) == ["SAN", "SEA", "LAX", "PDX"]


def test_one_search_leaves_out_the_smallest_airport_past_its_limit(app):
    list_in_explore(app, "SEA", count=2)
    chosen = main_for_one_search(app.db, EVERY_AIRPORT)
    assert chosen == ("SEA", "CDG", "KIX", "LAX", "NRT", "PDX", "SAN")


def test_no_airports_give_an_empty_search_side(app):
    assert main_for_one_search(app.db, []) == ()
