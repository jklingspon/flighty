"""Estimated carry-on fees of airlines whose cheapest fare includes only a personal item."""

from typing import Protocol

ESTIMATED_CARRY_ON_FEE_USD = {
    "NK": 55,
    "F9": 60,
    "G4": 35,
    "F8": 45,
    "Y4": 40,
    "VB": 35,
    "XP": 45,
    "SY": 35,
    "MX": 35,
    "ZG": 35,
    "N0": 45,
    "BF": 45,
    "TR": 30,
}
_FEE_BY_CARRIER_SQL = " ".join(
    f"WHEN '{carrier}' THEN {fee}" for carrier, fee in ESTIMATED_CARRY_ON_FEE_USD.items()
)
ONE_WAY_FEE_SQL = f"(CASE carrier {_FEE_BY_CARRIER_SQL} ELSE 0 END)"
CARRY_ON_FEE_SQL = f"{ONE_WAY_FEE_SQL} * (CASE return_date WHEN '' THEN 1 ELSE 2 END)"


class PricedTrip(Protocol):
    @property
    def price(self) -> float: ...

    @property
    def carrier(self) -> str | None: ...

    @property
    def return_date(self) -> str: ...


def carry_on_fee(carrier: str | None, return_date: str) -> int:
    """Estimated fee for one carry-on over the whole trip, zero when the fare includes it."""
    directions = 2 if return_date else 1
    return ESTIMATED_CARRY_ON_FEE_USD.get(carrier or "", 0) * directions


def price_with_bag(fare: PricedTrip) -> float:
    """What the trip costs a traveller with one carry-on bag."""
    return fare.price + carry_on_fee(fare.carrier, fare.return_date)
