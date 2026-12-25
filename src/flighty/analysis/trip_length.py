"""Well-priced trip lengths for one route from its round-trip fares."""

from dataclasses import dataclass

from flighty.db.rows import Fare

NEAR_BEST_SHARE = 0.05


@dataclass(frozen=True)
class LengthOption:
    nights: int
    price: float
    depart_date: str
    return_date: str
    well_priced: bool


def best_by_length(round_trips: list[Fare]) -> list[LengthOption]:
    """Cheapest fare per trip length, flagged when within 5 percent of the overall best."""
    cheapest: dict[int, Fare] = {}
    for fare in round_trips:
        nights = fare.trip.nights
        if nights not in cheapest or fare.price < cheapest[nights].price:
            cheapest[nights] = fare
    if not cheapest:
        return []
    ceiling = min(fare.price for fare in cheapest.values()) * (1 + NEAR_BEST_SHARE)
    return [
        LengthOption(
            nights=nights,
            price=fare.price,
            depart_date=fare.depart_date,
            return_date=fare.return_date,
            well_priced=fare.price <= ceiling,
        )
        for nights, fare in sorted(cheapest.items())
    ]
