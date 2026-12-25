import httpx
import pytest

from flighty.alerts.push import push

TOPIC = "https://ntfy.invalid/fares"
LINK = "https://www.google.com/travel/flights?tfs=abc"


class Phone:
    def __init__(self):
        self.notifications = []
        self.status = 200
        self.reachable = True

    def deliver(self, url: str, **notification) -> httpx.Response:
        if not self.reachable:
            raise httpx.ConnectTimeout("ntfy did not answer")
        self.notifications.append({"url": url, **notification})
        return httpx.Response(self.status, request=httpx.Request("POST", url))


@pytest.fixture
def phone(monkeypatch):
    phone = Phone()
    monkeypatch.setattr(httpx, "post", phone.deliver)
    return phone


def test_a_notification_is_posted_to_the_topic_as_urgent_with_its_link(phone):
    assert push(TOPIC, "Mistake fare SAN to NRT $120", "economy, 2030-03-01", LINK)
    (notification,) = phone.notifications
    assert notification["url"] == TOPIC
    assert notification["content"] == b"economy, 2030-03-01"
    assert notification["headers"]["Title"] == "Mistake fare SAN to NRT $120"
    assert notification["headers"]["Priority"] == "urgent"
    assert notification["headers"]["Click"] == LINK


def test_nothing_is_sent_without_a_topic(phone):
    assert not push("", "Mistake fare", "body", LINK)
    assert phone.notifications == []


def test_characters_a_header_cannot_carry_are_dropped_from_the_title(phone):
    push(TOPIC, " Zürich for €99 ", "body", "")
    assert phone.notifications[0]["headers"]["Title"] == "Zrich for 99"


def test_a_body_outside_ascii_is_sent_as_utf8(phone):
    push(TOPIC, "Deal", "Zürich €99", "")
    assert phone.notifications[0]["content"].decode() == "Zürich €99"


def test_a_refused_notification_counts_as_not_delivered(phone):
    phone.status = 429
    assert not push(TOPIC, "Mistake fare", "body", LINK)


def test_an_unreachable_server_counts_as_not_delivered(phone):
    phone.reachable = False
    assert not push(TOPIC, "Mistake fare", "body", LINK)
