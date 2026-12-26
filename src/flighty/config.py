"""Process environment and runtime settings stored in the database."""

import json
import os
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from flighty.db import Database
from flighty.travel_windows import parse_windows

CURRENCY = "USD"
SettingValue = bool | int | float | str
KIND_WORDING = {bool: "true or false", int: "a whole number", float: "a number", str: "text"}
DEFAULT_SETTINGS: dict[str, SettingValue] = {
    "scan.enabled": True,
    "scan.min_interval_s": 6.0,
    "scan.daily_budget": 12000,
    "scan.verify_budget_share": 0.3,
    "scan.arm_max_age_h": 96,
    "trip.min_nights": 1,
    "trip.max_nights": 60,
    "trip.min_lead_days": 5,
    "trip.horizon_days": 330,
    "trip.max_stops": 2,
    "travel.windows": "",
    "deal.z_threshold": -2.0,
    "deal.mistake_z": -3.5,
    "deal.mistake_ratio": 0.35,
    "deal.min_price": 15.0,
    "deal.min_history": 8,
    "fare.stale_after_h": 72,
    "fare.expire_after_h": 240,
    "skiplag.min_saving_ratio": 0.2,
    "alert.digest_interval_min": 60,
    "alert.route_cooldown_h": 24,
    "alert.phone_percent_below": 60,
    "alert.discord_webhook_url": "",
    "alert.ntfy_url": "",
    "alert.silence_after_min": 60,
    "audit.min_match_rate": 0.8,
    "sentinel.origins": "LAX, SAN",
    "sentinel.gateways": 4,
    "hunt.searches_per_round": 12,
    "split.hubs": (
        "NRT, HND, KIX, ICN, TPE, HKG, MNL, BKK, SIN, KUL, "
        "LHR, DUB, MAD, LIS, IST, DOH, DXB, BOG, PTY, LIM"
    ),
    "positioning.gateways": "SFO, LAS, PHX, SEA, JFK",
    "tips.enabled": True,
    "tips.feeds": (
        "https://www.theflightdeal.com/feed/, "
        "https://www.theflightdeal.com/category/flight-deals/lax/feed/, "
        "https://faredealalert.com/feed/, https://www.fly4free.com/feed/, "
        "https://www.travelpirates.com/feed, https://www.premium-flights.com/feed/"
    ),
    "tips.pages": (
        "https://www.secretflying.com/errorfare/, https://www.secretflying.com/usa-deals/"
    ),
    "tips.bluesky": (
        "lax.escape.flights, secretflying.bsky.social, goingapp.bsky.social, "
        "businessclassdeals.bsky.social"
    ),
    "tips.news_feeds": (
        "https://onemileatatime.com/feed/, https://viewfromthewing.com/feed/, "
        "https://frequentmiler.com/feed/, https://www.godsavethepoints.com/feed/, "
        "https://www.doctorofcredit.com/feed/, https://www.dansdeals.com/feed/, "
        "https://thriftytraveler.com/feed/, https://boardingarea.com/feed/, "
        "https://news.google.com/rss/search?q=%22mistake+fare%22+OR+%22error+fare%22"
        "&hl=en-US&gl=US&ceid=US:en"
    ),
    "tips.keywords": "Orange County, Southern California",
}


CHECKS = {"travel.windows": (parse_windows, "periods such as 2027-03-10 to 2027-03-25")}


class InvalidSettingError(ValueError):
    """A change names a setting that does not exist or gives it a value of the wrong kind."""


@dataclass(frozen=True)
class MailAccount:
    host: str
    user: str
    password: str = field(repr=False)
    folder: str = "INBOX"

    def __str__(self) -> str:
        return f"imap://{self.user}@{self.host}/{self.folder}"


@dataclass(frozen=True)
class Env:
    data_dir: Path
    host: str
    port: int
    travelpayouts_token: str
    discord_webhook_url: str
    web_dir: Path
    mail: MailAccount | None = None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "flighty.sqlite"


def load_env() -> Env:
    return Env(
        data_dir=Path(os.environ.get("FLIGHTY_DATA_DIR", "./data")).resolve(),
        host=os.environ.get("FLIGHTY_HOST", "127.0.0.1"),
        port=int(os.environ.get("FLIGHTY_PORT", "8787")),
        travelpayouts_token=os.environ.get("TRAVELPAYOUTS_TOKEN", ""),
        discord_webhook_url=os.environ.get("DISCORD_WEBHOOK_URL", ""),
        web_dir=Path(os.environ.get("FLIGHTY_WEB_DIR", "./web/dist")).resolve(),
        mail=_mail_account(),
    )


def _mail_account() -> MailAccount | None:
    host = os.environ.get("FLIGHTY_MAIL_HOST", "")
    if not host:
        return None
    return MailAccount(
        host=host,
        user=os.environ.get("FLIGHTY_MAIL_USER", ""),
        password=os.environ.get("FLIGHTY_MAIL_PASSWORD", ""),
        folder=os.environ.get("FLIGHTY_MAIL_FOLDER", "") or "INBOX",
    )


class Settings:
    """Settings stored in the database, with defaults for the keys never changed.

    All threads share one cached copy, which an update through this object discards.
    """

    def __init__(self, db: Database) -> None:
        self._db = db
        self._lock = threading.Lock()
        self._cached: Mapping[str, SettingValue] | None = None
        self._updates = 0

    def get(self, key: str) -> Any:
        return self._current()[key]

    def all(self) -> dict[str, SettingValue]:
        return dict(self._current())

    def update(self, changes: Mapping[str, Any]) -> None:
        """Stores the changes, or none of them when a key is unknown or a value does not fit."""
        fitted = fitted_to_defaults(changes)
        with self._db.transaction():
            for key, value in fitted.items():
                self._set(key, value)
        with self._lock:
            self._updates += 1
            self._cached = None

    def _current(self) -> Mapping[str, SettingValue]:
        """The cached values, read again when an update has discarded them."""
        with self._lock:
            if self._cached is not None:
                return self._cached
            updates_before_read = self._updates
        values = self._read()
        with self._lock:
            if self._updates == updates_before_read:
                self._cached = values
        return values

    def _read(self) -> Mapping[str, SettingValue]:
        stored_rows = self._db.query("SELECT key, value FROM setting")
        stored = {row["key"]: json.loads(row["value"]) for row in stored_rows}
        return {**DEFAULT_SETTINGS, **stored}

    def _set(self, key: str, value: SettingValue) -> None:
        self._db.execute(
            "INSERT INTO setting(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )


def fitted_to_defaults(changes: Mapping[str, Any]) -> dict[str, SettingValue]:
    """The changes with each value as the type of its default, or an InvalidSettingError."""
    unknown = [key for key in changes if key not in DEFAULT_SETTINGS]
    if unknown:
        raise InvalidSettingError(f"unknown settings: {', '.join(unknown)}")
    return {key: _fitted(key, value) for key, value in changes.items()}


def _fitted(key: str, value: Any) -> SettingValue:
    kind = type(DEFAULT_SETTINGS[key])
    is_switch_given_a_word = kind is bool and value not in (0, 1)
    check, wording = CHECKS.get(key, (kind, KIND_WORDING[kind]))
    try:
        if is_switch_given_a_word:
            raise ValueError(value)
        check(value)
        return kind(value)
    except (AttributeError, TypeError, ValueError) as error:
        raise InvalidSettingError(f"{key} needs {wording}") from error
