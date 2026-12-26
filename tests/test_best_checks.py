from factories import stored_fare
from flighty.analysis.group_best import GroupBest
from flighty.providers import SearchRequest
from flighty.scan import best_checks, jobs
from stored import queued_searches, store_fare

CACHED = stored_fare(source="kiwi", return_date="2099-03-08", last_seen=1)
LIVE = stored_fare(source="google")
LONG_AGO_S = best_checks.CHECK_AGAIN_AFTER_S + 60


def finish(app, quotes: list) -> None:
    job = jobs.next_search_job(app.db)
    best_checks.record(app.db, jobs.FinishedSearch(job.tag, job.request, quotes))
    jobs.finish_job(app.db, job.id, ok=True)


def test_only_a_cached_fare_on_the_board_is_searched_live(app):
    assert best_checks.advance(app.db, [GroupBest("Tokyo", LIVE, CACHED)], max_stops=1) == 1
    assert queued_searches(app) == [
        SearchRequest(("SAN",), ("NRT",), "2099-03-01", "2099-03-08", max_stops=1)
    ]


def test_a_fare_is_not_searched_again_within_half_a_day(app):
    board = [GroupBest("Tokyo", None, CACHED)]
    best_checks.advance(app.db, board, max_stops=1)
    assert best_checks.advance(app.db, board, max_stops=1) == 0
    finish(app, [])
    assert best_checks.advance(app.db, board, max_stops=1) == 0
    app.db.execute("UPDATE job SET created_at = created_at - ?", (LONG_AGO_S,))
    assert best_checks.advance(app.db, board, max_stops=1) == 1


def test_a_trip_that_the_live_search_does_not_offer_leaves_the_board(app):
    store_fare(app, source="kiwi", return_date="2099-03-08")
    best_checks.advance(app.db, [GroupBest("Tokyo", None, CACHED)], max_stops=1)
    finish(app, [])
    assert app.db.scalar("SELECT state FROM fare") == "expired"


def test_a_trip_that_is_still_offered_keeps_its_fare(app):
    store_fare(app, source="kiwi", return_date="2099-03-08")
    best_checks.advance(app.db, [GroupBest("Tokyo", None, CACHED)], max_stops=1)
    finish(app, [object()])
    assert app.db.scalar("SELECT state FROM fare") == "live"
