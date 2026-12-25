"""Published deals, read from every source and matched to the user's origins and destinations."""

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from xml.etree import ElementTree

from curl_cffi import requests

from flighty.app import App
from flighty.clock import SECONDS_PER_HOUR, now
from flighty.db import insert_into, named, placeholders
from flighty.tips import sources
from flighty.tips.interests import Interests, is_gone, is_mistake, load_interests
from flighty.tips.sources import Fetcher, Item

logger = logging.getLogger(__name__)
PRICE_PATTERN = re.compile(r"[$€£]\s?(\d[\d,]*)")
FRESH_FOR_S = 12 * SECONDS_PER_HOUR
SOURCE_FAILURES = (requests.RequestsError, ElementTree.ParseError, json.JSONDecodeError, KeyError)
Reader = Callable[[Fetcher, str], list[Item]]
STORE_TIP = insert_into(
    "tip",
    (
        "source",
        "title",
        "link",
        "published_at",
        "price",
        "matched",
        "destinations",
        "mistake",
        "first_seen",
    ),
)


@dataclass(frozen=True)
class Tip:
    source: str
    title: str
    link: str
    published_at: int
    price: float | None
    matched: str
    destinations: tuple[str, ...] = ()
    mistake: bool = False
    id: int = 0

    @property
    def worth_an_alert(self) -> bool:
        return bool(self.matched) or (self.mistake and bool(self.destinations))

    @property
    def reason(self) -> str:
        wanted = "to " + ", ".join(self.destinations) if self.destinations else ""
        origin = f"from {self.matched}" if self.matched else ""
        label = "mistake fare" if self.mistake else "deal"
        return " ".join(part for part in (label, origin, wanted) if part)


def pull_tips(app: App) -> list[Tip]:
    """Stores unseen items and returns those that concern the user's origins or destinations."""
    if not app.settings.get("tips.enabled"):
        return []
    interests = load_interests(app)
    read = [(as_tip(item, interests), mistakes_only) for item, mistakes_only in _items(app)]
    wanted = [tip for tip, mistakes_only in read if tip.mistake or not mistakes_only]
    return [tip for tip in _store_unseen(app, wanted) if _concerns_the_user_now(tip)]


def as_tip(item: Item, interests: Interests) -> Tip:
    price = PRICE_PATTERN.search(item.title)
    return Tip(
        source=item.source,
        title=item.title,
        link=item.link,
        published_at=item.published_at,
        price=float(price.group(1).replace(",", "")) if price else None,
        matched=interests.origin_in(item.title),
        destinations=interests.destinations_in(item.title),
        mistake=is_mistake(item.title),
    )


def _concerns_the_user_now(tip: Tip) -> bool:
    is_recent = now() - tip.published_at <= FRESH_FOR_S and not is_gone(tip.title)
    return is_recent and (tip.worth_an_alert or bool(tip.destinations))


def _items(app: App) -> list[tuple[Item, bool]]:
    fetcher = Fetcher(app.db)
    readers = [
        ("tips.feeds", sources.read_rss, False),
        ("tips.pages", sources.read_page, False),
        ("tips.bluesky", sources.read_bluesky, False),
        ("tips.news_feeds", sources.read_rss, True),
    ]
    found = []
    for setting, read, mistakes_only in readers:
        for address in _listed(app, setting):
            found += [(item, mistakes_only) for item in _read(read, fetcher, address)]
    return found


def _listed(app: App, setting: str) -> list[str]:
    return [entry.strip() for entry in app.settings.get(setting).split(",") if entry.strip()]


def _read(read: Reader, fetcher: Fetcher, address: str) -> list[Item]:
    try:
        return read(fetcher, address)
    except SOURCE_FAILURES as error:
        logger.warning("deal source %s failed: %s", address, error)
        return []


def _store_unseen(app: App, tips: list[Tip]) -> list[Tip]:
    """Stores the tips whose link is new and returns them with their ids."""
    by_link = {tip.link: tip for tip in reversed(tips)}
    links = list(by_link)
    stored = app.db.query(f"SELECT link FROM tip WHERE link IN ({placeholders(links)})", links)
    seen = {row["link"] for row in stored}
    unseen = [tip for link, tip in reversed(by_link.items()) if link not in seen]
    with app.db.transaction():
        return [_stored(app, tip) for tip in unseen]


def _stored(app: App, tip: Tip) -> Tip:
    new_row = named(tip) | {
        "destinations": ",".join(tip.destinations),
        "mistake": int(tip.mistake),
        "first_seen": now(),
    }
    return replace(tip, id=app.db.execute(STORE_TIP, new_row).lastrowid)
