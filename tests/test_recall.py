from flighty.analysis.recall import FOUND_AFTER, FOUND_FIRST, MISSED, recall_rows, summary
from flighty.clock import now
from stored import store_row

HOUR = 3600


def publish(app, link: str, destinations: str, hours_ago: int, **fields: str | float) -> None:
    posted_at = now() - hours_ago * HOUR
    title, price = fields.get("title", "Error fare"), fields.get("price")
    app.db.execute(
        "INSERT INTO tip(source, title, price, link, published_at, matched, destinations, mistake, "
        "first_seen) VALUES ('blog', ?, ?, ?, ?, 'los angeles', ?, 1, ?)",
        (title, price, link, posted_at, destinations, posted_at),
    )


def raise_collapse(app, destination: str, hours_ago: int) -> None:
    app.db.execute(
        "INSERT INTO sentinel_hit(at, origin, destination, cabin, depart_date, price, usual, "
        "reason, confirmed_one_way) "
        "VALUES (?, 'LAX', ?, 'economy', '2099-01-01', 100, 900, 'test', 110)",
        (now() - hours_ago * HOUR, destination),
    )


def test_each_published_deal_is_judged_against_own_detections(app):
    publish(app, "https://blog/tokyo", "NRT,KIX", hours_ago=10)
    publish(app, "https://blog/paris", "CDG", hours_ago=10)
    publish(app, "https://blog/seattle", "SEA", hours_ago=10)
    raise_collapse(app, "KIX", hours_ago=12)
    raise_collapse(app, "CDG", hours_ago=9)
    outcomes = {row.link: row.outcome for row in recall_rows(app.db)}
    assert outcomes == {
        "https://blog/tokyo": FOUND_FIRST,
        "https://blog/paris": FOUND_AFTER,
        "https://blog/seattle": MISSED,
    }
    assert summary(recall_rows(app.db)) == {FOUND_FIRST: 1, FOUND_AFTER: 1, MISSED: 1}


def outcome_of_only_tip(app) -> str:
    (row,) = recall_rows(app.db)
    return row.outcome


def test_a_find_of_the_other_trip_type_does_not_answer_the_post(app):
    raise_collapse(app, "NRT", hours_ago=12)
    publish(app, "https://blog/a", "NRT", hours_ago=10, title="Los Angeles to Tokyo roundtrip")
    assert outcome_of_only_tip(app) == MISSED


def test_a_find_far_above_the_published_price_does_not_answer_the_post(app):
    raise_collapse(app, "NRT", hours_ago=12)
    publish(app, "https://blog/a", "NRT", hours_ago=10, price=60.0)
    assert outcome_of_only_tip(app) == MISSED


def test_a_deal_that_no_live_search_confirmed_does_not_answer_the_post(app):
    publish(app, "https://blog/a", "NRT", hours_ago=10)
    deal = {
        "origin": "LAX",
        "destination": "NRT",
        "kind": "rt",
        "depart_date": "2099-03-01",
        "price": 300.0,
        "expected": 900.0,
        "z": -3.0,
        "tier": "deal",
        "state": "candidate",
        "source": "kiwi",
        "created_at": now() - 11 * HOUR,
        "next_verify_at": 0,
        "verify_interval_s": 1800,
    }
    store_row(app, "deal", **deal)
    assert outcome_of_only_tip(app) == MISSED
    app.db.execute("UPDATE deal SET verified_at = created_at + 600")
    assert outcome_of_only_tip(app) == FOUND_FIRST
