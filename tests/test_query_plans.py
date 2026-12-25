import re
from functools import partial

import pytest

from flighty.api.best_now import best_now_board
from flighty.api.boards import radar_board
from flighty.api.deal_board import deal_board
from flighty.api.route_detail import route_detail
from flighty.api.status import QUEUED_JOBS_BY_TAG
from flighty.geo.groups import seed_default_groups
from flighty.providers import Quote, SearchRequest
from flighty.scan import ingest, jobs
from flighty.scan.ingest import ingest_quotes

LARGE_TABLES = ("fare", "observation", "job")
FULL_SCAN = re.compile(rf"^SCAN ({'|'.join(LARGE_TABLES)})\b")
READS_A_LARGE_TABLE = re.compile(rf"\b(FROM|JOIN|INTO|UPDATE) ({'|'.join(LARGE_TABLES)})\b")
USUAL_USD = 600.0
HOME = ["SAN", "LAX"]


def one_way(origin: str, price: float, depart: str) -> Quote:
    return Quote(origin, "NRT", depart, "", price, 0, "NK", 620, "", "google")


def round_trip(origin: str, price: float, depart: str) -> Quote:
    return Quote(origin, "NRT", depart, "2099-05-20", price, 0, "NK", 620, "", "google")


@pytest.fixture
def tracked(app):
    """An app with home groups, usual prices on two routes and a deal on each."""
    seed_default_groups(app.db)
    days = [f"2099-04-{day:02d}" for day in range(1, 13)]
    for origin in HOME:
        ingest_quotes(app, [one_way(origin, USUAL_USD + int(day[-2:]), day) for day in days])
        ingest_quotes(app, [round_trip(origin, 2 * USUAL_USD + int(day[-2:]), day) for day in days])
    ingest_quotes(app, [one_way("SAN", 330.0, "2099-03-01"), one_way("LAX", 300.0, "2099-03-02")])
    return app


def statements_run_by(app, call) -> list[str]:
    statements: list[str] = []
    app.db.conn.set_trace_callback(statements.append)
    try:
        call()
    finally:
        app.db.conn.set_trace_callback(None)
    return [statement for statement in statements if READS_A_LARGE_TABLE.search(statement)]


def plan_steps(app, statement: str) -> list[str]:
    return [step["detail"] for step in app.db.query(f"EXPLAIN QUERY PLAN {statement}")]


def statement_plan(app, call, marker: str) -> list[str]:
    """The plan of the one statement of the call whose text holds the marker."""
    (statement,) = [found for found in statements_run_by(app, call) if marker in found]
    return plan_steps(app, statement)


def full_scans(app, call) -> list[tuple[str, str]]:
    """Each statement of the call that reads a large table from end to end, with that step."""
    statements = statements_run_by(app, call)
    assert statements
    return [
        (statement, step)
        for statement in statements
        for step in plan_steps(app, statement)
        if FULL_SCAN.match(step)
    ]


def test_a_scan_of_a_large_table_is_recognised(tracked):
    def count_fares_by_carrier() -> None:
        tracked.db.query("SELECT carrier, COUNT(*) FROM fare GROUP BY carrier")

    (found,) = full_scans(tracked, count_fares_by_carrier)
    assert found[1].startswith("SCAN fare")


def test_the_next_job_is_found_through_the_queue_index_in_queue_order(app):
    jobs.enqueue_search(app.db, SearchRequest(("SAN",), ("NRT",), "2099-03-01", ""), 5.0, "one")
    steps = plan_steps(app, jobs.NEXT_QUEUED.replace("?", "'search'"))
    assert steps == ["SEARCH job USING INDEX job_next (state=? AND kind=?)"]
    assert full_scans(app, partial(jobs.next_search_job, app.db)) == []


def test_a_fare_is_upserted_on_the_primary_key_of_its_table(tracked):
    key = [column["name"] for column in tracked.db.query("PRAGMA table_info(fare)") if column["pk"]]
    assert f"ON CONFLICT({', '.join(key)})" in ingest.STORE_FARE
    first_seen = tracked.db.scalar("SELECT first_seen FROM fare WHERE depart_date = '2099-03-01'")
    ingest_quotes(tracked, [one_way("SAN", 310.0, "2099-03-01")])
    stored = tracked.db.query(
        "SELECT price, first_seen FROM fare WHERE origin = 'SAN' AND depart_date = '2099-03-01'"
    )
    assert [tuple(fare) for fare in stored] == [(310.0, first_seen)]


def test_ingest_reads_no_large_table_from_end_to_end(tracked):
    batch = [one_way("SAN", 590.0, "2099-06-01"), round_trip("LAX", 1190.0, "2099-06-02")]
    assert full_scans(tracked, partial(ingest_quotes, tracked, batch)) == []


def test_the_cheaper_home_airport_is_found_through_the_index_of_live_prices(tracked):
    steps = "\n".join(statement_plan(tracked, partial(deal_board, tracked, "active", 200), "cheap"))
    assert "SEARCH cheap USING COVERING INDEX fare_live_price (origin=? AND destination=?)" in steps
    assert "USE TEMP B-TREE" not in steps


def test_queued_jobs_are_counted_by_tag_within_the_index_of_queued_jobs(app):
    jobs.enqueue_search(app.db, SearchRequest(("SAN",), ("NRT",), "2099-03-01", ""), 5.0, "one")
    steps = plan_steps(app, QUEUED_JOBS_BY_TAG.replace("?", "10"))
    assert steps[0] == "SCAN job USING COVERING INDEX job_queued_tag"


def test_the_deal_board_reads_no_large_table_from_end_to_end(tracked):
    assert len(deal_board(tracked, "active", 200)) == 2
    assert full_scans(tracked, partial(deal_board, tracked, "active", 200)) == []


@pytest.mark.parametrize("kind", ["rt", "ow"])
def test_the_radar_reads_no_large_table_from_end_to_end(tracked, kind):
    assert radar_board(tracked, HOME, kind)
    assert full_scans(tracked, partial(radar_board, tracked, HOME, kind)) == []


def test_best_now_reads_no_large_table_from_end_to_end(tracked):
    assert any(best.trips for best in best_now_board(tracked))
    assert full_scans(tracked, partial(best_now_board, tracked)) == []


def test_the_route_page_reads_no_large_table_from_end_to_end(tracked):
    assert route_detail(tracked, "SAN", "NRT").one_ways
    assert full_scans(tracked, partial(route_detail, tracked, "SAN", "NRT")) == []
