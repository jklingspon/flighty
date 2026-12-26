"""Live searches for the best fare of each group when a cached source reported it."""

from flighty.analysis.group_best import GroupBest
from flighty.clock import SECONDS_PER_HOUR, now
from flighty.db import Database
from flighty.db.rows import Fare
from flighty.providers import LIVE_SOURCE, SearchRequest
from flighty.scan import jobs
from flighty.scan.jobs import FinishedSearch
from flighty.trip import ECONOMY

BEST_TAG = "best:"
BEST_PRIORITY = 4.6
CHECK_AGAIN_AFTER_S = 12 * SECONDS_PER_HOUR
EXPIRE_FARE = (
    "UPDATE fare SET state = 'expired' WHERE origin = ? AND destination = ? "
    "AND depart_date = ? AND return_date = ? AND source != ?"
)


def advance(db: Database, bests: list[GroupBest], max_stops: int) -> int:
    """Queues a live search for each cached fare on the board and returns how many it queued."""
    on_board = [fare for best in bests for fare in (best.one_way, best.round_trip) if fare]
    unconfirmed = [fare for fare in on_board if _needs_check(db, fare)]
    for fare in unconfirmed:
        request = SearchRequest(
            (fare.origin,), (fare.destination,), fare.depart_date, fare.return_date, max_stops
        )
        jobs.enqueue_search(db, request, BEST_PRIORITY, _tag(fare))
    return len(unconfirmed)


def record(db: Database, search: FinishedSearch) -> None:
    """Drops the cached fare from the board when the live search does not offer the trip."""
    if search.tag.startswith(BEST_TAG) and not search.quotes:
        trip = search.tag.removeprefix(BEST_TAG).split("|")
        db.execute(EXPIRE_FARE, (*trip, LIVE_SOURCE))


def _needs_check(db: Database, fare: Fare) -> bool:
    if fare.source == LIVE_SOURCE or fare.cabin != ECONOMY:
        return False
    return not jobs.was_queued_since(db, _tag(fare), now() - CHECK_AGAIN_AFTER_S)


def _tag(fare: Fare) -> str:
    return BEST_TAG + "|".join((fare.origin, fare.destination, fare.depart_date, fare.return_date))
