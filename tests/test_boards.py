import pytest

from api_client import api_client
from flighty.clock import SECONDS_PER_DAY, SECONDS_PER_HOUR, now
from flighty.links import search_link
from flighty.scan import area_sweep, sentinel
from flighty.trip import Trip
from stored import store_fare, store_row

BACK = "2099-03-08"
STORED_LINK = "https://www.google.com/travel/flights/booking?tfs=stored"
RECALL_ROWS_SHOWN = 40


@pytest.fixture
def client(app):
    return api_client(app)


def watch_home(app, spec: str = "SAN, LAX") -> None:
    store_row(app, "watch_group", name="Home", role="origin", spec=spec)


def routes(fares: list[dict]) -> list[tuple[str, str]]:
    return [(fare["origin"], fare["destination"]) for fare in fares]


def raise_collapse(app, destination: str, t_raised: int) -> None:
    store_row(
        app,
        "sentinel_hit",
        at=t_raised,
        origin="LAX",
        destination=destination,
        cabin="business",
        depart_date="2099-03-01",
        price=900.0,
        usual=3200.0,
        confirmed_one_way=900.0,
        reason="half the usual price",
    )


def publish(app, title: str, t_published: int, **fields) -> None:
    tip = {"source": "blog", "link": f"https://blog.example/{title}", "first_seen": t_published}
    store_row(app, "tip", title=title, published_at=t_published, **(tip | fields))


def test_the_radar_shows_the_most_underpriced_round_trip_to_each_destination(app, client):
    watch_home(app)
    store_fare(app, destination="NRT", return_date=BACK, z=-1.0)
    store_fare(app, origin="LAX", destination="NRT", return_date=BACK, z=-2.0, carrier="NK")
    store_fare(app, destination="CDG", return_date=BACK, z=-0.5, link=STORED_LINK)
    store_fare(app, destination="SEA", z=-5.0)
    found = client.get("/api/radar").json()
    tokyo, paris = found
    assert routes(found) == [("LAX", "NRT"), ("SAN", "CDG")]
    assert (tokyo["city"], tokyo["country"], tokyo["continent"]) == ("Tokyo", "Japan", "AS")
    assert (tokyo["nights"], tokyo["airline"], tokyo["bag_fee"]) == (7, "Spirit Airlines", 110)
    assert tokyo["link"] == search_link(Trip("LAX", "NRT", "2099-03-01", BACK))
    assert paris["link"] == STORED_LINK


def test_the_radar_leaves_out_expired_and_departed_fares(app, client):
    watch_home(app)
    store_fare(app, destination="NRT", return_date=BACK, z=-4.0, state="expired")
    store_fare(app, destination="CDG", depart_date="2001-03-01", return_date="2001-03-08", z=-4.0)
    store_fare(app, destination="KIX", return_date=BACK, z=-1.0, state="stale")
    assert routes(client.get("/api/radar").json()) == [("SAN", "KIX")]


def test_any_kind_but_a_round_trip_shows_one_ways(app, client):
    watch_home(app)
    store_fare(app, destination="NRT", return_date=BACK, z=-1.0)
    store_fare(app, destination="SEA", z=-0.5)
    for kind in ("ow", "weekend"):
        (one_way,) = client.get(f"/api/radar?kind={kind}").json()
        assert (one_way["destination"], one_way["return_date"], one_way["nights"]) == (
            "SEA",
            "",
            None,
        )


def test_the_radar_of_named_origins_ignores_the_watched_ones(app, client):
    watch_home(app, "SAN")
    store_fare(app, origin="SAN", destination="NRT", return_date=BACK, z=-1.0)
    store_fare(app, origin="SEA", destination="NRT", return_date=BACK, z=-0.2)
    store_fare(app, origin="PDX", destination="CDG", return_date=BACK, z=-0.1)
    assert routes(client.get("/api/radar?origins=sea, pdx,").json()) == [
        ("SEA", "NRT"),
        ("PDX", "CDG"),
    ]


def test_the_radar_is_empty_without_an_origin(app, client):
    store_fare(app, destination="NRT", return_date=BACK, z=-1.0)
    assert client.get("/api/radar").json() == []


def test_a_round_trip_cheaper_than_its_one_way_is_a_throwaway(app, client):
    store_fare(app, destination="NRT", price=450.0)
    store_fare(app, destination="NRT", price=380.0, return_date=BACK, carrier="NK")
    store_fare(app, destination="CDG", price=450.0)
    store_fare(app, destination="CDG", price=440.0, return_date=BACK)
    (throwaway,) = client.get("/api/throwaways").json()
    assert (throwaway["destination"], throwaway["price"]) == ("NRT", 380.0)
    assert (throwaway["one_way_price"], throwaway["nights"]) == (450.0, 7)
    assert (throwaway["city"], throwaway["bag_fee"]) == ("Tokyo", 110)


def test_throwaways_list_the_largest_saving_first_up_to_the_limit(app, client):
    for destination, round_trip_price in (("NRT", 400.0), ("CDG", 200.0), ("KIX", 300.0)):
        store_fare(app, destination=destination, price=500.0)
        store_fare(app, destination=destination, price=round_trip_price, return_date=BACK)
    listed = client.get("/api/throwaways").json()
    capped = client.get("/api/throwaways?limit=2").json()
    assert [fare["destination"] for fare in listed] == ["CDG", "KIX", "NRT"]
    assert [fare["destination"] for fare in capped] == ["CDG", "KIX"]


def test_an_expired_or_departed_pair_is_no_throwaway(app, client):
    store_fare(app, destination="NRT", price=450.0, state="expired")
    store_fare(app, destination="NRT", price=300.0, return_date=BACK)
    store_fare(app, destination="CDG", price=450.0, depart_date="2001-03-01")
    store_fare(app, destination="CDG", price=300.0, depart_date="2001-03-01", return_date=BACK)
    assert client.get("/api/throwaways").json() == []


def test_collapses_of_the_last_week_are_listed_newest_first(app, client):
    t_now = now()
    raise_collapse(app, "NRT", t_now - SECONDS_PER_HOUR)
    raise_collapse(app, "CDG", t_now - 60)
    raise_collapse(app, "KIX", t_now - 8 * SECONDS_PER_DAY)
    sweep = client.get("/api/collapses").json()
    paris, tokyo = sweep["hits"]
    assert (paris["destination"], tokyo["destination"]) == ("CDG", "NRT")
    assert (tokyo["city"], tokyo["cabin"], tokyo["return_date"]) == ("Tokyo", "business", "")
    assert (tokyo["price"], tokyo["usual"], tokyo["nights"]) == (900.0, 3200.0, None)
    assert tokyo["confirmed_one_way"] == 900.0
    assert tokyo["link"] == search_link(Trip("LAX", "NRT", "2099-03-01", "", "business"))


def test_a_collapse_raised_again_is_listed_once_at_its_latest_time(app, client):
    t_now = now()
    raise_collapse(app, "NRT", t_now - SECONDS_PER_HOUR)
    raise_collapse(app, "NRT", t_now - 60)
    (hit,) = client.get("/api/collapses").json()["hits"]
    assert hit["at"] == t_now - 60


def test_the_sweep_has_no_age_until_every_slot_has_been_swept(app, client):
    app.settings.update({"sentinel.origins": "LAX"})
    store_row(app, "watch_group", name="Japan", role="destination", spec="NRT, KIX")
    slots = area_sweep.slots(app)
    assert client.get("/api/collapses").json() == {"hits": [], "cycle_age_s": None}
    for slot in slots[1:]:
        sentinel.mark_run(app.db, slot, swept=True)
    sentinel.mark_run(app.db, slots[0], swept=False)
    assert client.get("/api/collapses").json()["cycle_age_s"] is None
    t_swept = now() - SECONDS_PER_HOUR
    app.db.execute(
        "UPDATE sentinel_run SET last_success = ? WHERE slot = ?", (t_swept, slots[0].key)
    )
    age_s = client.get("/api/collapses").json()["cycle_age_s"]
    assert SECONDS_PER_HOUR <= age_s < SECONDS_PER_HOUR + 60


def test_tips_put_fresh_mistake_fares_first_then_matched_ones_then_the_newest(app, client):
    t_now = now()
    publish(app, "news", t_now - 60)
    publish(app, "matched", t_now - 3 * SECONDS_PER_HOUR, matched="los angeles")
    publish(app, "old mistake", t_now - 2 * SECONDS_PER_DAY, mistake=1, destinations="NRT")
    publish(app, "mistake", t_now - 2 * SECONDS_PER_HOUR, mistake=1, destinations="CDG", price=199)
    publish(app, "vague mistake", t_now - 120, mistake=1)
    tips = client.get("/api/tips").json()
    titles = [tip["title"] for tip in tips]
    assert titles == ["mistake", "matched", "old mistake", "news", "vague mistake"]
    assert (tips[0]["price"], tips[0]["destinations"], tips[0]["mistake"]) == (199.0, "CDG", 1)
    assert [tip["title"] for tip in client.get("/api/tips?limit=2").json()] == titles[:2]


def test_recall_judges_each_published_deal_and_counts_the_outcomes(app, client):
    t_posted = now() - 10 * SECONDS_PER_HOUR
    publish(app, "tokyo", t_posted, matched="los angeles", destinations="NRT,KIX", mistake=1)
    publish(app, "paris", t_posted, matched="los angeles", destinations="CDG")
    publish(app, "seattle", t_posted, matched="los angeles", destinations="SEA")
    publish(app, "unmatched", t_posted, destinations="SEA")
    raise_collapse(app, "KIX", t_posted - SECONDS_PER_HOUR)
    raise_collapse(app, "CDG", t_posted + SECONDS_PER_HOUR)
    recall = client.get("/api/recall").json()
    outcomes = {row["title"]: (row["outcome"], row["delay_s"]) for row in recall["rows"]}
    assert outcomes == {
        "tokyo": ("found first", -SECONDS_PER_HOUR),
        "paris": ("found after the post", SECONDS_PER_HOUR),
        "seattle": ("missed", None),
    }
    assert recall["summary"] == {"found first": 1, "found after the post": 1, "missed": 1}


def test_recall_shows_forty_rows_and_counts_all_of_them(app, client):
    t_posted = now() - SECONDS_PER_HOUR
    for number in range(RECALL_ROWS_SHOWN + 2):
        publish(app, f"deal {number}", t_posted, matched="los angeles", destinations="NRT")
    recall = client.get("/api/recall").json()
    assert len(recall["rows"]) == RECALL_ROWS_SHOWN
    assert recall["summary"]["missed"] == RECALL_ROWS_SHOWN + 2


def test_recall_is_empty_without_published_deals(client):
    recall = client.get("/api/recall").json()
    assert recall["rows"] == []
    assert set(recall["summary"].values()) == {0}
