"""Travelpayouts Data API: fares cached from Aviasales user searches."""

from http import HTTPStatus

import httpx

from flighty.providers import JsonObject, ProviderBlockedError, ProviderError, Quote

SOURCE = "travelpayouts"
LATEST_PRICES_URL = "https://api.travelpayouts.com/aviasales/v3/get_latest_prices"
PAGE_LIMIT = 1000
TIMEOUT_S = 30


class Travelpayouts:
    name = SOURCE

    def __init__(self, token: str, currency: str = "USD") -> None:
        self._token = token
        self._currency = currency.lower()

    @property
    def configured(self) -> bool:
        return bool(self._token)

    def latest(self, origin: str, one_way: bool) -> list[Quote]:
        payload = self._get(self._latest_params(origin, one_way))
        return parse_latest_prices(payload)

    def _latest_params(self, origin: str, one_way: bool) -> dict[str, str | int]:
        return {
            "origin": origin,
            "currency": self._currency,
            "period_type": "year",
            "one_way": str(one_way).lower(),
            "sorting": "price",
            "limit": PAGE_LIMIT,
            "token": self._token,
        }

    def _get(self, params: dict[str, str | int]) -> JsonObject:
        try:
            response = httpx.get(LATEST_PRICES_URL, params=params, timeout=TIMEOUT_S)
        except httpx.HTTPError as error:
            raise ProviderError(str(error)) from error
        if response.status_code == HTTPStatus.TOO_MANY_REQUESTS:
            raise ProviderBlockedError("travelpayouts rate limit")
        if response.status_code != HTTPStatus.OK:
            raise ProviderError(f"travelpayouts HTTP {response.status_code}")
        return response.json()


def parse_latest_prices(payload: JsonObject) -> list[Quote]:
    if not payload.get("success", False):
        raise ProviderError(str(payload.get("error", "travelpayouts request failed")))
    return [_quote(record) for record in payload.get("data", []) if _is_usable(record)]


def _is_usable(record: JsonObject) -> bool:
    has_route = record.get("origin") and record.get("destination")
    return bool(has_route and record.get("depart_date") and record.get("value"))


def _quote(record: JsonObject) -> Quote:
    return Quote(
        origin=record["origin"],
        destination=record["destination"],
        depart_date=record["depart_date"],
        return_date=record.get("return_date") or "",
        price=float(record["value"]),
        stops=record.get("number_of_changes"),
        carrier=None,
        duration_min=record.get("duration"),
        via="",
        source=SOURCE,
    )
