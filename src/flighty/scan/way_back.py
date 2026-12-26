"""One-way fares home, so a one-way out can be priced as a full trip on two tickets."""

from flighty.bags import ONE_WAY_FEE_SQL
from flighty.clock import SECONDS_PER_DAY, days_later, now, today
from flighty.db import Database, named, upsert_into
from flighty.db.rows import WayBack
from flighty.providers import SearchRequest, cheapest
from flighty.scan import jobs
from flighty.scan.jobs import FinishedSearch
from flighty.trip import Trip

WAY_BACK_TAG = "back:"
WAY_BACK_PRIORITY = 4.5
STAYS_NIGHTS = (4, 7)
LONGEST_STAY_NIGHTS = 21
REPRICE_AFTER_S = SECONDS_PER_DAY
PRICE_HOLDS_S = 3 * SECONDS_PER_DAY
STORE_WAY_BACK = upsert_into(WayBack.TABLE, WayBack.column_names(), key=("away", "back_date"))


def advance(
    db: Database, one_ways: list[Trip], home_airports: tuple[str, ...], max_stops: int
) -> int:
    """Queues a search home from each one-way's destination, a few nights after it lands."""
    queued = 0
    with db.transaction():
        for one_way in one_ways:
            for nights in STAYS_NIGHTS:
                back_date = days_later(one_way.depart_date, nights)
                queued += _enqueue(db, one_way.destination, back_date, home_airports, max_stops)
    return queued


def record(db: Database, search: FinishedSearch) -> None:
    """Stores the cheapest fare home found for one place and date."""
    if not search.tag.startswith(WAY_BACK_TAG):
        return
    away, back_date = search.tag.removeprefix(WAY_BACK_TAG).split("|")
    best = cheapest(search.quotes)
    way_back = WayBack(
        away=away,
        back_date=back_date,
        price=best.price if best else None,
        home=best.destination if best else "",
        carrier=best.carrier if best else None,
        t_depart=best.t_depart if best else "",
        flight_numbers=best.flight_numbers if best else "",
        link=best.link if best else "",
        searched_at=now(),
    )
    db.execute(STORE_WAY_BACK, named(way_back))


def is_way_back(tag: str) -> bool:
    return tag.startswith(WAY_BACK_TAG)


def cheapest_after(db: Database, away: str, depart_date: str) -> WayBack | None:
    """The cheapest known fare home within three weeks of the outbound flight."""
    return db.select_one(
        WayBack,
        f"SELECT {WayBack.columns()} FROM way_back WHERE away = ? AND price IS NOT NULL "
        "AND back_date > ? AND back_date <= ? AND searched_at >= ? "
        f"ORDER BY price + {ONE_WAY_FEE_SQL} LIMIT 1",
        (
            away,
            depart_date,
            days_later(depart_date, LONGEST_STAY_NIGHTS),
            now() - PRICE_HOLDS_S,
        ),
    )


def forget_stale(db: Database) -> None:
    """Drops fares home whose date has passed."""
    db.execute("DELETE FROM way_back WHERE back_date < ?", (today().isoformat(),))


def _enqueue(
    db: Database, away: str, back_date: str, home_airports: tuple[str, ...], max_stops: int
) -> bool:
    """True when the search was queued, which a queued or freshly priced date is not."""
    tag = f"{WAY_BACK_TAG}{away}|{back_date}"
    is_fresh = db.scalar(
        "SELECT 1 FROM way_back WHERE away = ? AND back_date = ? AND searched_at > ?",
        (away, back_date, now() - REPRICE_AFTER_S),
    )
    if is_fresh or jobs.is_queued(db, tag):
        return False
    request = SearchRequest((away,), home_airports, back_date, "", max_stops)
    jobs.enqueue_search(db, request, WAY_BACK_PRIORITY, tag)
    return True
