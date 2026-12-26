"""Estimated carry-on fees of airlines whose cheapest fare includes only a personal item."""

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


def carry_on_fee(carrier: str | None, return_date: str) -> int:
    """Estimated fee for one carry-on over the whole trip, zero when the fare includes it."""
    directions = 2 if return_date else 1
    return ESTIMATED_CARRY_ON_FEE_USD.get(carrier or "", 0) * directions
