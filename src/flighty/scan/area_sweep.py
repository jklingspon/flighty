"""The sentinel sweep of whole countries and continents over the travel horizon, through Kiwi."""

from flighty.app import App
from flighty.clock import days_from_today
from flighty.geo import CONTINENT_NAMES
from flighty.geo.groups import load_groups
from flighty.providers import AreaRequest
from flighty.scan import positioning, sentinel
from flighty.scan.sentinel import UNWEIGHTED, Slot
from flighty.trip import ECONOMY, KINDS, ROUND_TRIP

CONTINENT_PRIORITY = 4.0
GATEWAY_SHARE = 0.25
BUSINESS = "business"


def slots(app: App) -> list[Slot]:
    """Economy to every area one way and round trip, and business to the far gateways."""
    origins = sentinel.sweep_origins(app.settings)
    areas = _continent_weights(app) | _watched_area_weights(app)
    economy = [
        Slot(origin, area, ECONOMY, weight, kind)
        for origin in origins
        for area, weight in areas.items()
        for kind in KINDS
        if area != origin
    ]
    business = [
        Slot(slot.origin, slot.target, BUSINESS, slot.weight, ROUND_TRIP)
        for slot in sentinel.gateway_slots(app)
        if sentinel.is_long_haul(app, slot.origin, slot.target)
    ]
    return economy + business


def gateway_slots(app: App) -> list[Slot]:
    """Economy round trips abroad from the other gateways, swept less often than from home."""
    abroad = {
        area: weight
        for area, weight in (_continent_weights(app) | _watched_area_weights(app)).items()
        if area not in app.index and area != CONTINENT_NAMES["NA"]
    }
    return [
        Slot(gateway, area, ECONOMY, weight * GATEWAY_SHARE, ROUND_TRIP)
        for gateway in positioning.gateways(app)
        for area, weight in abroad.items()
    ]


def request_for(app: App, slot: Slot) -> AreaRequest:
    settings = app.settings
    stay = (settings.get("trip.min_nights"), settings.get("trip.max_nights"))
    return AreaRequest(
        origin=slot.origin,
        area=_country_codes(app).get(slot.target, slot.target),
        first_date=days_from_today(settings.get("trip.min_lead_days")).isoformat(),
        last_date=days_from_today(settings.get("trip.horizon_days")).isoformat(),
        nights=stay if slot.kind == ROUND_TRIP else None,
        max_stops=settings.get("trip.max_stops"),
        cabin=slot.cabin,
        area_name=slot.target,
    )


def _continent_weights(app: App) -> dict[str, float]:
    """A mistake fare is among the cheapest of its continent, so continents come up most often."""
    interest = sentinel.interest_by_region(app)
    return {
        name: CONTINENT_PRIORITY * interest.get(code, UNWEIGHTED)
        for code, name in CONTINENT_NAMES.items()
    }


def _watched_area_weights(app: App) -> dict[str, float]:
    """The countries of the enabled destination groups, and single airports in a home country."""
    home_countries = _home_countries(app)
    weights: dict[str, float] = {}
    for group in load_groups(app.db, app.index, role="destination"):
        airports = [app.index.get(code) for code in group.airports if group.enabled]
        for airport in airports:
            is_domestic = airport.country in home_countries
            area = airport.iata if is_domestic else airport.country
            weights[area] = max(weights.get(area, 0.0), group.weight)
    return weights


def _home_countries(app: App) -> set[str]:
    origins = [app.index.get(code) for code in sentinel.sweep_origins(app.settings)]
    return {origin.country for origin in origins if origin}


def _country_codes(app: App) -> dict[str, str]:
    """Codes keep the country of Georgia apart from the state."""
    return {airport.country: airport.country_code for airport in app.index.all()}
