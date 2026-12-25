import httpx
import pytest

from flighty.app import (
    EXPLORE_INTERVAL_S,
    KIWI_INTERVAL_S,
    SKIPLAGGED_INTERVAL_S,
    TRAVELPAYOUTS_INTERVAL_S,
    build_app,
)
from flighty.config import Env
from flighty.geo.groups import DEFAULT_GROUPS, load_groups
from reference_files import COMMERCIAL_AIRPORTS, write_reference_files

WEBHOOK = "https://discord.example/webhook"


@pytest.fixture
def env(tmp_path):
    write_reference_files(tmp_path / "ref")
    return Env(tmp_path, "127.0.0.1", 0, "", WEBHOOK, tmp_path / "web")


def group_names(app) -> set[str]:
    return {group.name for group in load_groups(app.db, app.index)}


def refuse_download(address: str, **options) -> httpx.Response:
    raise AssertionError(f"downloaded {address}")


def test_a_new_data_directory_gets_the_airports_and_the_default_groups(env):
    app = build_app(env)
    default_names = {name for name, _, _, _ in DEFAULT_GROUPS}
    assert {airport.iata for airport in app.index.all()} == COMMERCIAL_AIRPORTS
    assert group_names(app) == default_names
    assert env.db_path.exists()


def test_an_existing_database_keeps_its_airports_and_groups(env, monkeypatch):
    first = build_app(env)
    first.db.execute("DELETE FROM airport WHERE iata = 'AVX'")
    first.db.execute("DELETE FROM watch_group WHERE name = 'Europe'")
    (env.data_dir / "ref" / "airports.csv").unlink()
    monkeypatch.setattr(httpx, "get", refuse_download)
    again = build_app(env)
    assert "AVX" not in again.index
    assert "Europe" not in group_names(again)
    assert len(group_names(again)) == len(DEFAULT_GROUPS) - 1


def test_the_default_groups_resolve_against_the_imported_airports(env):
    app = build_app(env)
    groups = {group.name: group for group in load_groups(app.db, app.index)}
    assert groups["Japan"].airports == ("NRT",)
    assert groups["SoCal"].airports == ("SAN",)
    assert groups["SoCal"].unresolved == ("SNA", "LAX", "TIJ")


def test_travelpayouts_is_configured_only_with_a_token(env):
    with_token = Env(env.data_dir, env.host, env.port, "secret", "", env.web_dir)
    assert not build_app(env).travelpayouts.configured
    assert build_app(with_token).travelpayouts.configured


def test_providers_are_paced_by_the_settings_and_the_fixed_intervals(env):
    build_app(env).settings.update({"scan.min_interval_s": 2.5})
    throttles = build_app(env).throttles
    intervals = {name: throttle.min_interval_s for name, throttle in throttles.items()}
    assert intervals == {
        "google": 2.5,
        "google-explore": EXPLORE_INTERVAL_S,
        "skiplagged": SKIPLAGGED_INTERVAL_S,
        "kiwi": KIWI_INTERVAL_S,
        "travelpayouts": TRAVELPAYOUTS_INTERVAL_S,
    }


def test_the_stored_currency_reaches_the_app_and_its_providers(env):
    build_app(env).settings.update({"currency": "EUR"})
    app = build_app(env)
    assert app.currency == "EUR"
    assert app.google._locale()["currency"] == "EUR"
    assert app.travelpayouts._latest_params("SAN", one_way=True)["currency"] == "eur"


def test_a_first_start_that_cannot_download_the_airports_fails(tmp_path, monkeypatch):
    def unreachable(address: str, **options) -> httpx.Response:
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(httpx, "get", unreachable)
    empty_env = Env(tmp_path, "127.0.0.1", 0, "", "", tmp_path / "web")
    with pytest.raises(httpx.ConnectError):
        build_app(empty_env)
