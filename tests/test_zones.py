import pytest

from flighty.geo.zones import departure_zone


@pytest.mark.parametrize(
    ("iata", "day", "zone"),
    [
        ("MAN", "2026-12-31", "GMT"),
        ("MAN", "2027-07-01", "BST"),
        ("LAX", "2026-12-31", "PST"),
        ("LAX", "2027-07-01", "PDT"),
        ("GRU", "2027-07-01", "UTC-3"),
        ("KTM", "2027-07-01", "UTC+5:45"),
        ("PDL", "2027-07-01", "UTC"),
        ("BOT", "2027-07-01", ""),
        ("LAX", "", ""),
    ],
)
def test_a_departure_carries_the_zone_of_its_airport_on_that_day(iata, day, zone):
    assert departure_zone(iata, day) == zone
