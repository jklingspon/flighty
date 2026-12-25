from flighty.analysis.insight import store_insight, trip_histories, typical_range
from flighty.providers import PriceInsight, Quote
from flighty.providers.google import parse_insight

HISTORY = ((1792911600, 920.0), (1792998000, 918.0))
INSIGHT = PriceInsight(994.0, 780.0, 1500.0, HISTORY)
PAYLOAD_PART = [
    2,
    [None, 994],
    [None, 994],
    [None, -1],
    [None, 780],
    [None, 1500],
    1,
    None,
    None,
    None,
    [[[1792911600000, 920], [1792998000000, 918]]],
]


def tokyo_quote(price: float) -> Quote:
    return Quote("LAX", "NRT", "2099-03-09", "2099-03-19", price, 0, "ZG", 700, "", "google")


def test_insight_is_read_from_the_page_payload():
    payload = [None] * 5 + [PAYLOAD_PART]
    assert parse_insight(payload) == INSIGHT
    assert parse_insight([None] * 6) is None


def test_insight_sets_the_route_baseline_and_counts_as_history(app):
    assert store_insight(app.db, tokyo_quote(994.0), INSIGHT)
    assert typical_range(app.db, "LAX", "NRT", "rt") == (780.0, 1500.0)
    score = app.scorer.score("LAX", "NRT", "rt", 500.0)
    assert 1050 < score.expected < 1110
    assert score.z < -2
    assert score.history >= 8


def test_insight_for_another_price_is_not_attributed_to_the_quote(app):
    assert not store_insight(app.db, tokyo_quote(1200.0), INSIGHT)
    assert typical_range(app.db, "LAX", "NRT", "rt") is None


def test_trip_history_is_kept_per_date_pair(app):
    store_insight(app.db, tokyo_quote(994.0), INSIGHT)
    histories = trip_histories(app.db, "LAX", "NRT")
    assert histories == {("2099-03-09", "2099-03-19"): list(HISTORY)}
    assert trip_histories(app.db, "NRT", "LAX") == {}
