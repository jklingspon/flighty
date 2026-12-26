import pytest

from flighty.tips.interests import Interests, load_interests, match_origin
from flighty.tips.reader import as_tip
from flighty.tips.sources import parse_bluesky, parse_page, parse_rss

FEED = """<?xml version="1.0"?>
<rss><channel>
<item><title>Delta: Los Angeles &amp;#8211; West Palm Beach, Florida. $240. Roundtrip</title>
<link>https://example.com/a</link><pubDate>Thu, 24 Dec 2026 18:00:00 +0000</pubDate></item>
<item><title>Flights from Budapest to Bali for €587</title>
<link>https://example.com/b</link></item>
</channel></rss>"""
PAGE = """<a class="x" href="https://www.secretflying.com/posts/error-fare-vancouver-tokyo">
ERROR FARE Vancouver, Canada to Tokyo, Japan for only $115 CAD one-way</a>
<a href="https://www.secretflying.com/about/">About this site and its authors</a>"""
BLUESKY = """{"feed": [{"post": {"uri": "at://did:plc:x/app.bsky.feed.post/3abc",
"record": {"createdAt": "2026-12-24T18:03:35.736Z",
"text": "#Boston to Bergen for only $410"}}}]}"""
KEYWORDS = ["Los Angeles", "San Diego", "SAN", "LAX"]


@pytest.fixture
def interests(app) -> Interests:
    for name, role, spec in (("Home", "origin", "LAX, SAN"), ("Japan", "destination", "Japan")):
        app.db.execute(
            "INSERT INTO watch_group(name, role, spec) VALUES (?, ?, ?)", (name, role, spec)
        )
    return load_interests(app)


def test_feed_items_are_parsed_and_matched(interests):
    matched, unmatched = (as_tip(item, interests, "USD") for item in parse_rss(FEED, "example.com"))
    assert matched.matched == "Los Angeles"
    assert matched.price == 240.0
    assert "West Palm Beach" in matched.title
    assert "&#" not in matched.title
    assert unmatched.matched == ""
    assert unmatched.price is None


def test_airport_codes_match_as_whole_upper_case_words():
    assert match_origin("Mistake fare SAN to Tokyo $199", KEYWORDS) == "SAN"
    assert match_origin("San Francisco to Paris", KEYWORDS) == ""
    assert match_origin("Santiago sandwiches", KEYWORDS) == ""


def test_mistake_fare_elsewhere_to_a_wanted_place_alerts_and_names_its_airports(interests):
    (item,) = parse_page(PAGE, "secretflying.com", 0)
    tip = as_tip(item, interests, "USD")
    assert tip.mistake
    assert tip.matched == ""
    assert tip.destinations == ("NRT",)
    assert tip.worth_an_alert


def test_ordinary_deal_between_other_places_is_not_alerted(interests):
    (item,) = parse_bluesky(BLUESKY, "secretflying.bsky.social")
    tip = as_tip(item, interests, "USD")
    assert item.link == "https://bsky.app/profile/secretflying.bsky.social/post/3abc"
    assert not tip.worth_an_alert
    assert tip.destinations == ()
