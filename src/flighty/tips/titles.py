"""Reads the route, the price and the state of a deal from its title."""

import re
from collections.abc import Callable
from dataclasses import dataclass

EN_DASH, EM_DASH = "\N{EN DASH}", "\N{EM DASH}"
ARROW, TWO_WAY_ARROW = "\N{RIGHTWARDS ARROW}", "\N{LEFT RIGHT ARROW}"
DASHES = f"{EN_DASH}{EM_DASH}{ARROW}{TWO_WAY_ARROW}-"
MISTAKE_PATTERN = re.compile(
    r"\b(?:mistake|error|glitch)[\s-]*(?:fare|pric)"
    r"|\b(?:fare|price|pricing)[\s-]*(?:mistake|error|glitch)"
    r"|mispric|fat.finger",
    re.IGNORECASE,
)
GONE_PATTERN = re.compile(
    r"\b(?:deal|fare|price)s?\s+(?:is\s+)?(?:gone|dead)\b|\[(?:gone|dead)\]"
    r"|\bexpired\b|\bno longer available\b",
    re.IGNORECASE,
)
FLIGHT_PATTERN = re.compile(
    r"\b(?:flights?|fares?|fly|round[\s-]?trip|one[\s-]way|non-?stop)\b", re.IGNORECASE
)
BOTH_WAYS_PATTERN = re.compile(rf"\bvice versa\b|\bto/from\b|{TWO_WAY_ARROW}", re.IGNORECASE)
SEPARATOR = re.compile(
    rf"\s+(?i:to/from|to|[{DASHES}])\s+|(?<=[A-Z]{{3}})[{DASHES}](?=[A-Z]{{3}}\b)"
)
FROM = re.compile(r"\s+from\s+", re.IGNORECASE)
END_OF_PLACES = re.compile(
    rf"[$€£(\[|!]|(?<!\bst)\.(?:\s|$)|\s(?:for|from|with|on|in|starting|[{DASHES}])\s",
    re.IGNORECASE,
)
AIRLINE = re.compile(r"\bAir [A-Z]\w+(?: [A-Z]\w+)?|\b\w+ (?:Airlines?|Airways|Air)\b")
SAVING_BEFORE = re.compile(r"\b(?:save|saving|up to)\s*$", re.IGNORECASE)
SAVING_AFTER = re.compile(r"\s*off\b", re.IGNORECASE)
AMOUNT = r"\d[\d,]*(?:\.\d\d)?"
CODES = "USD|CAD|AUD|EUR|GBP"
PRICE_PATTERN = re.compile(
    rf"(?P<sign>US\$|CA\$|C\$|A\$|[$€£])\s?(?P<amount>{AMOUNT})(?:\s?(?P<code>{CODES})\b)?"
    rf"|(?P<amount_first>{AMOUNT})\s?(?P<sign_after>€|£|(?:{CODES})\b)"
)
SIGN_CURRENCIES = {"$": "USD", "US$": "USD", "C$": "CAD", "CA$": "CAD", "A$": "AUD"} | {
    "€": "EUR",
    "£": "GBP",
}


@dataclass(frozen=True)
class Route:
    departure: str
    arrival: str
    both_ways: bool


def find_route(title: str, names_place: Callable[[str], bool]) -> Route | None:
    """The first split that leaves from a known place, else the first to a known place."""
    if not is_about_flights(title):
        return None
    splits = _splits(title)
    for route in splits:
        leaves_from_place = names_place(AIRLINE.sub("", route.departure))
        if leaves_from_place and _could_be_a_place(route.arrival, names_place):
            return route
    return next((route for route in splits if route.departure and names_place(route.arrival)), None)


def _splits(title: str) -> list[Route]:
    """Every way to read the title as a route, those that put the departure first leading."""
    both_ways = bool(BOTH_WAYS_PATTERN.search(title))
    forward = [
        Route(_without_label(title[: found.start()]), _places_part(title[found.end() :]), both_ways)
        for found in SEPARATOR.finditer(title)
    ]
    backward = [
        Route(_places_part(title[found.end() :]), _without_label(title[: found.start()]), both_ways)
        for found in FROM.finditer(title)
    ]
    return forward + backward


def price_in(title: str, currency: str) -> float | None:
    """The first price in the wanted currency that is not the amount of a saving."""
    for found in PRICE_PATTERN.finditer(title):
        is_saving = SAVING_BEFORE.search(title[: found.start()])
        if is_saving or SAVING_AFTER.match(title[found.end() :]):
            continue
        if _currency_of(found) == currency:
            return float((found["amount"] or found["amount_first"]).replace(",", ""))
    return None


def is_mistake(title: str) -> bool:
    return bool(MISTAKE_PATTERN.search(title))


def is_gone(title: str) -> bool:
    return bool(GONE_PATTERN.search(title))


def is_about_flights(title: str) -> bool:
    return bool(FLIGHT_PATTERN.search(title) or PRICE_PATTERN.search(title))


def _currency_of(price: re.Match) -> str:
    sign = price["code"] or price["sign"] or price["sign_after"]
    return SIGN_CURRENCIES.get(sign, sign)


def _without_label(departure: str) -> str:
    return departure.rsplit(": ", 1)[-1]


def _places_part(text: str) -> str:
    return END_OF_PLACES.split(text, maxsplit=1)[0].strip()


def _could_be_a_place(text: str, names_place: Callable[[str], bool]) -> bool:
    return text[:1].isupper() or names_place(text)
