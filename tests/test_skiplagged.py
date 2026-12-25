from itertools import pairwise

from flighty.providers.skiplagged import parse_anywhere, parse_search


def flight(*airports: str) -> dict:
    segments = [
        {"airline": "AS", "departure": {"airport": source}, "arrival": {"airport": target}}
        for source, target in pairwise(airports)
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
