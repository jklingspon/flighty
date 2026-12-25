"""Decides which deals are announced and keeps Discord messages current."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

import httpx

from flighty.alerts.discord import MAX_EMBEDS_PER_MESSAGE, DiscordWebhook, Embed, deal_embed
from flighty.alerts.push import deliver, push
from flighty.alerts.rules import Match
from flighty.analysis.deals import SELECT_DEAL, load_deal
from flighty.clock import SECONDS_PER_HOUR, now
from flighty.config import Settings
from flighty.db import Database
from flighty.db.rows import Deal
from flighty.geo import AirportIndex
from flighty.links import booking_link, search_link
from flighty.trip import Trip

if TYPE_CHECKING:
    from flighty.scan.sentinel import Collapse
    from flighty.tips.reader import Tip

logger = logging.getLogger(__name__)
REALERT_PRICE_RATIO = 0.9
MAX_TITLE_CHARS = 250
TIP_COLOR = 0xFFB000
COLLAPSE_COLOR = 0xF0685F
RULE_COLOR = 0x12A5C2
TEST_TITLE = "flighty test message"
TEST_BODY = "A test of alert delivery, sent by the alert-test command. No fare was found."
BOOKING_NOTE = (
    "A US ticket bought 7 or more days before departure can be cancelled free within 24 hours, "
    "so book first and decide after. Book direct with the airline."
)
CHEAPEST_RECENT_ALERT = (
    "SELECT MIN(alerted_price) FROM deal WHERE origin = :origin AND destination = :destination "
    "AND kind = :kind AND id != :id AND alerted_at >= :since"
)

STORE_PUSHED_PRICE = "UPDATE deal SET pushed_price = :price WHERE id = :id"


@dataclass(frozen=True)
class ChannelCheck:
    """The outcome of one test message. A delivered one has no failure."""

    channel: str
    configured: bool
    failure: str = ""


class Alerter:
    def __init__(
        self, db: Database, settings: Settings, index: AirportIndex, env_webhook: str
    ) -> None:
        self._db = db
        self._settings = settings
        self._index = index
        self._env_webhook = env_webhook

    def announce_urgent(self, deal_id: int) -> None:
        """Posts a mistake fare to Discord and to the phone, each once per price."""
        deal = load_deal(self._db, deal_id)
        if not deal or deal.tier != "mistake" or not self._undercuts_recent_alerts(deal):
            return
        if not _repeats(deal.price, deal.alerted_price):
            self._send([deal])
        if not _repeats(deal.price, deal.pushed_price):
            self._push_mistake(deal)

    def send_test_messages(self) -> list[ChannelCheck]:
        """Sends one marked test message through Discord and ntfy, where each is configured."""
        hook = self._webhook()
        topic_url = self._settings.get("alert.ntfy_url")
        card = Embed(title=TEST_TITLE, description=TEST_BODY)
        sends = {
            "discord": partial(hook.post, [card]) if hook else None,
            "ntfy": partial(deliver, topic_url, TEST_TITLE, TEST_BODY, "") if topic_url else None,
        }
        return [_checked(channel, send) for channel, send in sends.items()]

    def announce_silence(self, source: str, minutes: int) -> None:
        title = f"flighty gets no answer from {source}"
        text = f"No {source} request has succeeded for {minutes} minutes. Deals are being missed."
        self._announce(Embed(title=title, description=text))
        self._push(title, text, "")

    def flush_digest(self) -> int:
        """Posts the live deals not yet announced and returns how many were delivered."""
        pending = [deal for deal in self._unannounced_live() if self._should_alert(deal)]
        delivered = 0
        for start in range(0, len(pending), MAX_EMBEDS_PER_MESSAGE):
            batch = pending[start : start + MAX_EMBEDS_PER_MESSAGE]
            if self._send(batch):
                delivered += len(batch)
        return delivered

    def announce_tip(self, tip: "Tip") -> None:
        embed = Embed(
            title=tip.title[:MAX_TITLE_CHARS],
            url=tip.link,
            description=f"Published by {tip.source}: {tip.reason}",
            color=TIP_COLOR,
        )
        self._announce(embed)
        if tip.mistake:
            self._push(tip.title, f"{embed['description']}. {BOOKING_NOTE}", tip.link)

    def announce_collapse(self, collapse: "Collapse") -> None:
        quote = collapse.quote
        route_and_price = f"{quote.origin} to {quote.destination} ${quote.price:.0f}"
        embed = Embed(
            title=f"PRICE COLLAPSE {route_and_price}",
            url=booking_link(quote.link, quote.trip, self._currency()),
            description=(
                f"{quote.cabin}, {_kind_and_dates(quote.trip)}, {collapse.reason} "
                f"(usually about ${collapse.usual:.0f}). Unconfirmed, a live search is running.\n"
                f"{BOOKING_NOTE}"
            ),
            color=COLLAPSE_COLOR,
        )
        self._announce(embed)
        self._push(f"Price collapse {route_and_price}", embed["description"], embed["url"])

    def announce_rule_match(self, match: Match) -> None:
        rule, quote = match.rule, match.quote
        ceiling = f"{rule.name} (ceiling ${rule.max_price:.0f})"
        embed = Embed(
            title=f"WATCHED {quote.origin} to {quote.destination} ${quote.price:.0f}",
            url=booking_link(quote.link, quote.trip, self._currency()),
            description=f"{ceiling}\n{_dates(quote.trip)}",
            color=RULE_COLOR,
        )
        self._announce(embed)

    def mark_expired(self, deal_id: int) -> None:
        deal = load_deal(self._db, deal_id)
        hook = self._webhook()
        if not deal or not deal.discord_message_id or hook is None:
            return
        posted_together = self._db.select(
            Deal,
            f"{SELECT_DEAL} WHERE discord_message_id = ? ORDER BY id",
            (deal.discord_message_id,),
        )
        try:
            hook.edit(deal.discord_message_id, self._embeds(posted_together))
        except httpx.HTTPError as error:
            logger.warning("discord edit failed: %s", error)

    def _push(self, title: str, body: str, link: str) -> bool:
        return push(self._settings.get("alert.ntfy_url"), title, body, link)

    def _push_mistake(self, deal: Deal) -> None:
        route = f"{deal.origin} to {deal.destination}"
        delivered = self._push(
            f"Mistake fare {route} ${deal.price:.0f}",
            f"{deal.cabin}, {_dates(deal.trip)}, usually about ${deal.expected:.0f}. "
            f"{BOOKING_NOTE}",
            search_link(deal.trip, self._currency()),
        )
        if delivered:
            self._db.execute(STORE_PUSHED_PRICE, {"price": deal.price, "id": deal.id})

    def _currency(self) -> str:
        return self._settings.get("currency")

    def _webhook(self) -> DiscordWebhook | None:
        url = self._settings.get("alert.discord_webhook_url") or self._env_webhook
        return DiscordWebhook(url) if url else None

    def _unannounced_live(self) -> list[Deal]:
        return self._db.select(
            Deal,
            f"{SELECT_DEAL} WHERE state = 'live' "
            "AND (alerted_at IS NULL OR price < alerted_price * ?) ORDER BY z",
            (REALERT_PRICE_RATIO,),
        )

    def _should_alert(self, deal: Deal) -> bool:
        return not _repeats(deal.price, deal.alerted_price) and self._undercuts_recent_alerts(deal)

    def _undercuts_recent_alerts(self, deal: Deal) -> bool:
        """False while another deal of the route was announced lately at a similar price."""
        cooldown_s = self._settings.get("alert.route_cooldown_h") * SECONDS_PER_HOUR
        same_route = {
            "origin": deal.origin,
            "destination": deal.destination,
            "kind": deal.kind,
            "id": deal.id,
            "since": now() - cooldown_s,
        }
        recently_alerted_price = self._db.scalar(CHEAPEST_RECENT_ALERT, same_route)
        if recently_alerted_price is None:
            return True
        return deal.price < recently_alerted_price * REALERT_PRICE_RATIO

    def _send(self, deals: list[Deal]) -> bool:
        """Deals count as announced unless the post failed, and a failed post is tried again."""
        try:
            message_id = self._post(self._embeds(deals))
        except httpx.HTTPError as error:
            logger.warning("discord delivery failed, the deals stay unannounced: %s", error)
            return False
        alerted_at = now()
        self._db.executemany(
            "UPDATE deal SET alerted_at = ?, alerted_price = ?, discord_message_id = ? "
            "WHERE id = ?",
            [(alerted_at, deal.price, message_id, deal.id) for deal in deals],
        )
        return True

    def _announce(self, embed: Embed) -> None:
        try:
            self._post([embed])
        except httpx.HTTPError as error:
            logger.warning("discord delivery failed: %s", error)

    def _post(self, embeds: list[Embed]) -> str | None:
        """The id of the posted message, or None when no webhook is configured."""
        hook = self._webhook()
        return hook.post(embeds) if hook else None

    def _embeds(self, deals: list[Deal]) -> list[Embed]:
        currency = self._currency()
        return [deal_embed(deal, self._index, currency) for deal in deals]


def _repeats(price: float, announced_price: float | None) -> bool:
    return bool(announced_price) and price >= announced_price * REALERT_PRICE_RATIO


def _checked(channel: str, send: Callable[[], object] | None) -> ChannelCheck:
    if send is None:
        return ChannelCheck(channel, configured=False)
    try:
        send()
    except httpx.HTTPError as error:
        return ChannelCheck(channel, configured=True, failure=str(error))
    return ChannelCheck(channel, configured=True)


def _kind_and_dates(trip: Trip) -> str:
    kind = "round trip" if trip.return_date else "one way on"
    return f"{kind} {_dates(trip)}"


def _dates(trip: Trip) -> str:
    return " to ".join(day for day in (trip.depart_date, trip.return_date) if day)
