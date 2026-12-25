from flighty.geo.groups import resolve_spec


def test_codes_countries_and_continents_resolve(app):
    assert resolve_spec(app.index, "sea, PDX").airports == ("SEA", "PDX")
    assert resolve_spec(app.index, "Japan").airports == ("KIX", "NRT")
    europe = resolve_spec(app.index, "Europe")
    assert europe.airports == ("CDG",)
    assert europe.continents == ("EU",)


def test_unknown_tokens_are_reported(app):
    resolution = resolve_spec(app.index, "SEA, Atlantis")
    assert resolution.airports == ("SEA",)
    assert resolution.unresolved == ("Atlantis",)


def test_city_names_resolve(app):
    assert resolve_spec(app.index, "Tokyo").airports == ("NRT",)
