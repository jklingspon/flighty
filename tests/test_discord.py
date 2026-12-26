from typing import Any

import httpx
import pytest

from flighty.alerts.discord import (
    DEAL_COLOR,
    EXPIRED_COLOR,
    MISTAKE_COLOR,
    DiscordWebhook,
    Embed,
    deal_embed,
)
from flighty.db.rows import Deal

HOOK = "https://discord.invalid/api/webhooks/1/token"
MESSAGE_ID = "1234567890"
CARD = Embed(title="SAN to NRT $300 one way", description="Departs 2030-03-01", color=DEAL_COLOR)
DEAL_DEFAULTS = {
    "id": 1,
    "origin": "SAN",
    "destination": "NRT",
    "kind": "ow",
    "depart_date": "2030-03-01",
    "return_date": "",
    "price": 300.0,
    "expected": 600.0,
    "z": -3.0,
    "tier": "deal",
    "state": "live",
    "carrier": "NH",
    "stops": 1,
    "via": "",
    "cabin": "economy",
    "source": "google",
    "created_at": 0,
    "verified_at": 0,
    "next_verify_at": 0,
    "verify_interval_s": 1800,
    "misses": 0,
    "expired_at": None,
    "expiry_reason": "",
    "expired_price": None,
    "alerted_at": None,
    "alerted_price": None,
    "discord_message_id": None,
    "pushed_price": None,
    "duration_min": 800,
    "t_depart": "",
    "flight_numbers": "",
    "link": "",
    "opened_tier": "deal",
    "opened_source": "google",
}


def deal(**fields: Any) -> Deal:
    return Deal(**(DEAL_DEFAULTS | fields))


class Discord:
    def __init__(self):
        self.requests = []
        self.status = 200

    def post(self, url: str, **sent) -> httpx.Response:
        return self._answer("POST", url, sent)

    def patch(self, url: str, **sent) -> httpx.Response:
        return self._answer("PATCH", url, sent)

    def _answer(self, method: str, url: str, sent: dict) -> httpx.Response:
        self.requests.append({"method": method, "url": url, **sent})
        request = httpx.Request(method, url)
        return httpx.Response(self.status, json={"id": MESSAGE_ID}, request=request)


@pytest.fixture
def discord(monkeypatch):
    discord = Discord()
    monkeypatch.setattr(httpx, "post", discord.post)
    monkeypatch.setattr(httpx, "patch", discord.patch)
    return discord


def test_posting_sends_the_cards_and_returns_the_id_of_the_new_message(discord):
    assert DiscordWebhook(HOOK).post([CARD]) == MESSAGE_ID
    (request,) = discord.requests
    assert request["method"] == "POST"
    assert request["url"] == HOOK
    assert request["json"] == {"embeds": [CARD]}
    assert request["params"] == {"wait": "true"}


def test_a_refused_post_raises_so_the_caller_can_try_again(discord):
    discord.status = 429
    with pytest.raises(httpx.HTTPStatusError):
        DiscordWebhook(HOOK).post([CARD])


def test_editing_replaces_the_cards_of_the_named_message(discord):
    DiscordWebhook(HOOK).edit(MESSAGE_ID, [CARD])
    (request,) = discord.requests
    assert request["method"] == "PATCH"
    assert request["url"] == f"{HOOK}/messages/{MESSAGE_ID}"
    assert request["json"] == {"embeds": [CARD]}


def test_editing_a_deleted_message_raises(discord):
    discord.status = 404
    with pytest.raises(httpx.HTTPStatusError):
        DiscordWebhook(HOOK).edit(MESSAGE_ID, [CARD])


def test_a_one_way_deal_names_its_city_price_and_saving(app):
    card = deal_embed(deal(), app.index, "USD")
    assert card["title"] == "SAN to NRT (Tokyo, Japan) $300 one way"
    assert card["description"].splitlines() == [
        "Departs 2030-03-01, economy",
        "Typical $600, 50% below (z -3.0)",
        "NH, 1 stop(s)",
    ]
    assert card["color"] == DEAL_COLOR
    assert "tfs=" in card["url"]


def test_a_round_trip_deal_shows_both_dates_and_its_nights(app):
    round_trip = deal(kind="rt", return_date="2030-03-08")
    card = deal_embed(round_trip, app.index, "USD")
    assert card["title"].endswith("$300 round trip")
    assert card["description"].startswith("2030-03-01 to 2030-03-08, 7 nights, economy")


def test_layovers_are_listed_with_their_length(app):
    card = deal_embed(deal(stops=2, via="SEA:130,PDX"), app.index, "USD")
    assert card["description"].endswith("NH, 2 stop(s), via SEA 2h 10m, PDX")


def test_a_nonstop_flight_is_called_nonstop(app):
    card = deal_embed(deal(stops=0), app.index, "USD")
    assert card["description"].endswith("NH, nonstop")


def test_a_deal_without_flight_details_has_no_itinerary_line(app):
    card = deal_embed(deal(carrier=None, stops=None), app.index, "USD")
    assert len(card["description"].splitlines()) == 2


def test_a_cabin_name_is_written_in_plain_words(app):
    card = deal_embed(deal(cabin="premium_economy"), app.index, "USD")
    assert card["description"].startswith("Departs 2030-03-01, premium economy")


def test_a_destination_missing_from_the_airport_index_is_named_by_its_code_alone(app):
    card = deal_embed(deal(destination="HND"), app.index, "USD")
    assert card["title"] == "SAN to HND $300 one way"


def test_a_mistake_fare_is_flagged_in_the_title_and_coloured_apart(app):
    card = deal_embed(deal(tier="mistake"), app.index, "USD")
    assert card["title"].startswith("POSSIBLE MISTAKE FARE SAN to NRT")
    assert card["color"] == MISTAKE_COLOR


def test_an_expired_deal_reads_as_gone_whatever_its_tier(app):
    card = deal_embed(deal(tier="mistake", state="expired"), app.index, "USD")
    assert card["title"].startswith("GONE SAN to NRT")
    assert card["color"] == EXPIRED_COLOR
