from typing import ClassVar

import httpx
import pytest

from flighty.alerts import alerter as alerter_module
from flighty.analysis.deals import PRICE_ROSE
from flighty.providers import Quote
from flighty.scan.ingest import ingest_quotes


class RecordingWebhook:
    posts: ClassVar[list] = []
    edits: ClassVar[list] = []

    def __init__(self, url: str):
        self.url = url

    def post(self, embeds: list[dict]) -> str:
        RecordingWebhook.posts.append(embeds)
        return f"message-{len(RecordingWebhook.posts)}"

    def edit(self, message_id: str, embeds: list[dict]) -> None:
        RecordingWebhook.edits.append((message_id, embeds))


class UnreachableWebhook(RecordingWebhook):
    def post(self, embeds: list[dict]) -> str:
        raise httpx.ConnectError("discord is unreachable")


@pytest.fixture
def webhook(app, monkeypatch):
    RecordingWebhook.posts = []
    RecordingWebhook.edits = []
    monkeypatch.setattr(alerter_module, "DiscordWebhook", RecordingWebhook)
    app.settings.update({"alert.discord_webhook_url": "https://discord.invalid/hook"})
    return RecordingWebhook


def open_deal(app, price: float) -> int:
    history = [
        Quote("SAN", "NRT", f"2030-04-{day:02d}", "", 600.0 + day, 1, "ZZ", 800, "", "google")
        for day in range(1, 13)
    ]
    ingest_quotes(app, history)
    ingest_quotes(app, [Quote("SAN", "NRT", "2030-03-01", "", price, 1, "ZZ", 800, "", "google")])
    return app.db.scalar("SELECT id FROM deal")


def test_mistake_fare_is_posted_once_and_edited_when_gone(app, webhook):
    deal_id = open_deal(app, 120.0)
    app.alerter.announce_urgent(deal_id)
    app.alerter.announce_urgent(deal_id)
    assert len(webhook.posts) == 1
    assert "POSSIBLE MISTAKE FARE" in webhook.posts[0][0]["title"]
    app.deals.expire(deal_id, PRICE_ROSE, 640.0)
    expired = app.db.one("SELECT expiry_reason, expired_price FROM deal WHERE id = ?", (deal_id,))
    assert tuple(expired) == (PRICE_ROSE, 640.0)
    app.alerter.mark_expired(deal_id)
    message_id, embeds = webhook.edits[0]
    assert message_id == "message-1"
    assert embeds[0]["title"].startswith("GONE")


def test_ordinary_deals_wait_for_the_digest(app, webhook):
    deal_id = open_deal(app, 330.0)
    app.alerter.announce_urgent(deal_id)
    assert webhook.posts == []
    assert app.alerter.flush_digest() == 1
    assert app.alerter.flush_digest() == 0
    assert len(webhook.posts) == 1


def test_a_failed_post_is_tried_again_at_the_next_digest(app, webhook, monkeypatch):
    deal_id = open_deal(app, 330.0)
    monkeypatch.setattr(alerter_module, "DiscordWebhook", UnreachableWebhook)
    assert app.alerter.flush_digest() == 0
    assert app.db.scalar("SELECT alerted_at FROM deal WHERE id = ?", (deal_id,)) is None
    monkeypatch.setattr(alerter_module, "DiscordWebhook", RecordingWebhook)
    assert app.alerter.flush_digest() == 1
    assert len(webhook.posts) == 1
    assert app.db.scalar("SELECT discord_message_id FROM deal") == "message-1"


def test_deals_are_linked_to_a_search_of_their_dates(app, webhook):
    app.alerter.announce_urgent(open_deal(app, 120.0))
    assert "tfs=" in webhook.posts[0][0]["url"]


def test_nothing_is_sent_without_a_webhook(app, monkeypatch):
    monkeypatch.setattr(alerter_module, "DiscordWebhook", RecordingWebhook)
    RecordingWebhook.posts = []
    deal_id = open_deal(app, 120.0)
    app.alerter.announce_urgent(deal_id)
    assert RecordingWebhook.posts == []
