"""Alerts that Discord or the phone did not take, kept until a later attempt succeeds."""

import json
import logging
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from flighty.clock import SECONDS_PER_HOUR, now
from flighty.db import Database

logger = logging.getLogger(__name__)
DISCORD, PHONE = "discord", "phone"
KEPT_FOR_S = 6 * SECONDS_PER_HOUR
FIRST_SERVER_ERROR = 500
TOO_MANY_REQUESTS = 429
Message = dict[str, Any]


def keep(db: Database, channel: str, message: Message) -> None:
    db.execute(
        "INSERT INTO unsent_alert(created_at, channel, message) VALUES (?, ?, ?)",
        (now(), channel, json.dumps(message)),
    )


def retry(db: Database, senders: Mapping[str, Callable[[Message], object]]) -> int:
    """Sends what is still fresh, oldest first, and returns how many were delivered."""
    db.execute("DELETE FROM unsent_alert WHERE created_at < ?", (now() - KEPT_FOR_S,))
    delivered = 0
    for alert in db.query("SELECT id, channel, message FROM unsent_alert ORDER BY id"):
        try:
            senders[alert["channel"]](json.loads(alert["message"]))
            delivered += 1
        except httpx.HTTPError as error:
            if not is_refused_for_good(error):
                continue
            logger.warning("%s refused an alert: %s", alert["channel"], error)
        db.execute("DELETE FROM unsent_alert WHERE id = ?", (alert["id"],))
    return delivered


def is_refused_for_good(error: httpx.HTTPError) -> bool:
    """True for a message the service will never take, such as one it calls malformed."""
    if not isinstance(error, httpx.HTTPStatusError):
        return False
    status = error.response.status_code
    return status < FIRST_SERVER_ERROR and status != TOO_MANY_REQUESTS
