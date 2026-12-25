from factories import stored_fare
from flighty.analysis.trip_length import best_by_length
from flighty.db.rows import Fare


def fare(depart: str, back: str, price: float) -> Fare:
    return stored_fare(depart_date=depart, return_date=back, price=price)


def test_lengths_near_the_best_price_are_flagged():
    fares = [
        fare("2030-03-01", "2030-03-08", 500.0),
        fare("2030-03-02", "2030-03-09", 520.0),
        fare("2030-03-01", "2030-03-11", 510.0),
        fare("2030-03-01", "2030-03-15", 700.0),
    ]
    options = {option.nights: option for option in best_by_length(fares)}
    assert options[7].price == 500.0
    assert options[7].well_priced
    assert options[10].well_priced
    assert not options[14].well_priced
