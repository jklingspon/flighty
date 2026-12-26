import threading
from functools import partial

import pytest

from flighty.config import DEFAULT_SETTINGS, InvalidSettingError, Settings

WRITES = 40
READERS = 4


def statements_run_by(app, call) -> list[str]:
    statements: list[str] = []
    app.db.conn.set_trace_callback(statements.append)
    try:
        call()
    finally:
        app.db.conn.set_trace_callback(None)
    return statements


def read_many_settings(app) -> None:
    for key in DEFAULT_SETTINGS:
        app.settings.get(key)


def test_a_setting_never_changed_has_its_default(app):
    assert app.settings.get("trip.max_stops") == DEFAULT_SETTINGS["trip.max_stops"]
    assert app.settings.all() == DEFAULT_SETTINGS


def test_settings_are_read_from_the_database_once(app):
    app.settings.get("trip.max_stops")
    assert statements_run_by(app, partial(read_many_settings, app)) == []


def test_an_update_is_seen_by_the_next_read(app):
    app.settings.get("trip.max_stops")
    app.settings.update({"trip.max_stops": 0})
    assert app.settings.get("trip.max_stops") == 0
    assert Settings(app.db).get("trip.max_stops") == 0


def test_a_value_is_stored_with_the_type_of_its_default(app):
    app.settings.update({"trip.max_stops": "2", "scan.enabled": 0, "tips.keywords": 978})
    assert app.settings.get("trip.max_stops") == 2
    assert app.settings.get("scan.enabled") is False
    assert app.settings.get("tips.keywords") == "978"


def test_an_unknown_key_is_refused_and_nothing_of_the_update_is_stored(app):
    with pytest.raises(InvalidSettingError):
        app.settings.update({"trip.max_stops": 0, "no.such.setting": 1})
    assert app.settings.get("trip.max_stops") == DEFAULT_SETTINGS["trip.max_stops"]


def test_the_returned_copy_can_be_changed_without_changing_the_settings(app):
    copy = app.settings.all()
    copy["trip.max_stops"] = 0
    assert app.settings.get("trip.max_stops") == 2


def test_values_read_while_an_update_lands_are_not_kept(app, monkeypatch):
    settings = app.settings
    read_from_database = settings._read

    def read_then_update_once():
        values = read_from_database()
        monkeypatch.setattr(settings, "_read", read_from_database)
        settings.update({"trip.max_stops": 0})
        return values

    monkeypatch.setattr(settings, "_read", read_then_update_once)
    assert settings.get("trip.max_stops") == DEFAULT_SETTINGS["trip.max_stops"]
    assert settings.get("trip.max_stops") == 0


def test_threads_reading_during_updates_end_on_the_last_value(app):
    settings = app.settings
    seen_while_writing: list[int] = []
    seen_afterwards: list[int] = []
    writing = threading.Event()
    writing.set()

    def read_until_the_writer_stops() -> None:
        while writing.is_set():
            seen_while_writing.append(settings.get("trip.horizon_days"))
        seen_afterwards.append(settings.get("trip.horizon_days"))

    readers = [threading.Thread(target=read_until_the_writer_stops) for _ in range(READERS)]
    for reader in readers:
        reader.start()
    for days in range(1, WRITES + 1):
        settings.update({"trip.horizon_days": days})
    writing.clear()
    for reader in readers:
        reader.join()
    written = {DEFAULT_SETTINGS["trip.horizon_days"], *range(1, WRITES + 1)}
    assert set(seen_while_writing) <= written
    assert seen_afterwards == [WRITES] * READERS


def test_travel_windows_that_cannot_be_read_are_refused(app):
    with pytest.raises(InvalidSettingError, match="needs periods such as"):
        app.settings.update({"travel.windows": "in March"})
    app.settings.update({"travel.windows": "2027-03-10 to 2027-03-25"})
    assert app.settings.get("travel.windows") == "2027-03-10 to 2027-03-25"
