"""Compares place names the way people type them."""

import re
import unicodedata

OTHER_NAMES = {
    "america": "united states",
    "britain": "united kingdom",
    "burma": "myanmar",
    "czechia": "czech republic",
    "great britain": "united kingdom",
    "holland": "netherlands",
    "ivory coast": "cote d'ivoire",
    "korea": "south korea",
    "turkiye": "turkey",
    "uae": "united arab emirates",
    "uk": "united kingdom",
    "usa": "united states",
}
CITY_SEPARATORS = re.compile(r"[(),/]")


def plain(name: str) -> str:
    """Lower case without accents, so that Malaga finds Málaga."""
    decomposed = unicodedata.normalize("NFKD", name.strip().lower())
    return "".join(letter for letter in decomposed if not unicodedata.combining(letter))


def usual_name(name: str) -> str:
    typed = plain(name)
    return OTHER_NAMES.get(typed, typed)


def city_names(city: str) -> set[str]:
    """Every name in a city field such as 'Köln (Cologne)'."""
    return {plain(part) for part in CITY_SEPARATORS.split(city) if part.strip()}


def has_words(name: str, words: str) -> bool:
    return f" {words} " in f" {plain(name)} "
