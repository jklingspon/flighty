from itertools import pairwise

from flighty.providers.skiplagged import parse_anywhere, parse_search


def flight(*airports: str) -> dict:
    segments = [
        {
            "airline": "AS",
            "flight_number": 100 + hour,
            "departure": {"airport": source, "time": f"2030-03-01T{hour:02}:15:00-08:00"},
            "arrival": {"airport": target, "time": f"2030-03-01T{hour + 2:02}:00:00-08:00"},
        }
        for hour, (source, target) in zip(range(8, 24, 3), pairwise(airports), strict=False)
    ]
    return {"segments": segments, "duration": 7200}


SEARCH = {
    "info": {"to": {"airports": ["SEA"]}},
    "flights": {"direct": flight("SAN", "SEA"), "beyond": flight("SAN", "SEA", "PDX")},
    "itineraries": {
        "outbound": [
            {"flight": "direct", "one_way_price": 12000},
            {"flight": "beyond", "one_way_price": 7900},
        ]
    },
}


def test_search_separates_hidden_city_itineraries():
    findings = parse_search(SEARCH, "SEA", "2030-03-01")
    assert [(quote.destination, quote.price) for quote in findings.quotes] == [("SEA", 120.0)]
    hidden = findings.hidden[0]
    assert (hidden.hidden_destination, hidden.ticketed_destination) == ("SEA", "PDX")
    assert (hidden.price, hidden.direct_price) == (79.0, 120.0)


def test_a_search_gives_the_flight_numbers_departure_and_waits():
    one_stop = {"flight": "one stop", "one_way_price": 9000}
    payload = SEARCH | {
        "flights": {"one stop": flight("SAN", "PDX", "SEA")},
        "itineraries": {"outbound": [one_stop]},
    }
    (quote,) = parse_search(payload, "SEA", "2030-03-01").quotes
    assert (quote.flight_numbers, quote.t_depart) == ("AS108 AS111", "08:15")
    assert (quote.stops, quote.via) == (1, "PDX:75")


def test_anywhere_flags_hidden_city_trips():
    payload = {
        "trips": [
            {"city": "LAS", "cost": 1900, "hidden_city": False},
            {"city": "CLT", "cost": 9900, "hidden_city": True, "regular_cost": 16300},
        ]
    }
    findings = parse_anywhere(payload, "SAN", "2030-03-01")
    assert findings.quotes[0].price == 19.0
    assert findings.hidden[0].direct_price == 163.0
