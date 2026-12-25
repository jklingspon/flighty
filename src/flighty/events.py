"""In-process publish and subscribe for live updates to the web interface."""

import contextlib
import queue
import threading
from typing import Any

SUBSCRIBER_BACKLOG = 200
Message = dict[str, Any]


class EventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue] = set()

    def subscribe(self) -> queue.Queue:
        inbox: queue.Queue = queue.Queue(maxsize=SUBSCRIBER_BACKLOG)
        with self._lock:
            self._subscribers.add(inbox)
        return inbox

    def unsubscribe(self, inbox: queue.Queue) -> None:
        with self._lock:
            self._subscribers.discard(inbox)

    def publish(self, topic: str, data: Message | None = None) -> None:
        message = {"topic": topic, "data": data or {}}
        with self._lock:
            subscribers = list(self._subscribers)
        for inbox in subscribers:
            _offer(inbox, message)


def _offer(inbox: queue.Queue, message: Message) -> None:
    """A subscriber that has stopped reading misses the message."""
    with contextlib.suppress(queue.Full):
        inbox.put_nowait(message)
