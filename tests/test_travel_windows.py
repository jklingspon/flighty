import pytest

from flighty.travel_windows import is_travel_time, parse_windows
from flighty.trip import Trip

SPRING_AND_SUMMER = parse_windows("2027-03-10 to 2027-03-25, 2027-06-01 to 2027-08-31")


@pytest.mark.parametrize(
    ("depart_date", "return_date", "fits"),
    [
        ("2027-03-10", "2027-03-25", True),
        ("2027-03-09", "2027-03-20", False),
        ("2027-03-20", "2027-03-26", False),
        ("2027-03-20", "2027-06-10", False),
        ("2027-08-31", "", True),
        ("2027-05-01", "", False),
    ],
)
def test_a_trip_has_to_lie_in_one_window(depart_date, return_date, fits):
    trip = Trip("LAX", "NRT", depart_date, return_date)
    assert is_travel_time(trip, SPRING_AND_SUMMER) is fits


def test_any_trip_fits_without_windows():
    assert is_travel_time(Trip("LAX", "NRT", "2027-05-01"), parse_windows(" "))


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("March", "Invalid isoformat"),
        ("2027-03-10", "not enough values"),
        ("2027-03-25 to 2027-03-10", "ends before it starts"),
    ],
)
def test_a_period_that_is_no_pair_of_dates_is_refused(text, problem):
    with pytest.raises(ValueError, match=problem):
        parse_windows(text)
