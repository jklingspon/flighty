from flighty.trip import ONE_WAY, ROUND_TRIP, Trip, kind_of


def test_a_trip_without_a_return_date_is_a_one_way_without_nights():
    one_way = Trip("SAN", "NRT", "2099-03-01")
    assert one_way.kind == ONE_WAY
    assert one_way.nights is None
    assert one_way.cabin == "economy"


def test_a_round_trip_counts_its_nights():
    round_trip = Trip("SAN", "NRT", "2099-02-26", "2099-03-05")
    assert round_trip.kind == ROUND_TRIP
    assert round_trip.nights == 7


def test_a_same_day_return_is_a_round_trip_of_no_nights():
    day_trip = Trip("SAN", "LAX", "2099-03-01", "2099-03-01")
    assert (day_trip.kind, day_trip.nights) == (ROUND_TRIP, 0)


def test_the_outbound_of_a_round_trip_is_the_same_departure_one_way():
    round_trip = Trip("SAN", "NRT", "2099-03-01", "2099-03-08", "business")
    assert round_trip.outbound == Trip("SAN", "NRT", "2099-03-01", "", "business")
    assert round_trip.outbound.outbound == round_trip.outbound


def test_the_kind_follows_from_the_return_date():
    assert (kind_of(""), kind_of("2099-03-08")) == ("ow", "rt")
