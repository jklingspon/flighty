import json
from itertools import islice

import pytest

from api_client import api_client
from flighty.api import action_routes
from flighty.chain.solver import MAX_STOPS
from flighty.clock import nights_between
from stored import queued_searches, store_fare

SWEEP_DEPARTURES = 33
LINES_READ_AT_MOST = 200
TOKYO_STOP = {"spec": "Tokyo", "min_nights": 3, "max_nights": 4}
CHAIN = {"home": "SAN", "stops": [TOKYO_STOP], "start": "2099-03-01", "end": "2099-03-03"}
STOP_COUNTS_NO_CHAIN_TAKES = (0, 10)
INVALID_CHAINS = {
    "no stops named": {"home": "SAN", "start": "2099-03-01", "end": "2099-03-03"},
    "a stop without its nights": CHAIN | {"stops": [{"spec": "Tokyo"}]},
    "nights that are no number": CHAIN | {"stops": [TOKYO_STOP | {"min_nights": "few"}]},
    "a date that is no date": CHAIN | {"start": "next spring"},
    "no home": CHAIN | {"home": " "},
    "stops that are no list": CHAIN | {"stops": "Tokyo"},
    "a body that is no object": [CHAIN],
}
CHAIN_ENDPOINTS = ("/api/chains/solve", "/api/chains/scan")


@pytest.fixture
def client(app):
    return api_client(app)


def sweep_nights(app) -> set[int]:
    round_trips = [search for search in queued_searches(app) if search.return_date]
    return {nights_between(search.depart_date, search.return_date) for search in round_trips}


def first_event(lines) -> dict:
    """The first data line of the stream, which keepalives may precede."""
    for line in islice(lines, LINES_READ_AT_MOST):
        if line.startswith("data: "):
            return json.loads(line.removeprefix("data: "))
    raise AssertionError("the stream carried no event")


def test_settings_are_stored_as_the_type_of_their_default(client):
    changes = {
        "trip.max_stops": "1",
        "scan.enabled": 0,
        "deal.min_price": 20,
        "tips.keywords": "LA",
    }
    stored = client.put("/api/settings", json=changes).json()
    assert stored["trip.max_stops"] == 1
    assert stored["scan.enabled"] is False
    assert stored["deal.min_price"] == 20.0
    assert stored["tips.keywords"] == "LA"
    assert stored["trip.max_nights"] == 60
    assert client.get("/api/settings").json() == stored


def test_an_unknown_setting_is_refused_and_nothing_is_stored(client):
    response = client.put("/api/settings", json={"trip.max_stops": 0, "trip.speed": 9})
    assert response.status_code == 422
    assert response.json()["detail"] == "unknown settings: trip.speed"
    assert client.get("/api/settings").json()["trip.max_stops"] == 2


def test_a_sweep_queues_one_ways_and_round_trips_for_the_route(app, client):
    response = client.post("/api/route/sweep", json={"origin": "san", "destination": "nrt"})
    searches = queued_searches(app)
    one_ways = [search for search in searches if not search.return_date]
    assert response.json() == {"queued": 5 * SWEEP_DEPARTURES}
    assert len(searches) == 5 * SWEEP_DEPARTURES
    assert len(one_ways) == SWEEP_DEPARTURES
    assert {(search.origins, search.destinations) for search in searches} == {(("SAN",), ("NRT",))}
    assert sweep_nights(app) == {3, 7, 14, 28}
    assert app.db.scalar("SELECT COUNT(DISTINCT tag) FROM job WHERE tag = 'sweep:SAN-NRT'") == 1


def test_a_sweep_keeps_to_the_trip_lengths_of_the_settings(app, client):
    app.settings.update({"trip.max_nights": 10})
    response = client.post("/api/route/sweep", json={"origin": "SAN", "destination": "NRT"})
    assert response.json() == {"queued": 3 * SWEEP_DEPARTURES}
    assert sweep_nights(app) == {3, 7}


def test_a_sweep_of_an_unknown_airport_is_refused(app, client):
    response = client.post("/api/route/sweep", json={"origin": "SAN", "destination": "ZZZ"})
    assert response.status_code == 400
    assert response.json()["detail"] == "unknown airport"
    assert queued_searches(app) == []


def test_a_fare_check_queues_one_search_for_the_trip(app, client):
    trip = {
        "origin": "SAN",
        "destination": "NRT",
        "depart_date": "2099-03-01",
        "return_date": "2099-03-08",
    }
    assert client.post("/api/fare/check", json=trip).json() == {"queued": 1}
    assert client.post("/api/fare/check", json=trip).json() == {"queued": 0}
    (search,) = queued_searches(app)
    assert (search.origins, search.destinations) == (("SAN",), ("NRT",))
    assert (search.depart_date, search.return_date) == ("2099-03-01", "2099-03-08")
    assert app.db.scalar("SELECT tag FROM job") == "check:SAN-NRT"


def test_a_fare_check_reads_airport_codes_in_any_case(app, client):
    trip = {"origin": "san", "destination": "Nrt", "depart_date": "2099-03-01", "return_date": ""}
    assert client.post("/api/fare/check", json=trip).json() == {"queued": 1}
    (search,) = queued_searches(app)
    assert (search.origins, search.destinations) == (("SAN",), ("NRT",))
    assert app.db.scalar("SELECT tag FROM job") == "check:SAN-NRT"


def test_a_fare_check_of_an_unknown_airport_is_refused(app, client):
    trip = {"origin": "ZZZ", "destination": "NRT", "depart_date": "2099-03-01", "return_date": ""}
    response = client.post("/api/fare/check", json=trip)
    assert response.status_code == 400
    assert queued_searches(app) == []


def test_a_chain_is_solved_from_the_stored_one_ways(app, client):
    store_fare(app, origin="SAN", destination="NRT", depart_date="2099-03-01", price=400.0)
    store_fare(app, origin="NRT", destination="SAN", depart_date="2099-03-05", price=250.0)
    solution = client.post("/api/chains/solve", json=CHAIN | {"end": "2099-03-10"}).json()
    (itinerary,) = solution["itineraries"]
    legs = [(leg["origin"], leg["date"], leg["price"]) for leg in itinerary["legs"]]
    assert (itinerary["total"], itinerary["order"]) == (650.0, ["Tokyo"])
    assert legs == [("SAN", "2099-03-01", 400.0), ("NRT", "2099-03-05", 250.0)]
    assert solution["nodes"] == [["SAN"], ["NRT"]]
    assert solution["coverage"] == {"known": 2, "needed": 20}
    assert solution["progress"] == {"queued": 0, "finished": 0}


def test_a_chain_scan_answers_with_the_tag_its_progress_is_kept_under(app, client):
    scan = client.post("/api/chains/scan", json=CHAIN).json()
    solution = client.post("/api/chains/solve", json=CHAIN).json()
    assert scan["queued"] == 6
    assert scan["tag"] == solution["tag"]
    assert solution["progress"] == {"queued": 6, "finished": 0}
    assert len(queued_searches(app)) == 6


@pytest.mark.parametrize("endpoint", CHAIN_ENDPOINTS)
@pytest.mark.parametrize("body", INVALID_CHAINS.values(), ids=INVALID_CHAINS.keys())
def test_an_invalid_chain_is_refused_and_queues_nothing(app, client, endpoint, body):
    response = client.post(endpoint, json=body)
    assert response.status_code == 422
    assert queued_searches(app) == []


@pytest.mark.parametrize("endpoint", CHAIN_ENDPOINTS)
@pytest.mark.parametrize("stop_count", STOP_COUNTS_NO_CHAIN_TAKES)
def test_no_chain_route_takes_a_number_of_stops_out_of_bounds(app, client, endpoint, stop_count):
    response = client.post(endpoint, json=CHAIN | {"stops": [TOKYO_STOP] * stop_count})
    assert response.status_code == 422
    assert response.json()["detail"].startswith("stops: List should have at ")
    assert queued_searches(app) == []


@pytest.mark.parametrize("endpoint", CHAIN_ENDPOINTS)
def test_a_chain_takes_as_many_stops_as_the_solver_does(client, endpoint):
    response = client.post(endpoint, json=CHAIN | {"stops": [TOKYO_STOP] * MAX_STOPS})
    assert response.status_code == 200


@pytest.mark.parametrize("endpoint", CHAIN_ENDPOINTS)
def test_a_window_that_ends_before_it_starts_is_refused(app, client, endpoint):
    response = client.post(endpoint, json=CHAIN | {"end": "2099-02-27"})
    assert response.status_code == 422
    assert response.json()["detail"] == "the window ends before it starts"
    assert queued_searches(app) == []


@pytest.mark.parametrize("endpoint", CHAIN_ENDPOINTS)
def test_a_chain_of_one_day_is_taken(client, endpoint):
    response = client.post(endpoint, json=CHAIN | {"end": CHAIN["start"]})
    assert response.status_code == 200


@pytest.mark.parametrize("endpoint", CHAIN_ENDPOINTS)
def test_a_longest_stay_shorter_than_the_shortest_is_refused(client, endpoint):
    stop = TOKYO_STOP | {"min_nights": 5, "max_nights": 2}
    response = client.post(endpoint, json=CHAIN | {"stops": [stop]})
    assert response.status_code == 422
    assert "the longest stay in Tokyo is shorter than the shortest" in response.json()["detail"]


@pytest.mark.parametrize("endpoint", CHAIN_ENDPOINTS)
def test_a_chain_of_a_place_without_airports_is_a_bad_request(app, client, endpoint):
    response = client.post(endpoint, json=CHAIN | {"home": "Atlantis"})
    assert response.status_code == 400
    assert response.json()["detail"] == "no airports found for Atlantis"
    assert queued_searches(app) == []


def test_a_chain_of_an_unknown_place_names_it(client):
    response = client.post("/api/chains/solve", json=CHAIN | {"home": "Atlantis"})
    assert response.json()["detail"] == "no airports found for Atlantis"


def test_the_event_stream_sends_keepalives_until_an_event_is_published(app, client, monkeypatch):
    monkeypatch.setattr(action_routes, "KEEPALIVE_S", 0)
    with client.stream("GET", "/api/events") as response:
        lines = response.iter_lines()
        first_line = next(lines)
        app.events.publish("deal", {"id": 7})
        event = first_event(lines)
    assert response.headers["content-type"].startswith("text/event-stream")
    assert first_line == ": keepalive"
    assert event == {"topic": "deal", "data": {"id": 7}}


def test_a_closed_event_stream_stops_listening(app, monkeypatch):
    monkeypatch.setattr(action_routes, "KEEPALIVE_S", 0)
    stream = action_routes._event_lines(app)
    assert next(stream) == ": keepalive\n\n"
    app.events.publish("job", {"tag": "sweep:SAN-NRT"})
    assert next(stream) == 'data: {"topic": "job", "data": {"tag": "sweep:SAN-NRT"}}\n\n'
    stream.close()
    app.events.publish("job", {"tag": "unheard"})
    assert app.events._subscribers == set()


MISTYPED_BODIES = {
    "a sweep without a destination": ("/api/route/sweep", {"origin": "SAN"}),
    "a sweep of a number": ("/api/route/sweep", {"origin": 7, "destination": "NRT"}),
    "a sweep that is a list": ("/api/route/sweep", ["SAN", "NRT"]),
    "a check without dates": ("/api/fare/check", {"origin": "SAN", "destination": "NRT"}),
    "a check on a day that is no date": (
        "/api/fare/check",
        {"origin": "SAN", "destination": "NRT", "depart_date": "soon", "return_date": ""},
    ),
    "a check of nothing": ("/api/fare/check", None),
}


@pytest.mark.parametrize(("endpoint", "body"), MISTYPED_BODIES.values(), ids=MISTYPED_BODIES.keys())
def test_a_mistyped_request_is_unprocessable_and_queues_nothing(app, client, endpoint, body):
    response = client.post(endpoint, json=body)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert queued_searches(app) == []


def test_the_refusal_names_the_field_that_does_not_fit(client):
    response = client.post("/api/route/sweep", json={"origin": "SAN"})
    assert response.json()["detail"] == "destination: Field required"


def test_a_body_that_is_no_json_is_unprocessable(client):
    headers = {"content-type": "application/json"}
    response = client.post("/api/route/sweep", content="{origin", headers=headers)
    assert response.status_code == 422


MISTYPED_SETTINGS = {
    "a word for a count": (
        {"trip.max_stops": "many"},
        "trip.max_stops needs a whole number",
    ),
    "a word for a number": ({"deal.min_price": "cheap"}, "deal.min_price needs a number"),
    "a word for a switch": ({"scan.enabled": "false"}, "scan.enabled needs true or false"),
}


@pytest.mark.parametrize(("changes", "detail"), MISTYPED_SETTINGS.values(), ids=MISTYPED_SETTINGS)
def test_a_setting_of_the_wrong_kind_is_refused_with_the_whole_update(client, changes, detail):
    response = client.put("/api/settings", json={"trip.max_nights": 9} | changes)
    assert response.status_code == 422
    assert response.json()["detail"] == detail
    assert client.get("/api/settings").json()["trip.max_nights"] == 60


@pytest.mark.parametrize(
    "body", [["trip.max_stops"], {"trip.max_stops": [1]}, {"tips.keywords": None}]
)
def test_settings_that_are_no_plain_values_by_key_are_unprocessable(client, body):
    assert client.put("/api/settings", json=body).status_code == 422
