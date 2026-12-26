from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime
from imaplib import IMAP4
from typing import ClassVar

import pytest

from flighty.config import MailAccount, load_env
from flighty.tips import mailbox
from flighty.tips.reader import pull_tips
from stored import store_row

ACCOUNT = MailAccount("imap.invalid", "fares", "secret")
NO_SOURCES = {"tips.feeds": "", "tips.pages": "", "tips.bluesky": "", "tips.news_feeds": ""}
PAGE = (
    '<link href="https://fonts.invalid/a.css"><a href="https://deals.invalid/unsubscribe">Stop</a>'
    '<a class="b" href="https://deals.invalid/tokyo?a=1&amp;b=2">See the dates</a>'
)


def newsletter(subject: str, page: str = PAGE) -> EmailMessage:
    message = EmailMessage()
    message["From"] = "Fare Club <news@deals.invalid>"
    message["Subject"] = subject
    message["Date"] = format_datetime(datetime.now(UTC))
    message["Message-ID"] = "<42@deals.invalid>"
    message.set_content("See https://deals.invalid/plain for the dates")
    if page:
        message.add_alternative(page, subtype="html")
    return message


class Server:
    """An IMAP server that hands out each message once."""

    unread: ClassVar[list[EmailMessage]] = []
    refuses = False
    logins = 0

    def __init__(self, host: str, timeout: int):
        self.host = host

    def __enter__(self) -> "Server":
        return self

    def __exit__(self, *failure) -> None:
        return None

    def login(self, user: str, password: str) -> None:
        Server.logins += 1
        if Server.refuses:
            raise IMAP4.error("authentication failed")

    def select(self, folder: str) -> None:
        assert folder == "INBOX"

    def search(self, charset: None, criterion: str) -> tuple[str, list[bytes]]:
        numbers = " ".join(str(number + 1) for number in range(len(Server.unread)))
        return "OK", [numbers.encode()]

    def fetch(self, number: str, parts: str) -> tuple[str, list]:
        content = Server.unread[int(number) - 1].as_bytes()
        return "OK", [(b"1 (RFC822 {9}", content), b")"]


@pytest.fixture
def server(app, monkeypatch):
    monkeypatch.setattr(mailbox, "IMAP4_SSL", Server)
    monkeypatch.setattr(Server, "unread", [])
    monkeypatch.setattr(Server, "refuses", False)
    monkeypatch.setattr(Server, "logins", 0)
    object.__setattr__(app.env, "mail", ACCOUNT)
    app.settings.update(NO_SOURCES)
    store_row(app, "watch_group", name="Home", role="origin", spec="SAN")
    store_row(app, "watch_group", name="Japan", role="destination", spec="Japan")
    return Server


def test_a_newsletter_becomes_a_deal_with_the_first_link_of_its_text(app, server):
    server.unread = [newsletter("San Diego to Tokyo, Japan for $480 roundtrip")]
    (tip,) = pull_tips(app)
    assert (tip.source, tip.price, tip.matched) == ("deals.invalid", 480.0, "San Diego")
    assert tip.link == "https://deals.invalid/tokyo?a=1&b=2"


def test_a_newsletter_without_a_page_gives_the_link_of_its_plain_text():
    item = mailbox.as_item(newsletter("Tokyo", page=""))
    assert item.link == "https://deals.invalid/plain"


def test_a_message_without_any_text_is_known_by_its_id():
    message = EmailMessage()
    message["Message-ID"] = "<42@deals.invalid>"
    message.make_mixed()
    assert mailbox.as_item(message).link == "mid:42@deals.invalid"


def test_a_mailbox_that_refuses_the_password_is_left_alone_for_a_while(app, server, caplog):
    server.refuses = True
    assert pull_tips(app) == []
    assert pull_tips(app) == []
    assert server.logins == 1
    assert "imap://fares@imap.invalid/INBOX failed: authentication failed" in caplog.text
    assert ACCOUNT.password not in caplog.text


def test_the_mail_account_comes_from_the_environment(monkeypatch):
    assert load_env().mail is None
    monkeypatch.setenv("FLIGHTY_MAIL_HOST", ACCOUNT.host)
    monkeypatch.setenv("FLIGHTY_MAIL_USER", ACCOUNT.user)
    monkeypatch.setenv("FLIGHTY_MAIL_PASSWORD", ACCOUNT.password)
    assert load_env().mail == ACCOUNT
    assert ACCOUNT.password not in repr(load_env())
