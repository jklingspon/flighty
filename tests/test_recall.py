from flighty.analysis.recall import FOUND_AFTER, FOUND_FIRST, MISSED, recall_rows, summary
from flighty.clock import now

HOUR = 3600


def publish(app, link: str, destinations: str, hours_ago: int) -> None:
    posted_at = now() - hours_ago * HOUR
    app.db.execute(
        "INSERT INTO tip(source, title, link, published_at, matched, destinations, mistake, "
        "first_seen) VALUES ('blog', 'Error fare', ?, ?, 'los angeles', ?, 1, ?)",
        (link, posted_at, destinations, posted_at),
    )


def raise_collapse(app, destination: str, hours_ago: int) -> None:
    app.db.execute(
        "INSERT INTO sentinel_hit(at, origin, destination, cabin, depart_date, price, usual, "
        "reason) VALUES (?, 'LAX', ?, 'economy', '2099-01-01', 100, 900, 'test')",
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
