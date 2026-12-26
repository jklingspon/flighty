"""Decides which deals are announced and keeps Discord messages current."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

import httpx

from flighty.alerts import unsent
from flighty.alerts.discord import MAX_EMBEDS_PER_MESSAGE, DiscordWebhook, Embed, deal_embed
from flighty.alerts.push import deliver, push
from flighty.alerts.rules import Match
from flighty.analysis.deals import SELECT_DEAL, load_deal
from flighty.bags import price_with_bag
from flighty.clock import SECONDS_PER_HOUR, now
from flighty.config import Settings
from flighty.db import Database
from flighty.db.rows import Booking, Deal, SentinelHit
from flighty.geo import AirportIndex
from flighty.links import booking_link, search_link
from flighty.providers import Quote
from flighty.scan import bookings
from flighty.travel_windows import is_travel_time, parse_windows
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
UNCONFIRMED = "Unconfirmed, a live search is running."
BOOKING_NOTE = (
    "A US ticket bought 7 or more days before departure can be cancelled free within 24 hours, "
    "so book first and decide after. Book direct with the airline."
)
NEARBY_DATES_DAYS = 14
RETURNING_AFTER_S = 3 * SECONDS_PER_HOUR
LIVE_PRICE_TOLERANCE = 1.1
CHEAPEST_RECENT_ALERT = (
    "SELECT MIN(alerted_price) FROM deal WHERE origin = :origin AND destination = :destination "
    "AND kind = :kind AND id != :id AND alerted_at >= :since "
    "AND (state != 'expired' OR expired_at >= :gone_since) "
    "AND ABS(julianday(depart_date) - julianday(:depart_date)) <= :nearby_days"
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
        """Posts a mistake fare or a very cheap deal to Discord and the phone, once per price."""
        deal = load_deal(self._db, deal_id)
        if not deal or not self._is_urgent(deal) or not self._is_travel_time(deal):
            return
        if not self._undercuts_recent_alerts(deal):
            return
        if not _repeats(deal.price, deal.alerted_price):
            self._send([deal])
        if not _repeats(deal.price, deal.pushed_price):
            self._push_deal(deal)

    def retry_unsent(self) -> int:
        """Sends again what a channel did not take before. A removed channel drops its share."""
        return unsent.retry(self._db, {unsent.DISCORD: self._resend, unsent.PHONE: self._repush})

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
        self._announce([Embed(title=title, description=text)])
        self._notify_phone(title, text, "")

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
        self._announce([embed])
        if tip.mistake:
            self._notify_phone(tip.title, f"{embed['description']}. {BOOKING_NOTE}", tip.link)

    def announce_collapses(self, collapses: list["Collapse"]) -> None:
        """One sweep gives one phone message, however many of its routes collapsed."""
        if not collapses:
            return
        cards = [self._collapse_card(collapse) for collapse in collapses]
        self._announce(cards)
        if len(cards) > 1:
            summary = "\n".join(_collapse_line(collapse) for collapse in collapses)
            self._notify_phone(f"{len(cards)} price collapses", f"{summary}\n{UNCONFIRMED}", "")
            return
        title = f"Price collapse {_route_and_price(collapses[0].quote)}"
        self._notify_phone(title, cards[0]["description"], cards[0]["url"])

    def announce_checked_collapse(self, hit: SentinelHit) -> None:
        """The second message of a collapse, sent once its live searches have ended."""
        route = f"{hit.origin} to {hit.destination}"
        holds = hit.live_price is not None and hit.live_price <= hit.price * LIVE_PRICE_TOLERANCE
        title = f"{'CONFIRMED' if holds else 'NOT CONFIRMED'} {route}"
        found = f"${hit.live_price:.0f}" if hit.live_price else "no fare"
        text = (
            f"{hit.cabin}, {_kind_and_dates(hit.trip)}. The live search found {found}, "
            f"the sweep ${hit.price:.0f}."
        )
        link = search_link(hit.trip, self._currency())
        self._announce([Embed(title=title, url=link, description=text, color=COLLAPSE_COLOR)])
        self._notify_phone(title, text, link)

    def announce_cheaper_booking(self, booking: Booking) -> None:
        price = bookings.usable_price(booking)
        title = (
            f"Cheaper now {booking.origin} to {booking.destination} "
            f"${price:.0f}, you paid ${booking.paid:.0f}"
        )
        trip = f"{booking.name}, {booking.cabin}, {_kind_and_dates(booking.trip)}."
        text = f"{trip} {_what_to_do(booking)}"
        link = booking_link(booking.link, booking.trip, self._currency())
        self._announce([Embed(title=title, url=link, description=text, color=RULE_COLOR)])
        self._notify_phone(title, text, link)
        bookings.mark_alerted(self._db, booking)

    def announce_rule_matches(self, matches: list[Match]) -> None:
        self._announce([self._match_card(match) for match in matches])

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

    def _is_urgent(self, deal: Deal) -> bool:
        percent_below = self._settings.get("alert.phone_percent_below")
        ceiling = deal.expected * (1 - percent_below / 100)
        return deal.tier == "mistake" or price_with_bag(deal) <= ceiling

    def _collapse_card(self, collapse: "Collapse") -> Embed:
        quote = collapse.quote
        return Embed(
            title=f"PRICE COLLAPSE {_route_and_price(quote)}",
            url=booking_link(quote.link, quote.trip, self._currency()),
            description=(
                f"{quote.cabin}, {_kind_and_dates(quote.trip)}, {collapse.reason} "
                f"({collapse.yardstick}). {UNCONFIRMED}\n{BOOKING_NOTE}"
            ),
            color=COLLAPSE_COLOR,
        )

    def _match_card(self, match: Match) -> Embed:
        rule, quote = match.rule, match.quote
        return Embed(
            title=f"WATCHED {_route_and_price(quote)}",
            url=booking_link(quote.link, quote.trip, self._currency()),
            description=f"{rule.name} (ceiling ${rule.max_price:.0f})\n{_dates(quote.trip)}",
            color=RULE_COLOR,
        )

    def _notify_phone(self, title: str, body: str, link: str) -> None:
        topic_url = self._settings.get("alert.ntfy_url")
        if topic_url and not push(topic_url, title, body, link):
            unsent.keep(self._db, unsent.PHONE, {"title": title, "body": body, "link": link})

    def _repush(self, message: unsent.Message) -> None:
        topic_url = self._settings.get("alert.ntfy_url")
        if topic_url:
            deliver(topic_url, message["title"], message["body"], message["link"])

    def _resend(self, message: unsent.Message) -> None:
        self._post(message["embeds"])

    def _push_deal(self, deal: Deal) -> None:
        kind = "Mistake fare" if deal.tier == "mistake" else "Deal"
        delivered = push(
            self._settings.get("alert.ntfy_url"),
            f"{kind} {deal.origin} to {deal.destination} ${deal.price:.0f}",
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
        if _repeats(deal.price, deal.alerted_price) or not self._is_travel_time(deal):
            return False
        return self._undercuts_recent_alerts(deal)

    def _is_travel_time(self, deal: Deal) -> bool:
        """A mistake fare is worth a message on any date."""
        windows = parse_windows(self._settings.get("travel.windows"))
        return deal.tier == "mistake" or is_travel_time(deal.trip, windows)

    def _undercuts_recent_alerts(self, deal: Deal) -> bool:
        """False while a deal on nearby dates was announced lately at a similar price.

        A deal announced as gone hours ago does not count, so its return is news.
        """
        cooldown_s = self._settings.get("alert.route_cooldown_h") * SECONDS_PER_HOUR
        same_route = {
            "origin": deal.origin,
            "destination": deal.destination,
            "kind": deal.kind,
            "id": deal.id,
            "since": now() - cooldown_s,
            "gone_since": now() - RETURNING_AFTER_S,
            "depart_date": deal.depart_date,
            "nearby_days": NEARBY_DATES_DAYS,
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

    def _announce(self, embeds: list[Embed]) -> None:
        """Posts the cards at once. A message that does not get through is kept for later."""
        for start in range(0, len(embeds), MAX_EMBEDS_PER_MESSAGE):
            batch = embeds[start : start + MAX_EMBEDS_PER_MESSAGE]
            try:
                self._post(batch)
            except httpx.HTTPError as error:
                logger.warning("discord delivery failed: %s", error)
                unsent.keep(self._db, unsent.DISCORD, {"embeds": batch})

    def _post(self, embeds: list[Embed]) -> str | None:
        """The id of the posted message, or None when no webhook is configured."""
        hook = self._webhook()
        return hook.post(embeds) if hook else None

    def _embeds(self, deals: list[Deal]) -> list[Embed]:
        currency = self._currency()
        return [deal_embed(deal, self._index, currency) for deal in deals]


def _what_to_do(booking: Booking) -> str:
    hours_left = bookings.hours_to_cancel(booking)
    if hours_left:
        return (
            f"A ticket bought from the airline can be cancelled for free for another {hours_left} "
            "hours. Book the new one first."
        )
    return (
        "Many airlines credit the difference on fares above basic economy. "
        "The price found can be a basic economy fare."
    )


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


def _collapse_line(collapse: "Collapse") -> str:
    quote = collapse.quote
    return f"{_route_and_price(quote)} ({collapse.yardstick}), {_kind_and_dates(quote.trip)}"


def _route_and_price(quote: Quote) -> str:
    return f"{quote.origin} to {quote.destination} ${quote.price:.0f}"


def _kind_and_dates(trip: Trip) -> str:
    kind = "round trip" if trip.return_date else "one way on"
    return f"{kind} {_dates(trip)}"


def _dates(trip: Trip) -> str:
    return " to ".join(day for day in (trip.depart_date, trip.return_date) if day)
