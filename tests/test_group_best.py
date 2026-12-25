from flighty.analysis.group_best import GroupBest, group_bests
from stored import store_fare, store_row

BACK = "2099-03-08"


def watch(app, name: str, role: str, spec: str, enabled: int = 1) -> None:
    store_row(app, "watch_group", name=name, role=role, spec=spec, enabled=enabled)


def watch_home_and_two_places(app) -> None:
    watch(app, "Home", "origin", "SAN, LAX")
    watch(app, "Japan", "destination", "Japan")
    watch(app, "Paris", "destination", "CDG")


def test_each_group_shows_its_most_underpriced_fare_of_each_kind(app):
    watch_home_and_two_places(app)
    store_fare(app, destination="NRT", z=-1.0, price=500.0)
    store_fare(app, origin="LAX", destination="KIX", z=-2.5, price=450.0)
    store_fare(app, destination="NRT", z=-1.5, price=900.0, return_date=BACK)
    (japan,) = group_bests(app.db, app.index)
    assert japan.group == "Japan"
    assert (japan.one_way.origin, japan.one_way.destination) == ("LAX", "KIX")
    assert (japan.round_trip.price, japan.round_trip.return_date) == (900.0, BACK)
    assert japan.best_z == -2.5


def test_groups_are_ordered_by_their_most_underpriced_fare(app):
    watch_home_and_two_places(app)
    store_fare(app, destination="NRT", z=-1.0)
    store_fare(app, destination="CDG", z=-3.0, return_date=BACK)
    found = group_bests(app.db, app.index)
    assert [best.group for best in found] == ["Paris", "Japan"]
    assert (found[0].one_way, found[1].round_trip) == (None, None)


def test_fares_that_are_stale_unscored_departed_or_from_elsewhere_do_not_count(app):
    watch_home_and_two_places(app)
    store_fare(app, destination="NRT", z=-4.0, state="stale")
    store_fare(app, destination="KIX", z=None)
    store_fare(app, destination="CDG", z=-4.0, depart_date="2001-03-01")
    store_fare(app, origin="SEA", destination="CDG", z=-4.0)
    assert group_bests(app.db, app.index) == []


def test_a_disabled_group_is_left_out(app):
    watch(app, "Home", "origin", "SAN")
    watch(app, "Japan", "destination", "Japan", enabled=0)
    store_fare(app, destination="NRT", z=-2.0)
    assert group_bests(app.db, app.index) == []


def test_fares_from_a_disabled_origin_group_do_not_count(app):
    watch(app, "Home", "origin", "SAN", enabled=0)
    watch(app, "Japan", "destination", "Japan")
    store_fare(app, destination="NRT", z=-2.0)
    assert group_bests(app.db, app.index) == []


def test_a_group_that_resolves_to_no_airport_has_no_best_fare(app):
    watch(app, "Home", "origin", "SAN")
    watch(app, "Nowhere", "destination", "Atlantis")
    store_fare(app, destination="NRT", z=-2.0)
    assert group_bests(app.db, app.index) == []


def test_the_best_z_of_a_group_is_the_lower_of_its_two_fares(app):
    one_way = store_fare(app, z=-1.0)
    round_trip = store_fare(app, z=-2.0, return_date=BACK)
    assert GroupBest("Japan", one_way, round_trip).best_z == -2.0
    assert GroupBest("Japan", one_way, None).best_z == -1.0
