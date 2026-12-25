import queue

from flighty.events import SUBSCRIBER_BACKLOG, EventBus


def received(inbox: queue.Queue) -> list[dict]:
    messages = []
    while not inbox.empty():
        messages.append(inbox.get_nowait())
    return messages


def test_a_subscriber_receives_what_is_published_in_order():
    bus = EventBus()
    inbox = bus.subscribe()
    bus.publish("deal", {"id": 7})
    bus.publish("probe", {"provider": "google"})
    assert received(inbox) == [
        {"topic": "deal", "data": {"id": 7}},
        {"topic": "probe", "data": {"provider": "google"}},
    ]


def test_a_message_published_without_data_carries_an_empty_mapping():
    bus = EventBus()
    inbox = bus.subscribe()
    bus.publish("tip")
    assert received(inbox) == [{"topic": "tip", "data": {}}]


def test_every_subscriber_receives_the_whole_stream():
    bus = EventBus()
    first = bus.subscribe()
    second = bus.subscribe()
    bus.publish("job", {"tag": "sweep"})
    assert received(first) == received(second) == [{"topic": "job", "data": {"tag": "sweep"}}]


def test_nothing_published_before_subscribing_is_delivered():
    bus = EventBus()
    bus.publish("deal", {"id": 1})
    assert received(bus.subscribe()) == []


def test_an_unsubscribed_inbox_receives_nothing_more():
    bus = EventBus()
    inbox = bus.subscribe()
    bus.publish("deal", {"id": 1})
    bus.unsubscribe(inbox)
    bus.publish("deal", {"id": 2})
    assert received(inbox) == [{"topic": "deal", "data": {"id": 1}}]


def test_unsubscribing_an_unknown_inbox_leaves_the_others_subscribed():
    bus = EventBus()
    inbox = bus.subscribe()
    bus.unsubscribe(queue.Queue())
    bus.publish("deal")
    assert len(received(inbox)) == 1


def test_a_subscriber_that_stopped_reading_misses_messages_while_others_get_them():
    bus = EventBus()
    stalled = bus.subscribe()
    reading = bus.subscribe()
    for number in range(SUBSCRIBER_BACKLOG):
        bus.publish("probe", {"number": number})
    received(reading)
    bus.publish("deal", {"id": 9})
    backlog = received(stalled)
    assert len(backlog) == SUBSCRIBER_BACKLOG
    assert backlog[-1]["topic"] == "probe"
    assert received(reading) == [{"topic": "deal", "data": {"id": 9}}]
