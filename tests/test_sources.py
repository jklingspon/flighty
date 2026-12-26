import pytest
from curl_cffi.requests.exceptions import HTTPError

from flighty.clock import now
from flighty.tips import sources
from flighty.tips.sources import BACKLOG_AGE_S, FIRST_PAUSE_S, MAX_PAUSE_S, Fetcher, Item

FEED_URL = "https://www.theflightdeal.com/feed/"
PAGE_URL = "https://www.secretflying.com/errorfare/"
HANDLE = "secretflying.bsky.social"
MAX_CLOCK_DRIFT_S = 60
FEED = """<?xml version="1.0"?>
<rss><channel>
<item><title>San Diego to Tokyo for $420</title>
<link>https://www.theflightdeal.com/posts/tokyo</link>
<pubDate>Thu, 24 Dec 2026 18:00:00 +0000</pubDate></item>
<item><title>A post that lost its link</title></item>
<item><title>Seattle to Paris for $380</title>
<link> https://www.theflightdeal.com/posts/paris </link>
<pubDate>some time last week</pubDate></item>
</channel></rss>"""
ESCAPED_POST = """<a class="x" href="https://www.secretflying.com/posts/osaka">
ERROR FARE   San Diego to Tokyo &amp; Osaka for only $115</a>"""
PAGE = """<a href="https://www.secretflying.com/posts/error-fare-tokyo">ERROR FARE San Diego</a>
<a href="https://www.secretflying.com/posts/error-fare-tokyo">ERROR FARE San Diego to Tokyo</a>
<a href="https://www.secretflying.com/posts/error-fare-tokyo">   roundtrip   </a>
<a href="https://www.secretflying.com/posts/short">Read more</a>
<a href="https://www.secretflying.com/about/">About this site and its authors</a>"""
BLUESKY = """{"feed": [{"post": {"uri": "at://did:plc:x/app.bsky.feed.post/3abc",
"record": {"createdAt": "2026-12-24T18:03:35.736Z",
"text": "Los Angeles to Osaka\\nfor only $410"}}}]}"""


class Page:
    def __init__(self, text: str = "", status_code: int = 200, headers: dict | None = None):
        self.text = text
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise HTTPError(f"HTTP Error {self.status_code}")


class Web:
    def __init__(self):
        self.pages = {}
        self.visits = []

    def get(self, url: str, **options) -> Page:
        self.visits.append({"url": url, "headers": options["headers"]})
        return self.pages[url]


@pytest.fixture
def web(monkeypatch):
    web = Web()
    monkeypatch.setattr(sources.requests, "get", web.get)
    return web


def refused_visit(fetcher: Fetcher, url: str) -> None:
    with pytest.raises(HTTPError):
        fetcher.changed_text(url)


def make_due(app, url: str) -> None:
    app.db.execute("UPDATE feed_state SET next_visit_at = 0 WHERE url = ?", (url,))


def pause_left_s(app, url: str) -> int:
    return app.db.scalar("SELECT next_visit_at FROM feed_state WHERE url = ?", (url,)) - now()


def age_s(item: Item) -> int:
    return now() - item.published_at


def test_a_first_visit_asks_unconditionally_and_returns_the_text(app, web):
    web.pages[FEED_URL] = Page(FEED)
    assert Fetcher(app.db).changed_text(FEED_URL) == FEED
    assert web.visits == [{"url": FEED_URL, "headers": {}}]


def test_a_later_visit_asks_only_for_what_changed_since_the_last_one(app, web):
    validators = {"etag": '"v1"', "last-modified": "Thu, 24 Dec 2026 18:00:00 GMT"}
    web.pages[FEED_URL] = Page(FEED, headers=validators)
    fetcher = Fetcher(app.db)
    fetcher.changed_text(FEED_URL)
    fetcher.changed_text(FEED_URL)
    assert web.visits[1]["headers"] == {
        "If-None-Match": '"v1"',
        "If-Modified-Since": "Thu, 24 Dec 2026 18:00:00 GMT",
    }


def test_a_validator_the_server_never_sent_is_left_out_of_the_next_request(app, web):
    web.pages[FEED_URL] = Page(FEED, headers={"etag": '"v1"'})
    fetcher = Fetcher(app.db)
    fetcher.changed_text(FEED_URL)
    fetcher.changed_text(FEED_URL)
    assert web.visits[1]["headers"] == {"If-None-Match": '"v1"'}


def test_the_newest_validators_replace_the_remembered_ones(app, web):
    fetcher = Fetcher(app.db)
    web.pages[FEED_URL] = Page(FEED, headers={"etag": '"v1"'})
    fetcher.changed_text(FEED_URL)
    web.pages[FEED_URL] = Page(FEED, headers={"etag": '"v2"'})
    fetcher.changed_text(FEED_URL)
    fetcher.changed_text(FEED_URL)
    assert web.visits[2]["headers"] == {"If-None-Match": '"v2"'}


def test_an_unchanged_feed_yields_no_items(app, web):
    web.pages[FEED_URL] = Page(status_code=304)
    assert sources.read_rss(Fetcher(app.db), FEED_URL) == []


@pytest.mark.parametrize("status_code", [403, 503])
def test_a_failing_server_raises_and_is_left_alone_for_a_while(app, web, status_code):
    web.pages[FEED_URL] = Page(status_code=status_code)
    fetcher = Fetcher(app.db)
    refused_visit(fetcher, FEED_URL)
    assert fetcher.last_visit_at(FEED_URL) == 0
    assert fetcher.changed_text(FEED_URL) is None


def test_a_source_counts_as_visited_once_it_has_answered(app, web):
    web.pages[FEED_URL] = Page(FEED)
    fetcher = Fetcher(app.db)
    assert fetcher.last_visit_at(FEED_URL) == 0
    fetcher.changed_text(FEED_URL)
    assert fetcher.last_visit_at(FEED_URL) == pytest.approx(now(), abs=2)


def test_a_source_that_refuses_is_left_alone_for_a_while(app, web):
    web.pages[FEED_URL] = Page(status_code=429)
    fetcher = Fetcher(app.db)
    refused_visit(fetcher, FEED_URL)
    assert fetcher.changed_text(FEED_URL) is None
    assert len(web.visits) == 1
    assert pause_left_s(app, FEED_URL) == pytest.approx(FIRST_PAUSE_S, abs=2)


def test_the_pause_doubles_with_each_refusal_and_starts_over_after_an_answer(app, web):
    web.pages[FEED_URL] = Page(status_code=429)
    fetcher = Fetcher(app.db)
    pauses = []
    for _ in range(6):
        refused_visit(fetcher, FEED_URL)
        pauses.append(pause_left_s(app, FEED_URL))
        make_due(app, FEED_URL)
    assert pauses[:2] == pytest.approx([FIRST_PAUSE_S, 2 * FIRST_PAUSE_S], abs=2)
    assert pauses[-1] == pytest.approx(MAX_PAUSE_S, abs=2)
    web.pages[FEED_URL] = Page(FEED)
    fetcher.changed_text(FEED_URL)
    web.pages[FEED_URL] = Page(status_code=429)
    refused_visit(fetcher, FEED_URL)
    assert pause_left_s(app, FEED_URL) == pytest.approx(FIRST_PAUSE_S, abs=2)


def test_a_wait_named_by_the_server_is_kept(app, web):
    web.pages[FEED_URL] = Page(status_code=429, headers={"retry-after": "7200"})
    refused_visit(Fetcher(app.db), FEED_URL)
    assert pause_left_s(app, FEED_URL) == pytest.approx(7200, abs=2)


def test_a_refused_first_visit_does_not_make_the_backlog_look_new(app, web):
    web.pages[PAGE_URL] = Page(status_code=429)
    fetcher = Fetcher(app.db)
    refused_visit(fetcher, PAGE_URL)
    make_due(app, PAGE_URL)
    web.pages[PAGE_URL] = Page(PAGE)
    (post,) = sources.read_page(fetcher, PAGE_URL)
    assert age_s(post) >= BACKLOG_AGE_S


def test_a_page_is_not_visited_again_before_its_interval(app, web):
    web.pages[PAGE_URL] = Page(PAGE)
    fetcher = Fetcher(app.db)
    sources.read_page(fetcher, PAGE_URL)
    assert sources.read_page(fetcher, PAGE_URL) == []
    assert len(web.visits) == 1


def test_feed_items_are_named_after_their_site_and_those_without_a_link_are_dropped(app, web):
    web.pages[FEED_URL] = Page(FEED)
    tokyo, paris = sources.read_rss(Fetcher(app.db), FEED_URL)
    assert tokyo.source == "theflightdeal.com"
    assert tokyo.link == "https://www.theflightdeal.com/posts/tokyo"
    assert paris.link == "https://www.theflightdeal.com/posts/paris"


def test_a_feed_item_with_an_unreadable_date_is_dated_now(app, web):
    web.pages[FEED_URL] = Page(FEED)
    _, undated = sources.read_rss(Fetcher(app.db), FEED_URL)
    assert 0 <= age_s(undated) < MAX_CLOCK_DRIFT_S


def test_posts_on_a_page_seen_for_the_first_time_are_dated_as_backlog(app, web):
    web.pages[PAGE_URL] = Page(PAGE)
    (post,) = sources.read_page(Fetcher(app.db), PAGE_URL)
    assert BACKLOG_AGE_S <= age_s(post) < BACKLOG_AGE_S + MAX_CLOCK_DRIFT_S


def test_posts_appearing_on_a_known_page_are_as_old_as_the_visit_before(app, web):
    web.pages[PAGE_URL] = Page(PAGE)
    fetcher = Fetcher(app.db)
    sources.read_page(fetcher, PAGE_URL)
    app.db.execute("UPDATE feed_state SET next_visit_at = 0, checked_at = checked_at - 7200")
    (post,) = sources.read_page(fetcher, PAGE_URL)
    assert age_s(post) == pytest.approx(7200, abs=MAX_CLOCK_DRIFT_S)


def test_a_page_lists_each_post_once_under_its_longest_title(app, web):
    web.pages[PAGE_URL] = Page(PAGE)
    (post,) = sources.read_page(Fetcher(app.db), PAGE_URL)
    assert post.source == "secretflying.com"
    assert post.link == "https://www.secretflying.com/posts/error-fare-tokyo"
    assert post.title == "ERROR FARE San Diego to Tokyo"


def test_page_titles_lose_their_markup_escapes_and_line_breaks():
    (post,) = sources.parse_page(ESCAPED_POST, "secretflying.com", 0)
    assert post.title == "ERROR FARE San Diego to Tokyo & Osaka for only $115"


def test_a_bluesky_account_is_read_from_its_public_feed_without_replies(app, web):
    feed_address = f"{sources.BLUESKY_FEED}?actor={HANDLE}&limit=30&filter=posts_no_replies"
    web.pages[feed_address] = Page(BLUESKY)
    (post,) = sources.read_bluesky(Fetcher(app.db), HANDLE)
    assert post.source == HANDLE
    assert post.title == "Los Angeles to Osaka for only $410"
    assert post.link == f"https://bsky.app/profile/{HANDLE}/post/3abc"


def test_an_unchanged_bluesky_feed_and_page_yield_nothing(app, web):
    feed_address = f"{sources.BLUESKY_FEED}?actor={HANDLE}&limit=30&filter=posts_no_replies"
    web.pages[feed_address] = Page(status_code=304)
    web.pages[PAGE_URL] = Page(status_code=304)
    fetcher = Fetcher(app.db)
    assert sources.read_bluesky(fetcher, HANDLE) == []
    assert sources.read_page(fetcher, PAGE_URL) == []
