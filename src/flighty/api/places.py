"""The places a request names, refused with the name when one is unknown."""

from fastapi import HTTPException

from flighty.app import App
from flighty.geo.groups import Resolution, enabled_airports, resolve_places, resolve_spec

BAD_REQUEST = 400


def places_named(app: App, text: str) -> Resolution:
    found = resolve_places(app.db, app.index, text)
    if found.unresolved:
        raise HTTPException(BAD_REQUEST, f"unknown place: {', '.join(found.unresolved)}")
    return found


def places_named_or_home(app: App, text: str) -> Resolution:
    if text.strip():
        return places_named(app, text)
    return resolve_spec(app.index, ", ".join(enabled_airports(app.db, app.index, "origin")))
