import pytest

from api_client import api_client
from flighty.links import search_link
from flighty.trip import Trip
from stored import store_row

TOKYO = {"name": "Tokyo", "origins": "LAX", "destinations": "Tokyo", "max_price": 700}
STORED_LINK = "https://www.google.com/travel/flights/booking?tfs=stored"
INCOMPLETE_RULES = {
    "no name": TOKYO | {"name": " "},
    "no origins": TOKYO | {"origins": ""},
    "no destinations": {"name": "Tokyo", "origins": "LAX", "max_price": 700},
    "no price ceiling": {"name": "Tokyo", "origins": "LAX", "destinations": "Tokyo"},
    "a price ceiling of nothing": TOKYO | {"max_price": None},
    "a negative price ceiling": TOKYO | {"max_price": -5},
    "a trip type that does not exist": TOKYO | {"trip": "weekend"},
    "a price ceiling that is no number": TOKYO | {"max_price": "cheap"},
    "nights that are no number": TOKYO | {"min_nights": "few"},
    "negative nights": TOKYO | {"max_nights": -1},
    "a first day that is no date": TOKYO | {"depart_from": "next spring"},
    "stops that are no number": TOKYO | {"max_stops": None},
    "a switch that is neither on nor off": TOKYO | {"enabled": "sometimes"},
    "a day that does not exist": TOKYO | {"weekdays": "Fri, Caturday"},
    "a body that is no object": "Tokyo",
}
ID_OF_NO_RULE = 999


@pytest.fixture
def client(app):
    return api_client(app)


def create(client, **fields) -> dict:
    return client.post("/api/rules", json=TOKYO | fields).json()[-1]


def match(app, rule: dict, price: float, depart: str = "2099-03-09", **fields) -> None:
    found = {"origin": "LAX", "destination": "NRT", "return_date": "", "found_at": 0} | fields
    store_row(app, "rule_match", rule_id=rule["id"], depart_date=depart, price=price, **found)


def test_a_new_rule_watches_any_trip_of_up_to_two_stops(client):
    rule = create(client)
    assert (rule["name"], rule["origins"], rule["destinations"]) == ("Tokyo", "LAX", "Tokyo")
    assert (rule["trip"], rule["max_price"], rule["max_stops"]) == ("any", 700.0, 2)
    assert (rule["depart_from"], rule["depart_to"]) == ("", "")
    assert (rule["min_nights"], rule["max_nights"], rule["enabled"]) == (0, 365, 1)
    assert (rule["matches"], rule["best"]) == (0, None)


def test_a_rule_keeps_the_limits_the_request_names(client):
    limits = {
        "trip": "rt",
        "depart_from": "2099-03-01",
        "depart_to": "2099-04-30",
        "min_nights": 5,
        "max_nights": 12,
        "max_stops": 0,
        "enabled": False,
        "return_by": "2099-05-02",
        "leave_after": "09:00",
        "leave_before": "20:30",
        "max_hours": 14,
        "with_bag": True,
    }
    rule = create(client, **limits)
    assert {field: rule[field] for field in limits} == limits | {"enabled": 0, "with_bag": 1}
    assert client.get("/api/rules").json() == [rule]


def test_days_and_airlines_may_be_written_in_any_case(client):
    rule = create(client, weekdays="Saturday fri", avoid_airlines="f9 nk")
    assert (rule["weekdays"], rule["avoid_airlines"]) == ("fri, sat", "F9, NK")


@pytest.mark.parametrize("body", INCOMPLETE_RULES.values(), ids=INCOMPLETE_RULES.keys())
def test_an_incomplete_rule_is_refused(client, body):
    response = client.post("/api/rules", json=body)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert client.get("/api/rules").json() == []


def test_an_incomplete_edit_keeps_the_rule_and_its_matches(app, client):
    rule = create(client)
    match(app, rule, 650.0)
    response = client.put(f"/api/rules/{rule['id']}", json=TOKYO | {"max_price": 0})
    (kept,) = client.get("/api/rules").json()
    assert response.status_code == 422
    assert (kept["max_price"], kept["matches"]) == (700.0, 1)


def test_an_edit_leaves_the_matches_of_other_rules(app, client):
    tokyo = create(client)
    paris = create(client, name="Paris", destinations="Paris")
    match(app, tokyo, 650.0)
    match(app, paris, 480.0, destination="CDG")
    listed = client.put(f"/api/rules/{tokyo['id']}", json=TOKYO | {"trip": "ow"}).json()
    assert [(rule["name"], rule["trip"], rule["matches"]) for rule in listed] == [
        ("Tokyo", "ow", 0),
        ("Paris", "any", 1),
    ]


def test_rules_are_listed_with_the_count_and_the_best_price_of_their_matches(app, client):
    tokyo = create(client)
    create(client, name="Paris", destinations="Paris")
    match(app, tokyo, 650.0)
    match(app, tokyo, 610.0, depart="2099-03-10")
    listed = client.get("/api/rules").json()
    assert [(rule["name"], rule["matches"], rule["best"]) for rule in listed] == [
        ("Tokyo", 2, 610.0),
        ("Paris", 0, None),
    ]


def test_a_deleted_rule_takes_its_matches_with_it(app, client):
    tokyo = create(client)
    paris = create(client, name="Paris", destinations="Paris")
    match(app, tokyo, 650.0)
    match(app, paris, 480.0, destination="CDG")
    (left,) = client.delete(f"/api/rules/{tokyo['id']}").json()
    assert (left["name"], left["matches"]) == ("Paris", 1)
    assert app.db.scalar("SELECT COUNT(*) FROM rule_match") == 1


def test_matches_are_listed_cheapest_first_with_their_rule(app, client):
    rule = create(client)
    match(app, rule, 650.0, carrier="NK", link=STORED_LINK, stops=1)
    match(app, rule, 610.0, depart="2099-03-10", return_date="2099-03-17")
    cheap, dear = client.get("/api/rules/matches").json()
    assert (cheap["price"], cheap["rule"], cheap["max_price"]) == (610.0, "Tokyo", 700.0)
    assert (cheap["nights"], cheap["airline"], cheap["bag_fee"]) == (7, "", 0)
    assert cheap["link"] == search_link(Trip("LAX", "NRT", "2099-03-10", "2099-03-17"))
    assert (dear["airline"], dear["bag_fee"], dear["link"]) == ("Spirit Airlines", 55, STORED_LINK)
    assert (dear["nights"], dear["stops"], dear["city"]) == (None, 1, "Tokyo")


def test_matches_that_have_departed_or_exceed_the_limit_are_not_listed(app, client):
    rule = create(client)
    match(app, rule, 300.0, depart="2001-03-09")
    match(app, rule, 650.0)
    match(app, rule, 610.0, depart="2099-03-10")
    prices = [found["price"] for found in client.get("/api/rules/matches?limit=1").json()]
    assert prices == [610.0]
    assert len(client.get("/api/rules/matches").json()) == 2


def test_a_match_at_an_airport_missing_from_the_reference_data_has_no_place(app, client):
    match(app, create(client), 650.0, destination="ZZZ")
    (found,) = client.get("/api/rules/matches").json()
    assert found["destination"] == "ZZZ"
    assert "city" not in found


def test_a_refused_rule_names_the_field_that_does_not_fit(client):
    response = client.post("/api/rules", json=TOKYO | {"max_price": 0})
    assert response.json()["detail"] == "max_price: Input should be greater than 0"


def test_blank_limits_of_the_form_mean_no_limit(client):
    blanks = {"depart_from": "", "depart_to": None, "min_nights": "", "max_nights": 0}
    rule = create(client, **blanks)
    assert (rule["depart_from"], rule["depart_to"]) == ("", "")
    assert (rule["min_nights"], rule["max_nights"]) == (0, 365)


def test_a_rule_as_the_interface_lists_it_can_be_sent_back(client):
    listed = create(client, max_stops=1)
    (saved,) = client.put(f"/api/rules/{listed['id']}", json=listed | {"max_price": 650}).json()
    assert saved == listed | {"max_price": 650.0}


def test_an_edit_of_a_rule_that_does_not_exist_is_not_found(app, client):
    rule = create(client)
    match(app, rule, 650.0)
    response = client.put(f"/api/rules/{ID_OF_NO_RULE}", json=TOKYO)
    assert response.status_code == 404
    assert response.json()["detail"] == f"no rule has the id {ID_OF_NO_RULE}"
    assert client.get("/api/rules").json() == [rule | {"matches": 1, "best": 650.0}]


def test_deleting_a_rule_that_does_not_exist_is_not_found(client):
    rule = create(client)
    response = client.delete(f"/api/rules/{ID_OF_NO_RULE}")
    assert response.status_code == 404
    assert client.get("/api/rules").json() == [rule]
