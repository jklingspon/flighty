"""Places that publish fare deals: RSS feeds, deal pages and Bluesky accounts."""

import html
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any
from xml.etree import ElementTree

from curl_cffi import requests

from flighty.clock import SECONDS_PER_DAY, SECONDS_PER_HOUR, SECONDS_PER_MINUTE, now
from flighty.db import Database

TIMEOUT_S = 12
NOT_MODIFIED = 304
FIRST_ERROR_STATUS = 400
PAGE_INTERVAL_S = SECONDS_PER_HOUR
FIRST_PAUSE_S = 15 * SECONDS_PER_MINUTE
MAX_PAUSE_S = 6 * SECONDS_PER_HOUR
NEVER = 0
NO_HEADERS: Mapping[str, str] = {}
BACKLOG_AGE_S = 2 * SECONDS_PER_DAY
BLUESKY_FEED = "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed"
POST_LINK = re.compile(r'<a[^>]+href="(https://[^"]+/posts/[^"]+)"[^>]*>([^<]{12,200})</a>')


@dataclass(frozen=True)
class Item:
    source: str
    title: str
    link: str
    published_at: int


class Fetcher:
    """Downloads a source that is due for a visit and has changed since the last one."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def changed_text(self, url: str, interval_s: int = 0) -> str | None:
        """The new text, or None when nothing changed or the source is not due yet."""
        if not self.is_due(url):
            return None
        response = requests.get(
            url, impersonate="chrome", timeout=TIMEOUT_S, headers=self._validators(url)
        )
        if response.status_code == NOT_MODIFIED:
            self.schedule(url, interval_s)
            return None
        if response.status_code >= FIRST_ERROR_STATUS:
            self.pause(url, response.headers)
        response.raise_for_status()
        self._remember(url, response.headers)
        self.schedule(url, interval_s)
        return response.text

    def last_visit_at(self, url: str) -> int:
        checked_at = self._db.scalar("SELECT checked_at FROM feed_state WHERE url = ?", (url,))
        return checked_at or NEVER

    def is_due(self, url: str) -> bool:
        due_at = self._db.scalar("SELECT next_visit_at FROM feed_state WHERE url = ?", (url,))
        return now() >= (due_at or NEVER)

    def schedule(self, url: str, interval_s: int = 0) -> None:
        self._db.execute(
            "UPDATE feed_state SET next_visit_at = ?, pause_s = 0 WHERE url = ?",
            (now() + interval_s, url),
        )

    def pause(self, url: str, headers: Mapping[str, str] = NO_HEADERS) -> None:
        """Leaves the source alone for as long as it asks, and for longer after each refusal."""
        last_pause_s = self._db.scalar("SELECT pause_s FROM feed_state WHERE url = ?", (url,)) or 0
        doubled_s = min(MAX_PAUSE_S, max(FIRST_PAUSE_S, last_pause_s * 2))
        pause_s = max(doubled_s, _retry_after_s(headers))
        self._db.execute(
            "INSERT INTO feed_state(url, checked_at, next_visit_at, pause_s) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(url) DO UPDATE SET next_visit_at = excluded.next_visit_at, "
            "pause_s = excluded.pause_s",
            (url, NEVER, now() + pause_s, pause_s),
        )

    def _validators(self, url: str) -> dict[str, str]:
        state = self._db.one("SELECT etag, last_modified FROM feed_state WHERE url = ?", (url,))
        if state is None:
            return {}
        headers = {"If-None-Match": state["etag"], "If-Modified-Since": state["last_modified"]}
        return {name: value for name, value in headers.items() if value}

    def _remember(self, url: str, headers: Mapping[str, str]) -> None:
        self._db.execute(
            "INSERT INTO feed_state(url, etag, last_modified, checked_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(url) DO UPDATE SET etag = excluded.etag, "
            "last_modified = excluded.last_modified, checked_at = excluded.checked_at",
            (url, headers.get("etag", ""), headers.get("last-modified", ""), now()),
        )


def site_of(url: str) -> str:
    return url.split("/")[2].removeprefix("www.")


def read_rss(fetcher: Fetcher, url: str) -> list[Item]:
    text = fetcher.changed_text(url)
    return parse_rss(text, site_of(url)) if text else []


def read_page(fetcher: Fetcher, url: str) -> list[Item]:
    """A page shows no dates, so its new posts count as old as the visit before this one."""
    posted_after = fetcher.last_visit_at(url) or now() - BACKLOG_AGE_S
    text = fetcher.changed_text(url, PAGE_INTERVAL_S)
    return parse_page(text, site_of(url), posted_after) if text else []


def read_bluesky(fetcher: Fetcher, handle: str) -> list[Item]:
    text = fetcher.changed_text(f"{BLUESKY_FEED}?actor={handle}&limit=30&filter=posts_no_replies")
    return parse_bluesky(text, handle) if text else []


def parse_rss(xml_text: str, source: str) -> list[Item]:
    root = ElementTree.fromstring(xml_text)
    return [_rss_item(node, source) for node in root.iter("item") if node.findtext("link")]


def parse_page(page: str, source: str, published_at: int) -> list[Item]:
    """A page links each post several times, and the longest link text is its title."""
    titles: dict[str, str] = {}
    for link, text in POST_LINK.findall(page):
        titles[link] = max(titles.get(link, ""), _clean(text), key=len)
    return [Item(source, title, link, published_at) for link, title in titles.items()]


def parse_bluesky(json_text: str, handle: str) -> list[Item]:
    posts = [entry["post"] for entry in json.loads(json_text)["feed"]]
    return [_bluesky_item(post, handle) for post in posts]


def _rss_item(node: ElementTree.Element, source: str) -> Item:
    title = _clean(node.findtext("title") or "")
    return Item(source, title, node.findtext("link").strip(), t_written(node.findtext("pubDate")))


def _bluesky_item(post: dict[str, Any], handle: str) -> Item:
    record_key = post["uri"].rsplit("/", 1)[-1]
    link = f"https://bsky.app/profile/{handle}/post/{record_key}"
    written = datetime.fromisoformat(post["record"]["createdAt"])
    return Item(handle, _clean(post["record"]["text"]), link, int(written.timestamp()))


def _retry_after_s(headers: Mapping[str, str]) -> int:
    """The wait the server asks for in seconds, or 0 when it gives none or gives a date."""
    asked = headers.get("retry-after", "")
    return int(asked) if asked.isdecimal() else 0


def _clean(text: str) -> str:
    return " ".join(html.unescape(html.unescape(text)).split())


def t_written(text: str | None) -> int:
    try:
        return int(parsedate_to_datetime(text).timestamp())
    except (TypeError, ValueError):
        return now()
