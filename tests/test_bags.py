import pytest

from flighty.analysis.bags import ESTIMATED_CARRY_ON_FEE_USD, carry_on_fee


def test_a_round_trip_pays_the_carry_on_fee_in_both_directions():
    assert carry_on_fee("NK", "") == 55
    assert carry_on_fee("NK", "2099-03-08") == 110


@pytest.mark.parametrize("carrier", ["NH", "", None])
def test_an_airline_that_includes_a_carry_on_or_is_unknown_costs_nothing(carrier):
    assert carry_on_fee(carrier, "") == 0
    assert carry_on_fee(carrier, "2099-03-08") == 0


def test_every_listed_airline_charges_a_fee():
    assert all(fee > 0 for fee in ESTIMATED_CARRY_ON_FEE_USD.values())
