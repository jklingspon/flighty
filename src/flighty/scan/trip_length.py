"""Round-trip lengths for scans, drawn evenly on a log scale to cover short and long trips."""

import math
import random

from flighty.config import Settings

SWEEP_LENGTHS = (3, 7, 14, 28)


def sample_nights(settings: Settings) -> int:
    shortest, longest = _bounds(settings)
    drawn = math.exp(random.uniform(math.log(shortest), math.log(longest + 1)))
    return min(longest, int(drawn))


def sweep_lengths(settings: Settings) -> list[int]:
    shortest, longest = _bounds(settings)
    within = [nights for nights in SWEEP_LENGTHS if shortest <= nights <= longest]
    return within or [shortest]


def _bounds(settings: Settings) -> tuple[int, int]:
    shortest = max(1, settings.get("trip.min_nights"))
    return shortest, max(shortest, settings.get("trip.max_nights"))
