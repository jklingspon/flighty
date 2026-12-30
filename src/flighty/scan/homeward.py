"""Sweeps one-way fares home from every watched place, the second half of a two-ticket trip."""

from flighty.analysis.traffic import main_airports_first
from flighty.app import App
from flighty.clock import days_from_today
from flighty.geo.groups import enabled_airports
from flighty.providers import AreaRequest
from flighty.scan import area_sweep
from flighty.scan.sentinel import Slot
from flighty.trip import ECONOMY, ONE_WAY

PARTS_OF_THE_HORIZON = 4
MOST_HOME_AIRPORTS = 15


def slots(app: App) -> list[Slot]:
    """One slot per watched area and quarter of the travel horizon."""
    return [
        Slot(area, f"home {part}", ECONOMY, weight, ONE_WAY)
        for area, weight in area_sweep.watched_area_weights(app).items()
        for part in range(PARTS_OF_THE_HORIZON)
    ]


def request_for(app: App, slot: Slot) -> AreaRequest:
    settings = app.settings
    part = int(slot.target.removeprefix("home "))
    lead_days, horizon_days = settings.get("trip.min_lead_days"), settings.get("trip.horizon_days")
    days_per_part = (horizon_days - lead_days) // PARTS_OF_THE_HORIZON
    first_day = lead_days + part * days_per_part
    home = main_airports_first(app.db, enabled_airports(app.db, app.index, "origin"))
    return AreaRequest(
        origin=area_sweep.country_codes(app).get(slot.origin, slot.origin),
        area=",".join(home[:MOST_HOME_AIRPORTS]),
        first_date=days_from_today(first_day).isoformat(),
        last_date=days_from_today(first_day + days_per_part).isoformat(),
        max_stops=settings.get("trip.max_stops"),
        area_name="home",
        per_city=False,
    )
