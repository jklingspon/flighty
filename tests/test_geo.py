import math

import pytest

from flighty.geo import AirportIndex, great_circle_km, log_km

SAN_TO_LAX_KM = 175
SAN_TO_NRT_KM = 8960


def codes(airports) -> list[str]:
    return [airport.iata for airport in airports]


def test_the_index_holds_the_stored_airports(app):
    index = AirportIndex.load(app.db)
    assert "SAN" in index
    assert "ZZZ" not in index
    assert index.get("NRT").city == "Tokyo"
    assert index.get("ZZZ") is None
    assert len(index.all()) == 8


def test_distance_follows_the_great_circle(app):
    assert app.index.distance_km("SAN", "LAX") == pytest.approx(SAN_TO_LAX_KM, abs=5)
    assert app.index.distance_km("SAN", "NRT") == pytest.approx(SAN_TO_NRT_KM, rel=0.01)
    assert app.index.distance_km("NRT", "SAN") == pytest.approx(app.index.distance_km("SAN", "NRT"))


def test_distance_to_an_unknown_airport_is_unknown(app):
    assert app.index.distance_km("SAN", "ZZZ") is None
    assert app.index.distance_km("ZZZ", "SAN") is None


def test_a_quarter_of_the_equator_is_a_quarter_of_the_circumference():
    quarter_km = great_circle_km(0.0, 0.0, 0.0, 90.0)
    assert quarter_km == pytest.approx(math.pi * 6371.0 / 2)
    assert great_circle_km(32.73, -117.19, 32.73, -117.19) == 0.0


def test_log_distance_treats_very_short_hops_as_fifty_km():
    assert log_km(10.0) == log_km(50.0) == pytest.approx(math.log(50.0))
    assert log_km(8960.0) == pytest.approx(math.log(8960.0))


def test_a_search_matches_code_city_name_and_country(app):
    assert codes(app.index.search("tokyo")) == ["NRT"]
    assert codes(app.index.search("Charles")) == ["CDG"]
    assert codes(app.index.search("france")) == ["CDG"]
    assert codes(app.index.search("  pdx ")) == ["PDX"]


def test_a_search_lists_large_airports_before_smaller_ones(app):
    assert codes(app.index.search("japan")) == ["KIX", "NRT", "OKD"]


def test_an_exact_code_comes_before_other_matches(app):
    found = codes(app.index.search("sea"))
    assert found[0] == "SEA"
    assert len(found) == len(set(found))


def test_a_search_is_cut_at_its_limit(app):
    everything = codes(app.index.search("united states"))
    assert len(everything) == 4
    assert codes(app.index.search("united states", limit=2)) == everything[:2]


def test_a_blank_or_unmatched_search_finds_nothing(app):
    assert app.index.search("   ") == []
    assert app.index.search("atlantis") == []
