"""Deal newsletters, read from a mailbox that receives nothing else."""

import html
import re
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import parseaddr
from imaplib import IMAP4, IMAP4_SSL

from flighty.config import MailAccount
from flighty.tips.sources import Fetcher, Item, t_written

TIMEOUT_S = 20
MESSAGES_PER_VISIT = 50
MAIL_FAILURES = (IMAP4.error, OSError)
ANCHOR_LINK = re.compile(r'<a\b[^>]*?href="(https://[^"]+)"', re.IGNORECASE)
PLAIN_LINK = re.compile(r"https://[^\s<>\"']+")


def read_mailbox(fetcher: Fetcher, account: MailAccount) -> list[Item]:
    """The unread newsletters, which the server marks as read once they are fetched."""
    name = str(account)
    if not fetcher.is_due(name):
        return []
    try:
        messages = _unread_messages(account)
    except MAIL_FAILURES:
        fetcher.pause(name)
        raise
    fetcher.schedule(name)
    return [as_item(message) for message in messages]


def as_item(message: EmailMessage) -> Item:
    _, sender = parseaddr(message.get("From", ""))
    return Item(
        source=sender.rpartition("@")[2],
        title=" ".join(message.get("Subject", "").split()),
        link=_first_link(message) or f"mid:{message.get('Message-ID', '').strip('<> ')}",
        published_at=t_written(message.get("Date")),
    )


def _unread_messages(account: MailAccount) -> list[EmailMessage]:
    with IMAP4_SSL(account.host, timeout=TIMEOUT_S) as server:
        server.login(account.user, account.password)
        server.select(account.folder)
        _, (numbers,) = server.search(None, "UNSEEN")
        unread = numbers.split()[:MESSAGES_PER_VISIT]
        return [_fetch(server, number.decode()) for number in unread]


def _fetch(server: IMAP4_SSL, number: str) -> EmailMessage:
    _, ((_, content), *_) = server.fetch(number, "(RFC822)")
    return message_from_bytes(content, policy=policy.default)


def _first_link(message: EmailMessage) -> str:
    part = message.get_body(("html", "plain"))
    if part is None:
        return ""
    text = part.get_payload(decode=True).decode(errors="replace")
    pattern = ANCHOR_LINK if part.get_content_subtype() == "html" else PLAIN_LINK
    links = [html.unescape(link) for link in pattern.findall(text)]
    return next((link for link in links if "unsubscribe" not in link.lower()), "")
