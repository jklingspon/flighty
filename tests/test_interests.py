import pytest

from factories import stored_fare
from flighty.db import insert_into, named
from flighty.db.rows import Fare
from flighty.geo import Airport, AirportIndex
from flighty.providers.google import MAX_AIRPORTS_PER_SIDE
from flighty.tips.interests import Subject, load_interests, match_origin, origin_keywords
from flighty.tips.titles import EN_DASH

STORE_FARE = insert_into(Fare.TABLE, Fare.column_names())
ADD_GROUP = "INSERT INTO watch_group(name, role, spec, enabled) VALUES (?, ?, ?, ?)"
MORE_AIRPORTS = [
    ("ONT", "Ontario", "US", "United States", "NA"),
    ("SFO", "San Francisco", "US", "United States", "NA"),
    ("PWM", "Portland", "US", "United States", "NA"),
    ("JFK", "New York", "US", "United States", "NA"),
    ("PHX", "Phoenix", "US", "United States", "NA"),
    ("KOA", "Kailua-Kona", "US", "United States", "NA"),
    ("YYZ", "Toronto", "CA", "Canada", "NA"),
    ("YVR", "Vancouver", "CA", "Canada", "NA"),
    ("YYC", "Calgary", "CA", "Canada", "NA"),
    ("HND", "Tokyo", "JP", "Japan", "AS"),
    ("PVG", "Shanghai", "CN", "China", "AS"),
    ("CTU", "Chengdu", "CN", "China", "AS"),
    ("SIN", "Singapore", "SG", "Singapore", "AS"),
    ("CEB", "Cebu City/Lapu-Lapu City", "PH", "Philippines", "AS"),
    ("LIS", "Lisbon", "PT", "Portugal", "EU"),
    ("KEF", "Reykjav\N{LATIN SMALL LETTER I WITH ACUTE}k", "IS", "Iceland", "EU"),
    ("MUC", "Munich", "DE", "Germany", "EU"),
    ("SJU", "San Juan", "PR", "Puerto Rico", "NA"),
    ("UAQ", "San Juan", "AR", "Argentina", "SA"),
]


def watch(app, name: str, role: str, spec: str, enabled: bool = True) -> None:
    app.db.execute(ADD_GROUP, (name, role, spec, int(enabled)))


def store_fares_to(app, destination: str, count: int) -> None:
    for day in range(1, count + 1):
        fare = stored_fare(destination=destination, depart_date=f"2099-03-{day:02d}")
        app.db.execute(STORE_FARE, named(fare))


def test_origin_words_are_the_configured_ones_and_each_origin_by_code_and_city(app):
    watch(app, "Home", "origin", "SAN, LAX")
    keywords = origin_keywords(app)
    assert keywords[:4] == ["Southern California", "Orange County", "Los Angeles", "San Diego"]
    assert set(keywords[4:]) == {"SAN", "LAX"}


def test_disabled_origins_and_destinations_add_no_origin_words(app):
    app.settings.update({"tips.keywords": " , Baja ,"})
    watch(app, "Paused", "origin", "SEA", enabled=False)
    watch(app, "Japan", "destination", "Japan")
    assert origin_keywords(app) == ["Baja"]


@pytest.fixture
def world(app):
    """The airports a deal title may name, a home in California and a few wanted places."""
    app.index = AirportIndex(
        app.index.all()
        + [
            Airport(code, city, city, country_code, country, continent, 0.0, 0.0, "large")
            for code, city, country_code, country, continent in MORE_AIRPORTS
        ]
    )
    watch(app, "Home", "origin", "SAN, LAX, ONT")
    watch(app, "Asia", "destination", "Japan, Singapore, Shanghai")
    watch(app, "Europe", "destination", "Europe")
    watch(app, "Canada", "destination", "YVR")
    return app


@pytest.mark.parametrize(
    ("title", "origin", "destinations"),
    [
        ("Mistake fare: San Diego to Tokyo for $199", "San Diego", {"NRT", "HND"}),
        ("ERROR FARE: Paris, France to Los Angeles, USA for only €198 roundtrip", "", set()),
        ("Up to 40% off flights from Paris to Los Angeles", "", set()),
        (
            f"American: Los Angeles {EN_DASH} Tokyo, Japan (and vice versa). $700. Up to 2 bags",
            "Los Angeles",
            {"NRT", "HND"},
        ),
        (
            f"Delta {EN_DASH} $574: Los Angeles {EN_DASH} Tokyo, Japan (and vice versa). Roundtrip",
            "Los Angeles",
            {"NRT", "HND"},
        ),
        ("Toronto, Ontario to Lisbon, Portugal for only $389 CAD roundtrip", "", {"LIS"}),
        ("SAN FRANCISCO to TOKYO from $499 roundtrip", "", {"NRT", "HND"}),
        ("LAX-NRT $450 RT on ZIPAIR, Feb-Mar", "LAX", {"NRT"}),
        ("SFO/LAX to TYO from $489 round-trip", "LAX", {"NRT", "HND"}),
        ("Los Angeles to Reykjavik for only $299 roundtrip", "Los Angeles", {"KEF"}),
        ("Los Angeles to Chengdu, China $707 round-trip", "Los Angeles", {"CTU"}),
        ("San Diego to Calgary, Canada for only $189 roundtrip", "San Diego", {"YYC"}),
        ("Boston to Calgary, Canada for only $189 roundtrip", "", set()),
        (f"Korean Air: Los Angeles {EN_DASH} Singapore. $771. Roundtrip", "Los Angeles", {"SIN"}),
        ("Los Angeles to San Juan, Puerto Rico for $125", "Los Angeles", {"SJU"}),
        ("Los Angeles to Cebu City, Philippines $723 [Jan-Apr] - Cathay", "Los Angeles", {"CEB"}),
        ("Cheap Flights: Los Angeles to/from Kailua-Kona, Hawaii $267", "Los Angeles", {"KOA"}),
        ("Flights to Tokyo from Los Angeles only $400", "Los Angeles", {"NRT", "HND"}),
        ("Toronto \N{RIGHTWARDS ARROW} Tokyo Business Class Flight Deal", "", {"NRT", "HND"}),
        (f"Delta: New York {EN_DASH} Phoenix. $97", "", set()),
        (
            f"Delta: Tokyo {EN_DASH} Los Angeles (and vice versa). $477",
            "Los Angeles",
            {"NRT", "HND"},
        ),
        ("Japan Airlines - Los Angeles to Lisbon $400", "Los Angeles", {"LIS"}),
        ("Stylish 4-star stay in Munich with an indoor pool from €80", "", set()),
        ("LAX flight deal, Tokyo $400", "LAX", {"NRT", "HND"}),
        ("San Diego to Timbuktu for $900", "San Diego", set()),
        ("Several US cities to Tokyo for $410", "", {"NRT", "HND"}),
        ("Flights to/from Los Angeles/Lisbon. Nonstop. $527", "Los Angeles", {"LIS"}),
        ("Los Angeles to Atlantis (Atlantic) $791 - Air Canada / Singapore", "Los Angeles", set()),
        ("Los Angeles to South East Asia from $556", "Los Angeles", {"SIN"}),
        ("Los Angeles to Hawaii for $267", "Los Angeles", {"KOA"}),
        ("Ryanair leaves Paris and returns to Lisbon", "", set()),
    ],
)
def test_a_title_is_read_as_a_departure_and_the_airports_it_goes_to(
    world, title, origin, destinations
):
    subject = load_interests(world).subject_of(title)
    assert (subject.origin, set(subject.destinations)) == (origin, destinations)


def test_a_region_names_its_wanted_airports(world):
    subject = load_interests(world).subject_of("Los Angeles to Europe from $379 roundtrip")
    assert set(subject.destinations) == {"CDG", "LIS", "KEF", "MUC"}


def test_a_country_names_its_airports_with_the_most_fares_first(app):
    watch(app, "Japan", "destination", "Japan")
    store_fares_to(app, "KIX", count=1)
    store_fares_to(app, "NRT", count=3)
    subject = load_interests(app).subject_of("Seattle to Japan for $300")
    assert subject == Subject("", ("NRT", "KIX"))


def test_destinations_of_a_disabled_group_are_not_wanted(app):
    watch(app, "Japan", "destination", "Japan", enabled=False)
    watch(app, "Paris", "destination", "CDG")
    interests = load_interests(app)
    assert interests.subject_of("Seattle to Tokyo for $300").destinations == ()
    assert interests.subject_of("Seattle to Paris for $300").destinations == ("CDG",)


def test_a_title_names_no_more_airports_than_one_search_takes(world):
    codes = [f"X{letter}{letter}" for letter in "ABCDEFGHIJ"]
    world.index = AirportIndex(
        world.index.all()
        + [Airport(code, code, code, "ES", "Spain", "EU", 0.0, 0.0, "large") for code in codes]
    )
    subject = load_interests(world).subject_of("San Diego to Spain for $300")
    assert len(subject.destinations) == MAX_AIRPORTS_PER_SIDE


def test_city_names_match_whatever_their_case():
    assert match_origin("SAN DIEGO", ["San Diego", "SAN"]) == "San Diego"
