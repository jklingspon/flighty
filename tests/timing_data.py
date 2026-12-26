"""Synthetic observations of one route whose price depends on the days before departure."""

import math
import random
from datetime import timedelta

from flighty.clock import now, today

ROUTE_LEVEL = 600.0
CHEAPEST_LEAD = 60
OBSERVATIONS = 4000


def synthetic_price(lead_days: int, rng: random.Random) -> float:
    """Cheapest near 60 days out, dearer both close in and far out."""
    penalty = 0.35 * abs(math.log(lead_days / CHEAPEST_LEAD))
    return ROUTE_LEVEL * math.exp(penalty + rng.gauss(0, 0.04))


def seed_observations(app, count: int = OBSERVATIONS) -> None:
    rng = random.Random(7)
    rows = []
    for _ in range(count):
        lead = rng.randint(3, 300)
        seen_day = today() - timedelta(days=rng.randint(0, 90))
        depart = seen_day + timedelta(days=lead)
        seen_at = now() - (today() - seen_day).days * 86400
        price = synthetic_price(lead, rng)
        rows.append({"seen_at": seen_at, "depart_date": depart.isoformat(), "price": price})
    app.db.executemany(
        "INSERT INTO observation(seen_at, source, origin, destination, depart_date, price, stops) "
        "VALUES (:seen_at, 'google', 'SAN', 'NRT', :depart_date, :price, 1)",
        rows,
    )
    know_level(app)


def know_level(app) -> None:
    app.db.execute(
        "INSERT INTO route_stat VALUES ('SAN', 'NRT', 'ow', ?1, ?2, ?2, 0.1, 400, ?3)",
        (OBSERVATIONS, math.log(ROUTE_LEVEL), now()),
    )
