import pytest

from api_client import api_client
from flighty.links import search_link
from flighty.trip import Trip
from stored import store_row

BACK = "2099-03-08"
THROUGH_USD = 800.0
CELLS_SHOWN = 4
SPLITS_SHOWN = 3


@pytest.fixture
def client(app):
    return api_client(app)


def watch(app, name: str, enabled: int = 1) -> int:
    return store_row(
        app,
        "watch_rule",
        name=name,
        origins="LAX",
        destinations="Tokyo",
        max_price=700.0,
        enabled=enabled,
    )


def search_cell(app, rule_id: int, day: int, price: float | None, back: str = BACK) -> None:
    store_row(
        app,
        "hunt_cell",
        rule_id=rule_id,
        depart_date=f"2099-03-{day:02d}",
        return_date=back,
        price=price,
        origin="LAX" if price else "",
        destination="NRT" if price else "",
        searched_at=0,
    )


def price_split(app, rule_id: int, plan: str, part_prices: tuple[float, float]) -> None:
    for part, price in zip(("first", "second"), part_prices, strict=True):
        store_row(
            app,
            "split_part",
            rule_id=rule_id,
            depart_date="2099-03-01",
            return_date=BACK,
            plan=plan,
            part=part,
            price=price,
            searched_at=0,
        )


def test_a_hunt_counts_every_searched_date_pair_and_shows_the_cheapest_four(app, client):
    rule_id = watch(app, "Tokyo")
    for day, price in enumerate((640.0, 610.0, None, 690.0, 600.0, 655.0), start=1):
        search_cell(app, rule_id, day, price)
    (hunt,) = client.get("/api/hunts").json()
    cheapest = hunt["cheapest"][0]
    assert (hunt["id"], hunt["name"], hunt["max_price"]) == (rule_id, "Tokyo", 700.0)
    assert hunt["searched"] == 6
    assert [cell["price"] for cell in hunt["cheapest"]] == [600.0, 610.0, 640.0, 655.0]
    assert (cheapest["depart_date"], cheapest["nights"], cheapest["city"]) == (
        "2099-03-05",
        3,
        "Tokyo",
    )
    assert cheapest["link"] == search_link(Trip("LAX", "NRT", "2099-03-05", BACK), "USD")
    assert len(hunt["cheapest"]) == CELLS_SHOWN


def test_each_hunt_shows_its_own_date_pairs(app, client):
    tokyo, osaka = watch(app, "Tokyo"), watch(app, "Osaka")
    search_cell(app, tokyo, 1, 640.0)
    search_cell(app, osaka, 1, 580.0)
    search_cell(app, osaka, 2, 560.0, back="")
    hunts = {hunt["name"]: hunt for hunt in client.get("/api/hunts").json()}
    assert [cell["price"] for cell in hunts["Tokyo"]["cheapest"]] == [640.0]
    assert [cell["price"] for cell in hunts["Osaka"]["cheapest"]] == [560.0, 580.0]
    assert hunts["Osaka"]["cheapest"][0]["nights"] is None


def test_a_rule_that_has_not_been_searched_yet_has_an_empty_hunt(app, client):
    watch(app, "Tokyo")
    (hunt,) = client.get("/api/hunts").json()
    assert (hunt["searched"], hunt["cheapest"], hunt["splits"]) == (0, [], [])


def test_a_disabled_rule_has_no_hunt(app, client):
    search_cell(app, watch(app, "Tokyo", enabled=0), 1, 640.0)
    assert client.get("/api/hunts").json() == []


def test_a_hunt_shows_its_three_cheapest_split_plans_that_beat_the_through_fare(app, client):
    rule_id = watch(app, "Tokyo")
    search_cell(app, rule_id, 1, THROUGH_USD)
    price_split(app, rule_id, "ICN", (300.0, 250.0))
    price_split(app, rule_id, "one-ways", (200.0, 200.0))
    price_split(app, rule_id, "TPE", (250.0, 250.0))
    price_split(app, rule_id, "HKG", (300.0, 150.0))
    price_split(app, rule_id, "MNL", (400.0, 350.0))
    (hunt,) = client.get("/api/hunts").json()
    shown = [(plan["plan"], plan["total"], plan["saving"]) for plan in hunt["splits"]]
    assert shown == [("one-ways", 400.0, 400.0), ("HKG", 450.0, 350.0), ("TPE", 500.0, 300.0)]
    assert hunt["splits"][0]["through_price"] == THROUGH_USD
    assert len(hunt["splits"][0]["parts"]) == 2
    assert len(hunt["splits"]) == SPLITS_SHOWN


def test_watch_groups_are_listed_with_a_place_for_each_airport(app, client):
    store_row(app, "watch_group", name="Japan", role="destination", spec="Japan, Atlantis")
    (group,) = client.get("/api/groups").json()
    cities = [(place["iata"], place["city"]) for place in group["places"]]
    assert cities == [("KIX", "Osaka"), ("NRT", "Tokyo")]
    assert group["unresolved"] == ["Atlantis"]
