"""Time zones of airports, for departure times that are printed in local time."""

from datetime import date, datetime, time
from functools import cache
from zoneinfo import ZoneInfo

import airportsdata


def departure_zone(iata: str, iso_date: str) -> str:
    """The short name of the airport's time zone on a date, such as GMT, BST or UTC-3."""
    zone = _zone_names().get(iata)
    if not zone or not iso_date:
        return ""
    noon = datetime.combine(date.fromisoformat(iso_date), time(hour=12), ZoneInfo(zone))
    name = noon.tzname()
    return _offset_name(name) if name[0] in "+-" else name


@cache
def _zone_names() -> dict[str, str]:
    return {iata: airport["tz"] for iata, airport in airportsdata.load("IATA").items()}


def _offset_name(offset: str) -> str:
    """Zones without a name of their own come as +07 or +0530."""
    sign, hours, minutes = offset[0], int(offset[1:3]), offset[3:]
    if not hours and not minutes:
        return "UTC"
    return f"UTC{sign}{hours}" + (f":{minutes}" if minutes else "")
