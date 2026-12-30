"""Loads OurAirports reference data into the airport table."""

import csv
from pathlib import Path

import httpx

from flighty.db import Database, named, upsert_into
from flighty.geo import CONTINENT_NAMES, IATA_CODE_LENGTH, Airport

SOURCE_BASE = "https://davidmegginson.github.io/ourairports-data"
SIZE_BY_TYPE = {"large_airport": "large", "medium_airport": "medium", "small_airport": "small"}
DOWNLOAD_TIMEOUT_S = 120
STORE_AIRPORT = upsert_into(Airport.TABLE, Airport.column_names(), key=("iata",))
CsvRecord = dict[str, str]
METRO_NAMES = {
    "NRT": "Tokyo",
    "HND": "Tokyo",
    "KIX": "Osaka",
    "ITM": "Osaka",
    "NGO": "Nagoya",
    "CTS": "Sapporo",
    "FUK": "Fukuoka",
    "ICN": "Seoul",
    "TPE": "Taipei",
    "BKK": "Bangkok",
    "MNL": "Manila",
    "KUL": "Kuala Lumpur",
    "LHR": "London",
    "LGW": "London",
    "STN": "London",
    "LTN": "London",
    "CDG": "Paris",
    "ORY": "Paris",
    "FCO": "Rome",
    "CIA": "Rome",
    "MXP": "Milan",
    "LIN": "Milan",
    "BGY": "Milan",
    "FLR": "Florence",
    "VCE": "Venice",
    "NAP": "Naples",
    "EDI": "Edinburgh",
    "MUC": "Munich",
    "ATH": "Athens",
    "OSL": "Oslo",
    "HEL": "Helsinki",
    "KRK": "Krakow",
    "PRG": "Prague",
    "NCE": "Nice",
    "EZE": "Buenos Aires",
    "GRU": "Sao Paulo",
}


def import_reference_data(db: Database, cache_dir: Path) -> int:
    countries = _names_by_code(_fetch_csv(cache_dir, "countries.csv"))
    regions = _names_by_code(_fetch_csv(cache_dir, "regions.csv"))
    airports = [
        _airport(record, countries, regions)
        for record in _fetch_csv(cache_dir, "airports.csv")
        if _is_commercial(record)
    ]
    with db.transaction():
        db.execute("DELETE FROM airport")
        db.executemany(STORE_AIRPORT, [named(airport) for airport in airports])
    return len(airports)


def _fetch_csv(cache_dir: Path, filename: str) -> list[CsvRecord]:
    path = cache_dir / filename
    if not path.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        address = f"{SOURCE_BASE}/{filename}"
        response = httpx.get(address, timeout=DOWNLOAD_TIMEOUT_S, follow_redirects=True)
        response.raise_for_status()
        path.write_bytes(response.content)
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _names_by_code(records: list[CsvRecord]) -> dict[str, str]:
    return {record["code"]: record["name"] for record in records}


def _is_commercial(record: CsvRecord) -> bool:
    has_code = len(record["iata_code"]) == IATA_CODE_LENGTH
    is_scheduled = record["scheduled_service"] == "yes"
    known_continent = record["continent"] in CONTINENT_NAMES
    return has_code and is_scheduled and known_continent and record["type"] in SIZE_BY_TYPE


def _airport(record: CsvRecord, countries: dict[str, str], regions: dict[str, str]) -> Airport:
    iata = record["iata_code"]
    country_code = record["iso_country"]
    return Airport(
        iata=iata,
        name=record["name"],
        city=METRO_NAMES.get(iata, record["municipality"] or record["name"]),
        country_code=country_code,
        country=countries.get(country_code, country_code),
        continent=record["continent"],
        lat=float(record["latitude_deg"]),
        lon=float(record["longitude_deg"]),
        size=SIZE_BY_TYPE[record["type"]],
        region=regions.get(record["iso_region"], ""),
    )
