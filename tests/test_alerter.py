from typing import Any

import httpx
import pytest

from flighty.alerts.alerter import (
    BOOKING_NOTE,
    MAX_TITLE_CHARS,
    TEST_TITLE,
    Alerter,
    ChannelCheck,
)
from flighty.alerts.rules import Match, WatchRule
from flighty.clock import SECONDS_PER_HOUR, now
from flighty.db import insert_into
from flighty.db.rows import SentinelHit
from flighty.links import SEARCH_PAGE
from flighty.providers import Quote
from flighty.scan.sentinel import BELOW_FLOOR, Collapse
from flighty.tips.reader import Tip

HOOK = "https://discord.invalid/api/webhooks/1/token"
ENV_HOOK = "https://discord.invalid/api/webhooks/2/from-env"
NTFY = "https://ntfy.invalid/fares"
STORED_LINK = "https://www.google.com/travel/flights/booking?tfs=exact"
ROUTES = [
    (origin, destination)
    for origin in ("SAN", "LAX", "SEA", "PDX")
    for destination in ("NRT", "KIX", "CDG")
]
DEAL_DEFAULTS = {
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
    "source": "google",
    "created_at": 0,
    "next_verify_at": 0,
    "verify_interval_s": 1800,
    "alerted_at": None,
    "alerted_price": None,
    "expired_at": None,
}
STORE_DEAL = insert_into("deal", tuple(DEAL_DEFAULTS))
TOKYO_RULE = WatchRule(
    id=1,
    name="Tokyo in spring",
    origins=frozenset({"SAN"}),
    destinations=frozenset({"NRT"}),
    trip="any",
    depart_from="",
    depart_to="",
    min_nights=0,
    max_nights=365,
    max_price=450.0,
    max_stops=2,
)


class Outbox:
    def __init__(self):
        self.messages = []
        self.edits = []
        self.pushes = []
        self.discord_is_down = False
        self.ntfy_status = 200

    def post(self, url: str, **sent) -> httpx.Response:
        if url == NTFY:
            self.pushes.append(sent)
            return httpx.Response(self.ntfy_status, request=httpx.Request("POST", url))
        self._reach_discord()
        self.messages.append({"url": url, "embeds": sent["json"]["embeds"]})
        message = {"id": f"message-{len(self.messages)}"}
        return httpx.Response(200, json=message, request=httpx.Request("POST", url))

    def patch(self, url: str, **sent) -> httpx.Response:
        self._reach_discord()
        self.edits.append({"url": url, "embeds": sent["json"]["embeds"]})
        return httpx.Response(200, json={}, request=httpx.Request("PATCH", url))

    def _reach_discord(self) -> None:
        if self.discord_is_down:
            raise httpx.ConnectError("discord is unreachable")


@pytest.fixture
def outbox(app, monkeypatch):
    outbox = Outbox()
    monkeypatch.setattr(httpx, "post", outbox.post)
    monkeypatch.setattr(httpx, "patch", outbox.patch)
    app.settings.update({"alert.discord_webhook_url": HOOK, "alert.ntfy_url": NTFY})
    return outbox


def store_deal(app, **fields: Any) -> int:
    return app.db.execute(STORE_DEAL, DEAL_DEFAULTS | fields).lastrowid


def sweep_quote(link: str = "") -> Quote:
    return Quote(
        "SAN", "NRT", "2030-03-01", "2030-03-08", 420.0, 1, "NH", 700, "", "google", link=link
    )


def tip(title: str, mistake: bool) -> Tip:
    return Tip(
        "fly4free.com",
        title,
        "https://fly4free.invalid/post",
        now(),
        199.0,
        "SAN",
        ("NRT",),
        mistake,
    )


def test_a_silent_source_is_reported_on_discord_and_on_the_phone(app, outbox):
    app.alerter.announce_silence("google", 20)
    (message,) = outbox.messages
    (pushed,) = outbox.pushes
    assert message["embeds"][0]["title"] == "flighty gets no answer from google"
    assert "20 minutes" in message["embeds"][0]["description"]
    assert pushed["headers"]["Title"] == "flighty gets no answer from google"
    assert b"20 minutes" in pushed["content"]


def test_the_phone_is_still_notified_while_discord_is_down(app, outbox):
    outbox.discord_is_down = True
    app.alerter.announce_silence("google", 20)
    assert outbox.messages == []
    assert len(outbox.pushes) == 1


def test_the_webhook_of_the_environment_serves_until_one_is_set(app, outbox):
    app.settings.update({"alert.discord_webhook_url": ""})
    alerter = Alerter(app.db, app.settings, app.index, ENV_HOOK)
    alerter.announce_silence("google", 20)
    app.settings.update({"alert.discord_webhook_url": HOOK})
    alerter.announce_silence("google", 40)
    assert [message["url"] for message in outbox.messages] == [ENV_HOOK, HOOK]


def test_a_mistake_fare_is_pushed_to_the_phone_with_its_usual_price(app, outbox):
    deal_id = store_deal(app, tier="mistake", price=120.0)
    app.alerter.announce_urgent(deal_id)
    (pushed,) = outbox.pushes
    assert pushed["headers"]["Title"] == "Mistake fare SAN to NRT $120"
    assert pushed["content"].decode().startswith("economy, 2030-03-01, usually about $600.")
    assert pushed["headers"]["Click"].startswith(SEARCH_PAGE)


def test_a_mistake_fare_is_pushed_once_while_discord_is_down(app, outbox):
    deal_id = store_deal(app, tier="mistake", price=120.0)
    outbox.discord_is_down = True
    app.alerter.announce_urgent(deal_id)
    app.alerter.announce_urgent(deal_id)
    outbox.discord_is_down = False
    app.alerter.announce_urgent(deal_id)
    app.alerter.announce_urgent(deal_id)
    assert len(outbox.pushes) == 1
    assert len(outbox.messages) == 1


def test_a_refused_push_is_tried_again_without_a_second_discord_message(app, outbox):
    deal_id = store_deal(app, tier="mistake", price=120.0)
    outbox.ntfy_status = 503
    app.alerter.announce_urgent(deal_id)
    outbox.ntfy_status = 200
    app.alerter.announce_urgent(deal_id)
    app.alerter.announce_urgent(deal_id)
    assert len(outbox.pushes) == 2
    assert len(outbox.messages) == 1


def test_a_mistake_fare_is_pushed_again_after_a_clear_price_drop(app, outbox):
    deal_id = store_deal(app, tier="mistake", price=120.0)
    app.alerter.announce_urgent(deal_id)
    app.db.execute("UPDATE deal SET price = 115.0 WHERE id = ?", (deal_id,))
    app.alerter.announce_urgent(deal_id)
    app.db.execute("UPDATE deal SET price = 90.0 WHERE id = ?", (deal_id,))
    app.alerter.announce_urgent(deal_id)
    titles = [pushed["headers"]["Title"] for pushed in outbox.pushes]
    assert titles == ["Mistake fare SAN to NRT $120", "Mistake fare SAN to NRT $90"]


def test_a_mistake_on_a_route_announced_lately_at_a_similar_price_stays_quiet(app, outbox):
    store_deal(app, state="expired", alerted_at=now(), alerted_price=125.0, expired_at=now())
    deal_id = store_deal(app, tier="mistake", price=120.0)
    app.alerter.announce_urgent(deal_id)
    assert outbox.messages == []
    assert outbox.pushes == []


def test_a_test_message_goes_through_each_configured_channel(app, outbox):
    checks = app.alerter.send_test_messages()
    assert checks == [ChannelCheck("discord", True), ChannelCheck("ntfy", True)]
    assert outbox.messages[0]["embeds"][0]["title"] == TEST_TITLE
    assert outbox.pushes[0]["headers"]["Title"] == TEST_TITLE


def test_a_test_message_reports_why_a_channel_did_not_take_it(app, outbox):
    outbox.discord_is_down = True
    outbox.ntfy_status = 403
    discord, ntfy = app.alerter.send_test_messages()
    assert discord.failure == "discord is unreachable"
    assert "403" in ntfy.failure


def test_a_channel_without_an_address_is_not_tested(app, outbox):
    app.settings.update({"alert.discord_webhook_url": "", "alert.ntfy_url": ""})
    checks = app.alerter.send_test_messages()
    assert checks == [ChannelCheck("discord", False), ChannelCheck("ntfy", False)]
    assert outbox.messages == []
    assert outbox.pushes == []


def test_an_unknown_deal_announces_nothing(app, outbox):
    app.alerter.announce_urgent(404)
    assert outbox.messages == []
    assert outbox.pushes == []


def test_a_published_mistake_fare_goes_to_discord_and_to_the_phone(app, outbox):
    app.alerter.announce_tip(tip("Error fare San Diego to Tokyo $199", mistake=True))
    (message,) = outbox.messages
    (pushed,) = outbox.pushes
    described = "Published by fly4free.com: mistake fare from SAN to NRT"
    assert message["embeds"][0]["description"] == described
    assert message["embeds"][0]["url"] == "https://fly4free.invalid/post"
    assert pushed["content"].decode() == f"{described}. {BOOKING_NOTE}"


def test_an_ordinary_published_deal_stays_off_the_phone(app, outbox):
    app.alerter.announce_tip(tip("San Diego to Tokyo $199", mistake=False))
    assert len(outbox.messages) == 1
    assert outbox.pushes == []


def test_a_long_tip_title_is_cut_to_what_discord_accepts(app, outbox):
    app.alerter.announce_tip(tip("San Diego to Tokyo " * 40, mistake=False))
    assert len(outbox.messages[0]["embeds"][0]["title"]) == MAX_TITLE_CHARS


def test_a_price_collapse_is_announced_as_unconfirmed_with_its_usual_price(app, outbox):
    quote = Quote(
        "LAX", "NRT", "2030-03-09", "", 1100.0, 0, "NH", 700, "", "google-explore", "business"
    )
    app.alerter.announce_collapses([Collapse(quote, 2500.0, "half its usual sweep price or less")])
    card = outbox.messages[0]["embeds"][0]
    (pushed,) = outbox.pushes
    assert card["title"] == "PRICE COLLAPSE LAX to NRT $1100"
    assert "business, one way on 2030-03-09" in card["description"]
    assert "usually about $2500" in card["description"]
    assert "Unconfirmed" in card["description"]
    assert pushed["headers"]["Title"] == "Price collapse LAX to NRT $1100"
    assert pushed["headers"]["Click"] == card["url"]


def test_a_collapsed_round_trip_is_announced_with_both_dates_and_its_booking_link(app, outbox):
    back, link = "2030-03-20", "https://kiwi.com/u/example"
    quote = Quote("LAX", "NRT", "2030-03-09", back, 400.0, 0, "NH", 700, "", "kiwi", link=link)
    app.alerter.announce_collapses([Collapse(quote, 706.0, "below its usual cheapest date")])
    card = outbox.messages[0]["embeds"][0]
    assert "economy, round trip 2030-03-09 to 2030-03-20" in card["description"]
    assert card["url"] == link


def test_a_watched_trip_is_announced_with_its_ceiling_and_the_stored_booking_link(app, outbox):
    app.alerter.announce_rule_matches([Match(TOKYO_RULE, sweep_quote(link=STORED_LINK))])
    card = outbox.messages[0]["embeds"][0]
    assert card["title"] == "WATCHED SAN to NRT $420"
    assert card["url"] == STORED_LINK
    assert card["description"] == "Tokyo in spring (ceiling $450)\n2030-03-01 to 2030-03-08"
    assert outbox.pushes == []


def test_a_watched_trip_without_a_stored_link_opens_a_search_of_its_dates(app, outbox):
    app.alerter.announce_rule_matches([Match(TOKYO_RULE, sweep_quote())])
    assert outbox.messages[0]["embeds"][0]["url"].startswith(SEARCH_PAGE)


def test_the_digest_posts_the_most_underpriced_first_and_ten_deals_to_a_message(app, outbox):
    for position, (origin, destination) in enumerate(ROUTES):
        store_deal(app, origin=origin, destination=destination, z=-2.0 - position)
    assert app.alerter.flush_digest() == len(ROUTES)
    first_message, second_message = outbox.messages
    assert len(first_message["embeds"]) == 10
    assert len(second_message["embeds"]) == 2
    assert first_message["embeds"][0]["title"].startswith("PDX to CDG")


def test_a_gone_deal_is_struck_in_the_message_it_shared_with_others(app, outbox):
    gone_id = store_deal(app)
    store_deal(app, destination="KIX")
    app.alerter.flush_digest()
    app.deals.expire(gone_id, "price rose", 640.0)
    app.alerter.mark_expired(gone_id)
    (edit,) = outbox.edits
    titles = [card["title"] for card in edit["embeds"]]
    assert edit["url"] == f"{HOOK}/messages/message-1"
    assert titles[0].startswith("GONE SAN to NRT")
    assert titles[1].startswith("SAN to KIX")


def test_a_deal_that_was_never_posted_has_no_message_to_strike(app, outbox):
    deal_id = store_deal(app)
    app.deals.expire(deal_id, "price rose", 640.0)
    app.alerter.mark_expired(deal_id)
    app.alerter.mark_expired(404)
    assert outbox.edits == []


def test_a_failed_edit_leaves_the_deal_expired_and_raises_nothing(app, outbox):
    deal_id = store_deal(app)
    app.alerter.flush_digest()
    app.deals.expire(deal_id, "price rose", 640.0)
    outbox.discord_is_down = True
    app.alerter.mark_expired(deal_id)
    assert outbox.edits == []
    assert app.db.scalar("SELECT state FROM deal WHERE id = ?", (deal_id,)) == "expired"


def test_a_route_announced_within_the_cooldown_is_quiet_unless_clearly_cheaper(app, outbox):
    store_deal(app, state="expired", alerted_at=now(), alerted_price=300.0, expired_at=now())
    similar_id = store_deal(app, price=290.0)
    assert app.alerter.flush_digest() == 0
    app.db.execute("UPDATE deal SET price = 260.0 WHERE id = ?", (similar_id,))
    assert app.alerter.flush_digest() == 1


def test_a_route_is_announced_again_once_its_cooldown_has_passed(app, outbox):
    t_last_alert = now() - 25 * SECONDS_PER_HOUR
    store_deal(app, state="expired", alerted_at=t_last_alert, alerted_price=300.0)
    store_deal(app, price=290.0)
    assert app.alerter.flush_digest() == 1


def test_deals_outside_the_travel_windows_stay_quiet_unless_they_are_mistakes(app, outbox):
    app.settings.update({"travel.windows": "2031-01-01 to 2031-02-01"})
    cheap = store_deal(app, price=100.0, expected=900.0)
    app.alerter.announce_urgent(cheap)
    assert app.alerter.flush_digest() == 0
    assert outbox.messages == outbox.pushes == []
    mistake = store_deal(app, destination="CDG", price=100.0, expected=900.0, tier="mistake")
    app.alerter.announce_urgent(mistake)
    assert len(outbox.messages) == len(outbox.pushes) == 1


def test_an_announced_deal_returns_to_the_digest_after_a_clear_price_drop(app, outbox):
    deal_id = store_deal(app, price=330.0)
    app.alerter.flush_digest()
    app.db.execute("UPDATE deal SET price = 310.0 WHERE id = ?", (deal_id,))
    assert app.alerter.flush_digest() == 0
    app.db.execute("UPDATE deal SET price = 290.0 WHERE id = ?", (deal_id,))
    assert app.alerter.flush_digest() == 1
    assert app.db.scalar("SELECT alerted_price FROM deal WHERE id = ?", (deal_id,)) == 290.0


@pytest.mark.parametrize(
    "earlier",
    [
        {"depart_date": "2030-04-20", "expired_at": now()},
        {"depart_date": "2030-03-01", "expired_at": now() - 4 * SECONDS_PER_HOUR},
    ],
    ids=["another month", "gone for hours"],
)
def test_a_route_is_news_on_other_dates_and_when_a_gone_fare_returns(app, outbox, earlier):
    store_deal(app, state="expired", alerted_at=now(), alerted_price=300.0, **earlier)
    store_deal(app, price=290.0)
    assert app.alerter.flush_digest() == 1


def test_a_deal_far_below_its_typical_price_reaches_the_phone_without_being_a_mistake(app, outbox):
    ordinary_id = store_deal(app, price=300.0)
    app.alerter.announce_urgent(ordinary_id)
    assert outbox.pushes == []
    cheap_id = store_deal(app, destination="KIX", price=230.0)
    app.alerter.announce_urgent(cheap_id)
    (pushed,) = outbox.pushes
    assert pushed["headers"]["Title"] == "Deal SAN to KIX $230"


def test_the_collapses_of_one_sweep_share_one_message_on_the_phone(app, outbox):
    reason = "30% or more below its usual cheapest date"
    collapses = [
        Collapse(
            Quote("LAX", code, "2030-03-09", "", 200.0, 0, "NH", 700, "", "kiwi"), 500.0, reason
        )
        for code in ("NRT", "KIX", "CDG")
    ]
    app.alerter.announce_collapses(collapses)
    (message,) = outbox.messages
    (pushed,) = outbox.pushes
    assert len(message["embeds"]) == 3
    assert pushed["headers"]["Title"] == "3 price collapses"
    assert b"LAX to KIX $200 (usually about $500), one way on 2030-03-09" in pushed["content"]


def test_a_sweep_without_a_collapse_sends_nothing(app, outbox):
    app.alerter.announce_collapses([])
    assert (outbox.messages, outbox.pushes) == ([], [])


def test_a_price_under_the_floor_is_not_called_usual(app, outbox):
    quote = Quote("LAX", "NRT", "2030-03-09", "", 60.0, 0, "NH", 700, "", "google-explore")
    app.alerter.announce_collapses([Collapse(quote, 105.0, BELOW_FLOOR)])
    card = outbox.messages[0]["embeds"][0]
    assert "floor for this distance $105" in card["description"]
    assert "usually" not in card["description"]


@pytest.mark.parametrize(
    ("live_price", "title", "found"),
    [
        (430.0, "CONFIRMED LAX to NRT", "found $430"),
        (900.0, "NOT CONFIRMED LAX to NRT", "found $900"),
        (None, "NOT CONFIRMED LAX to NRT", "found no fare"),
    ],
)
def test_a_collapse_is_confirmed_or_withdrawn_after_its_live_search(
    app, outbox, live_price, title, found
):
    hit = SentinelHit(
        1, 0, "LAX", "NRT", "economy", "2030-03-09", 410.0, 900.0, "", live_price, None, "", now()
    )
    app.alerter.announce_checked_collapse(hit)
    card = outbox.messages[0]["embeds"][0]
    assert card["title"] == title
    assert found in card["description"]
    assert outbox.pushes[0]["headers"]["Title"] == title


def test_a_message_that_a_channel_did_not_take_is_sent_later(app, outbox):
    outbox.discord_is_down = True
    outbox.ntfy_status = 503
    app.alerter.announce_tip(tip("Mistake fare: San Diego to Tokyo", mistake=True))
    assert app.alerter.retry_unsent() == 0
    outbox.discord_is_down = False
    outbox.ntfy_status = 200
    assert app.alerter.retry_unsent() == 2
    assert outbox.messages[0]["embeds"][0]["title"] == "Mistake fare: San Diego to Tokyo"
    assert app.alerter.retry_unsent() == 0


def test_a_message_the_service_calls_malformed_is_not_sent_again(app, outbox):
    outbox.ntfy_status = 400
    app.alerter.announce_silence("google", 20)
    app.alerter.retry_unsent()
    assert app.db.scalar("SELECT COUNT(*) FROM unsent_alert") == 0


def test_a_message_that_fails_for_six_hours_is_dropped(app, outbox):
    outbox.ntfy_status = 503
    app.alerter.announce_silence("google", 20)
    app.db.execute("UPDATE unsent_alert SET created_at = created_at - 7 * 3600")
    app.alerter.retry_unsent()
    assert app.db.scalar("SELECT COUNT(*) FROM unsent_alert") == 0
