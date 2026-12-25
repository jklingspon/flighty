import httpx
import pytest

from flighty.providers import ProviderBlockedError, ProviderError
from flighty.providers.travelpayouts import (
    LATEST_PRICES_URL,
    Travelpayouts,
    parse_latest_prices,
)

TO_TOKYO = {
    "origin": "SAN",
    "destination": "NRT",
    "depart_date": "2099-03-01",
    "return_date": "2099-03-08",
    "value": 512.4,
    "number_of_changes": 1,
    "duration": 780,
}
TO_SEATTLE = {"origin": "SAN", "destination": "SEA", "depart_date": "2099-03-02", "value": 79}
LATEST = {"success": True, "data": [TO_TOKYO, TO_SEATTLE]}


class Api:
    """Stands in for httpx.get and keeps the request it was sent."""

    def __init__(self, status_code: int = 200, payload: dict | None = None) -> None:
        self.status_code = status_code
        self.payload = payload
        self.address = ""
        self.params = {}

    def __call__(self, address: str, params: dict, **options) -> httpx.Response:
        self.address = address
        self.params = params
        return httpx.Response(self.status_code, json=self.payload)


def answering(monkeypatch, status_code: int = 200, payload: dict | None = None) -> Api:
    api = Api(status_code, payload)
    monkeypatch.setattr(httpx, "get", api)
    return api


def test_latest_prices_become_quotes(monkeypatch):
    answering(monkeypatch, payload=LATEST)
    tokyo, seattle = Travelpayouts("token").latest("SAN", one_way=False)
    assert tokyo.key == ("SAN", "NRT", "2099-03-01", "2099-03-08")
    assert (tokyo.price, tokyo.stops, tokyo.duration_min) == (512.4, 1, 780)
    assert (tokyo.source, tokyo.carrier) == ("travelpayouts", None)
    assert (seattle.kind, seattle.price, seattle.stops) == ("ow", 79.0, None)


def test_the_request_names_the_origin_the_trip_type_and_the_token(monkeypatch):
    api = answering(monkeypatch, payload=LATEST)
    Travelpayouts("token", currency="EUR").latest("SAN", one_way=True)
    assert api.address == LATEST_PRICES_URL
    assert (api.params["origin"], api.params["one_way"]) == ("SAN", "true")
    assert (api.params["currency"], api.params["token"]) == ("eur", "token")
    Travelpayouts("token").latest("SAN", one_way=False)
    assert api.params["one_way"] == "false"


def test_it_is_configured_only_with_a_token():
    assert Travelpayouts("token").configured
    assert not Travelpayouts("").configured


@pytest.mark.parametrize("missing", ["origin", "destination", "depart_date", "value"])
def test_a_record_without_a_route_a_date_or_a_price_is_skipped(missing):
    incomplete = {field: value for field, value in TO_TOKYO.items() if field != missing}
    quotes = parse_latest_prices({"success": True, "data": [incomplete, TO_SEATTLE]})
    assert [quote.destination for quote in quotes] == ["SEA"]


def test_a_free_fare_and_a_missing_list_yield_no_quotes():
    assert parse_latest_prices({"success": True, "data": [TO_TOKYO | {"value": 0}]}) == []
    assert parse_latest_prices({"success": True}) == []


def test_a_null_return_date_is_a_one_way():
    (quote,) = parse_latest_prices({"success": True, "data": [TO_TOKYO | {"return_date": None}]})
    assert quote.return_date == ""


def test_a_refused_request_carries_the_reason_of_the_api():
    with pytest.raises(ProviderError, match="token is invalid"):
        parse_latest_prices({"success": False, "error": "token is invalid"})
    with pytest.raises(ProviderError, match="travelpayouts request failed"):
        parse_latest_prices({})


def test_a_rate_limit_asks_the_caller_to_back_off(monkeypatch):
    answering(monkeypatch, status_code=429)
    with pytest.raises(ProviderBlockedError, match="rate limit"):
        Travelpayouts("token").latest("SAN", one_way=True)


def test_another_http_error_fails_this_request_only(monkeypatch):
    answering(monkeypatch, status_code=503, payload=LATEST)
    with pytest.raises(ProviderError, match="travelpayouts HTTP 503") as raised:
        Travelpayouts("token").latest("SAN", one_way=True)
    assert not isinstance(raised.value, ProviderBlockedError)


def test_a_network_failure_is_a_provider_error(monkeypatch):
    def unreachable(address: str, **options) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out")

    monkeypatch.setattr(httpx, "get", unreachable)
    with pytest.raises(ProviderError, match="timed out"):
        Travelpayouts("token").latest("SAN", one_way=True)
