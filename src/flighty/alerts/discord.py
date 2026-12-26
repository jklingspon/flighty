"""Discord webhook delivery and message rendering for deals."""

from typing import TypedDict

import httpx

from flighty.bags import PricedTrip, carry_on_fee, price_with_bag
from flighty.db.rows import Deal
from flighty.geo import AirportIndex
from flighty.links import search_link
from flighty.providers import describe_layovers
from flighty.trip import ROUND_TRIP

MISTAKE_COLOR = 0xFF3B30
DEAL_COLOR = 0x00E5FF
EXPIRED_COLOR = 0x555555
MAX_EMBEDS_PER_MESSAGE = 10
TIMEOUT_S = 20


class Embed(TypedDict, total=False):
    """One card of a Discord message."""

    title: str
    url: str
    description: str
    color: int


class DiscordWebhook:
    def __init__(self, url: str) -> None:
        self._url = url

    def post(self, embeds: list[Embed]) -> str | None:
        response = httpx.post(
            self._url, params={"wait": "true"}, json={"embeds": embeds}, timeout=TIMEOUT_S
        )
        response.raise_for_status()
        return response.json().get("id")

    def edit(self, message_id: str, embeds: list[Embed]) -> None:
        url = f"{self._url}/messages/{message_id}"
        response = httpx.patch(url, json={"embeds": embeds}, timeout=TIMEOUT_S)
        response.raise_for_status()


def deal_embed(deal: Deal, index: AirportIndex, currency: str) -> Embed:
    return Embed(
        title=_title(deal, index),
        url=search_link(deal.trip, currency),
        description=_description(deal),
        color=_color(deal),
    )


def _title(deal: Deal, index: AirportIndex) -> str:
    place = index.get(deal.destination)
    city = f" ({place.city}, {place.country})" if place else ""
    trip = "round trip" if deal.kind == ROUND_TRIP else "one way"
    route = f"{deal.origin} to {deal.destination}{city}"
    return f"{_prefix(deal)}{route} ${deal.price:.0f} {trip}"


def _prefix(deal: Deal) -> str:
    if deal.state == "expired":
        return "GONE "
    return "POSSIBLE MISTAKE FARE " if deal.tier == "mistake" else ""


def _description(deal: Deal) -> str:
    saving = 1 - price_with_bag(deal) / deal.expected
    lines = [
        f"{_dates_line(deal)}, {deal.cabin.replace('_', ' ')}",
        bag_line(deal),
        f"Typical ${deal.expected:.0f}, {saving:.0%} below (z {deal.z:.1f})",
        _itinerary_line(deal),
    ]
    return "\n".join(line for line in lines if line)


def bag_line(fare: PricedTrip) -> str:
    """The total with a carry-on bag, blank when the fare includes one."""
    fee = carry_on_fee(fare.carrier, fare.return_date)
    return f"About ${price_with_bag(fare):.0f} with a carry-on bag" if fee else ""


def _dates_line(deal: Deal) -> str:
    if not deal.return_date:
        return f"Departs {deal.depart_date}"
    return f"{deal.depart_date} to {deal.return_date}, {deal.trip.nights} nights"


def _itinerary_line(deal: Deal) -> str:
    parts = []
    if deal.carrier:
        parts.append(deal.carrier)
    if deal.stops is not None:
        parts.append("nonstop" if deal.stops == 0 else f"{deal.stops} stop(s)")
    if deal.via:
        parts.append(f"via {describe_layovers(deal.via)}")
    return ", ".join(parts)


def _color(deal: Deal) -> int:
    if deal.state == "expired":
        return EXPIRED_COLOR
    return MISTAKE_COLOR if deal.tier == "mistake" else DEAL_COLOR
