"""High-priority phone notifications through an ntfy topic."""

import logging

import httpx

logger = logging.getLogger(__name__)
TIMEOUT_S = 8
URGENT = "urgent"


def push(topic_url: str, title: str, body: str, link: str) -> bool:
    if not topic_url:
        return False
    headers = {"Title": _header_safe(title), "Priority": URGENT, "Click": link, "Tags": "airplane"}
    try:
        response = httpx.post(topic_url, content=body.encode(), headers=headers, timeout=TIMEOUT_S)
        response.raise_for_status()
    except httpx.HTTPError as error:
        logger.warning("ntfy delivery failed: %s", error)
        return False
    return True


def _header_safe(text: str) -> str:
    return text.encode("ascii", "ignore").decode().strip()
