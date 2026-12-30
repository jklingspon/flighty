import pytest

from flighty.geo import Airport, AirportIndex
from flighty.geo.groups import resolve_spec


def airport(code: str, name: str, city: str, country: tuple[str, str], region: str) -> Airport:
    country_code, country_name = country
    return Airport(code, name, city, country_code, country_name, "EU", 50.0, 0.0, "large", region)


BRITAIN = ("GB", "United Kingdom")
WORLD = AirportIndex(
    [
        airport("LHR", "London Heathrow Airport", "London", BRITAIN, "England"),
        airport("EDI", "Edinburgh Airport", "Edinburgh", BRITAIN, "Scotland"),
        airport("AGP", "Málaga-Costa del Sol Airport", "Málaga", ("ES", "Spain"), "Andalusia"),
        airport("CGN", "Cologne Bonn Airport", "Köln (Cologne)", ("DE", "Germany"), "Westphalia"),
        airport("PRG", "Václav Havel Airport", "Prague", ("CZ", "Czech Republic"), "Prague Region"),
    ]
)


def test_codes_countries_and_continents_resolve(app):
    assert resolve_spec(app.index, "sea, PDX").airports == ("SEA", "PDX")
    assert resolve_spec(app.index, "Japan").airports == ("KIX", "NRT")
    europe = resolve_spec(app.index, "Europe")
    assert europe.airports == ("CDG",)
    assert europe.continents == ("EU",)


@pytest.mark.parametrize(
    ("name", "airports"),
    [
        ("Britain", ("EDI", "LHR")),
        ("UK", ("EDI", "LHR")),
        ("England", ("LHR",)),
        ("Scotland", ("EDI",)),
        ("Heathrow", ("LHR",)),
        ("malaga", ("AGP",)),
        ("Cologne", ("CGN",)),
        ("koln", ("CGN",)),
        ("Czechia", ("PRG",)),
    ],
)
def test_places_resolve_by_the_names_people_use(name, airports):
    assert resolve_spec(WORLD, name).airports == airports


def test_whole_countries_and_continents_are_told_apart_from_other_places():
    found = resolve_spec(WORLD, "UK, Malaga, Europe, PRG")
    assert found.areas == ("GB", "Europe")
    assert found.loose_codes == ("AGP", "PRG")


def test_unknown_tokens_are_reported(app):
    resolution = resolve_spec(app.index, "SEA, Atlantis")
    assert resolution.airports == ("SEA",)
    assert resolution.unresolved == ("Atlantis",)


def test_city_names_resolve(app):
    assert resolve_spec(app.index, "Tokyo").airports == ("NRT",)
