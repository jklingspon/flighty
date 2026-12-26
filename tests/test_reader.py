from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import pytest
from curl_cffi.requests.exceptions import ConnectionError as SourceUnreachable
from curl_cffi.requests.exceptions import HTTPError

from flighty.tips import sources
from flighty.tips.reader import Tip, pull_tips

DEALS = "https://deals.invalid/feed/"
MORE_DEALS = "https://more-deals.invalid/feed/"
NEWS = "https://news.invalid/feed/"
POSTS = "https://posts.invalid/errorfare/"
HANDLE = "fares.bsky.social"
BLUESKY_ADDRESS = f"{sources.BLUESKY_FEED}?actor={HANDLE}&limit=30&filter=posts_no_replies"
NO_SOURCES = {"tips.feeds": "", "tips.pages": "", "tips.bluesky": "", "tips.news_feeds": ""}
STALE_AGE_H = 13
POST_PAGE = '<a href="https://posts.invalid/posts/tokyo">ERROR FARE San Diego to Tokyo for $115</a>'


class Page:
    def __init__(self, text: str = "", status_code: int = 200):
        self.text = text
        self.status_code = status_code
        self.headers = {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise HTTPError(f"HTTP Error {self.status_code}")


class Web:
    def __init__(self):
        self.pages = {}
        self.visited = []

    def get(self, url: str, **options) -> Page:
        self.visited.append(url)
        if url not in self.pages:
            raise SourceUnreachable(f"could not resolve {url}")
        return self.pages[url]


@pytest.fixture
def web(app, monkeypatch):
    web = Web()
    monkeypatch.setattr(sources.requests, "get", web.get)
    app.settings.update(NO_SOURCES)
    app.db.execute("INSERT INTO watch_group(name, role, spec) VALUES ('Home', 'origin', 'SAN')")
    app.db.execute(
        "INSERT INTO watch_group(name, role, spec) VALUES ('Japan', 'destination', 'Japan')"
    )
    return web


def entry(title: str, link: str, age_h: float = 0.0) -> str:
    written = format_datetime(datetime.now(UTC) - timedelta(hours=age_h))
    return f"<item><title>{title}</title><link>{link}</link><pubDate>{written}</pubDate></item>"


def feed(*entries: str) -> Page:
    return Page(f"<rss><channel>{''.join(entries)}</channel></rss>")


def bluesky_post(text: str) -> Page:
    written = datetime.now(UTC).isoformat()
    record = f'{{"createdAt": "{written}", "text": "{text}"}}'
    post = f'{{"uri": "at://did:plc:x/app.bsky.feed.post/3abc", "record": {record}}}'
    return Page(f'{{"feed": [{{"post": {post}}}]}}')


def stored_titles(app) -> list[str]:
    return [row["title"] for row in app.db.query("SELECT title FROM tip ORDER BY id")]


def test_nothing_is_fetched_while_tips_are_switched_off(app, web):
    app.settings.update({"tips.enabled": False, "tips.feeds": DEALS})
    assert pull_tips(app) == []
    assert web.visited == []


def test_a_deal_from_a_home_airport_is_stored_and_returned_once(app, web):
    app.settings.update({"tips.feeds": DEALS})
    web.pages[DEALS] = feed(entry("San Diego to Lima for $1,250", "https://deals.invalid/lima"))
    (tip,) = pull_tips(app)
    assert tip.matched == "San Diego"
    assert tip.price == 1250.0
    assert tip.id == app.db.scalar("SELECT id FROM tip")
    assert pull_tips(app) == []
    assert stored_titles(app) == ["San Diego to Lima for $1,250"]


def test_a_deal_between_other_places_is_stored_and_kept_quiet(app, web):
    app.settings.update({"tips.feeds": DEALS})
    web.pages[DEALS] = feed(entry("Boston to Bergen for $410", "https://deals.invalid/bergen"))
    assert pull_tips(app) == []
    assert stored_titles(app) == ["Boston to Bergen for $410"]


def test_a_deal_from_elsewhere_to_a_wanted_place_is_returned_for_a_price_check(app, web):
    app.settings.update({"tips.feeds": DEALS})
    web.pages[DEALS] = feed(entry("Boston to Tokyo for $410", "https://deals.invalid/tokyo"))
    (tip,) = pull_tips(app)
    assert tip.destinations == ("NRT",)
    assert not tip.worth_an_alert
    assert app.db.scalar("SELECT destinations FROM tip") == "NRT"


def test_news_feeds_contribute_only_their_mistake_fares(app, web):
    app.settings.update({"tips.news_feeds": NEWS})
    web.pages[NEWS] = feed(
        entry("San Diego airport opens a new lounge", "https://news.invalid/lounge"),
        entry("Mistake fare: Boston to Japan for $210", "https://news.invalid/japan"),
    )
    (tip,) = pull_tips(app)
    assert tip.mistake
    assert tip.worth_an_alert
    assert stored_titles(app) == ["Mistake fare: Boston to Japan for $210"]
    assert app.db.scalar("SELECT mistake FROM tip") == 1


def test_an_item_published_half_a_day_ago_is_stored_and_no_longer_returned(app, web):
    app.settings.update({"tips.feeds": DEALS})
    link = "https://deals.invalid/tokyo"
    web.pages[DEALS] = feed(entry("San Diego to Tokyo for $410", link, age_h=STALE_AGE_H))
    assert pull_tips(app) == []
    assert stored_titles(app) == ["San Diego to Tokyo for $410"]


def test_a_deal_that_a_second_source_repeats_is_returned_once(app, web):
    app.settings.update({"tips.feeds": f"{DEALS}, {MORE_DEALS}"})
    web.pages[DEALS] = feed(entry("San Diego to Tokyo for $410", "https://deals.invalid/tokyo"))
    web.pages[MORE_DEALS] = feed(
        entry("Fly SAN to Tokyo, only $410", "https://more-deals.invalid/tokyo"),
        entry("San Diego to Tokyo, Japan for $410 roundtrip", "https://more-deals.invalid/same"),
        entry("San Diego to Tokyo for $390", "https://more-deals.invalid/cheaper"),
    )
    returned = [tip.title for tip in pull_tips(app)]
    assert "San Diego to Tokyo, Japan for $410 roundtrip" not in returned
    assert "San Diego to Tokyo for $390" in returned
    assert app.db.scalar("SELECT COUNT(*) FROM tip") == 4


def test_a_mistake_fare_to_a_home_airport_from_abroad_is_kept_quiet(app, web):
    app.settings.update({"tips.feeds": DEALS})
    title = "ERROR FARE: Paris, France to San Diego, USA for only $198 roundtrip"
    web.pages[DEALS] = feed(entry(title, "https://deals.invalid/inbound"))
    assert pull_tips(app) == []


def test_link_texts_that_name_no_deal_are_dropped(app, web):
    app.settings.update({"tips.feeds": DEALS})
    web.pages[DEALS] = feed(entry("roundtrip", "https://deals.invalid/tokyo"))
    pull_tips(app)
    assert stored_titles(app) == []


def test_a_deal_reported_as_over_is_not_returned(app, web):
    app.settings.update({"tips.feeds": DEALS})
    web.pages[DEALS] = feed(entry("EXPIRED San Diego to Tokyo $410", "https://deals.invalid/t"))
    assert pull_tips(app) == []


def test_a_link_carried_by_two_feeds_is_stored_once(app, web):
    app.settings.update({"tips.feeds": f"{DEALS}, {MORE_DEALS}"})
    link = "https://deals.invalid/tokyo"
    web.pages[DEALS] = feed(entry("San Diego to Tokyo for $410", link))
    web.pages[MORE_DEALS] = feed(entry("Repost: San Diego to Tokyo for $410", link))
    (tip,) = pull_tips(app)
    assert tip.title == "San Diego to Tokyo for $410"
    assert app.db.scalar("SELECT COUNT(*) FROM tip") == 1


def test_deal_pages_and_bluesky_accounts_are_read_beside_the_feeds(app, web):
    app.settings.update({"tips.pages": POSTS, "tips.bluesky": HANDLE})
    web.pages[POSTS] = Page(POST_PAGE)
    web.pages[BLUESKY_ADDRESS] = bluesky_post("San Diego to Osaka for only $380")
    from_bluesky = pull_tips(app)
    assert [tip.source for tip in from_bluesky] == [HANDLE]
    assert sorted(row["source"] for row in app.db.query("SELECT source FROM tip")) == [
        HANDLE,
        "posts.invalid",
    ]


@pytest.mark.parametrize(
    "broken",
    [
        {},
        {MORE_DEALS: Page(status_code=503)},
        {MORE_DEALS: Page("<rss><channel><item>")},
        {BLUESKY_ADDRESS: Page("not json")},
        {BLUESKY_ADDRESS: Page('{"cursor": "end"}')},
    ],
    ids=["unreachable", "server error", "malformed feed", "malformed json", "feedless json"],
)
def test_a_source_that_fails_is_skipped_and_the_others_are_still_read(app, web, broken):
    app.settings.update({"tips.feeds": f"{MORE_DEALS}, {DEALS}", "tips.bluesky": HANDLE})
    web.pages[BLUESKY_ADDRESS] = bluesky_post("Boston to Bergen for only $410")
    web.pages[DEALS] = feed(entry("San Diego to Tokyo for $410", "https://deals.invalid/tokyo"))
    web.pages.update(broken)
    (tip,) = pull_tips(app)
    assert tip.title == "San Diego to Tokyo for $410"
    assert web.visited == [MORE_DEALS, DEALS, BLUESKY_ADDRESS]


@pytest.mark.parametrize(
    ("tip", "reason"),
    [
        (Tip("s", "t", "l", 0, None, "San Diego"), "deal from San Diego"),
        (Tip("s", "t", "l", 0, None, "", ("NRT", "KIX"), True), "mistake fare to NRT, KIX"),
        (Tip("s", "t", "l", 0, None, "SAN", ("NRT",), True), "mistake fare from SAN to NRT"),
    ],
)
def test_the_reason_for_an_alert_names_the_fare_its_origin_and_its_destinations(tip, reason):
    assert tip.reason == reason
