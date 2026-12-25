from factories import stored_fare
from flighty.db import insert_into, named
from flighty.db.rows import Fare
from flighty.providers.google import MAX_AIRPORTS_PER_SIDE
from flighty.tips.interests import (
    EN_DASH,
    Interests,
    is_gone,
    load_interests,
    match_origin,
    origin_keywords,
)

STORE_FARE = insert_into(Fare.TABLE, Fare.column_names())
ADD_GROUP = "INSERT INTO watch_group(name, role, spec, enabled) VALUES (?, ?, ?, ?)"


def watch(app, name: str, role: str, spec: str, enabled: bool = True) -> None:
    app.db.execute(ADD_GROUP, (name, role, spec, int(enabled)))


def store_fares_to(app, destination: str, count: int) -> None:
    for day in range(1, count + 1):
        fare = stored_fare(destination=destination, depart_date=f"2099-03-{day:02d}")
        app.db.execute(STORE_FARE, named(fare))


def test_origin_words_are_the_configured_ones_and_each_origin_by_code_and_city(app):
    watch(app, "Home", "origin", "SAN, LAX")
    keywords = origin_keywords(app)
    assert keywords[:4] == ["Southern California", "Orange County", "Los Angeles", "San Diego"]
    assert set(keywords[4:]) == {"SAN", "LAX"}


def test_disabled_origins_and_destinations_add_no_origin_words(app):
    app.settings.update({"tips.keywords": " , Baja ,"})
    watch(app, "Paused", "origin", "SEA", enabled=False)
    watch(app, "Japan", "destination", "Japan")
    assert origin_keywords(app) == ["Baja"]


def test_a_title_is_matched_to_the_origin_and_the_wanted_city_it_names(app):
    watch(app, "Home", "origin", "SAN")
    watch(app, "Japan", "destination", "Japan")
    interests = load_interests(app)
    title = "Mistake fare: San Diego to Tokyo for $199"
    assert interests.origin_in(title) == "San Diego"
    assert interests.destinations_in(title) == ("NRT",)


def test_only_the_far_end_of_a_dashed_route_is_a_destination():
    interests = Interests(["Los Angeles"], {"New York": ("JFK",), "Tokyo": ("NRT",)})
    assert interests.destinations_in(f"Delta: New York {EN_DASH} Phoenix. $97") == ()
    assert interests.destinations_in(f"ANA: Los Angeles {EN_DASH} Tokyo, Japan. $640") == ("NRT",)


def test_a_two_way_fare_that_ends_at_home_is_a_deal_to_where_it_starts():
    interests = Interests(["Los Angeles"], {"New York": ("JFK",), "Tokyo": ("NRT",)})
    two_way = f"Delta: New York {EN_DASH} {{city}} (and vice versa). $177. Roundtrip"
    assert interests.destinations_in(two_way.format(city="Los Angeles")) == ("JFK",)
    assert interests.destinations_in(two_way.format(city="Phoenix")) == ()


def test_a_country_names_its_airports_with_the_most_fares_first(app):
    watch(app, "Japan", "destination", "Japan")
    store_fares_to(app, "KIX", count=1)
    store_fares_to(app, "NRT", count=3)
    interests = load_interests(app)
    assert interests.destinations_in("Vancouver to Japan for $300") == ("NRT", "KIX")


def test_a_city_and_its_country_in_one_title_list_each_airport_once(app):
    watch(app, "Japan", "destination", "Japan")
    interests = load_interests(app)
    assert interests.destinations_in("Seattle to Osaka, Japan for $300") == ("KIX", "NRT")


def test_destinations_of_a_disabled_group_are_not_wanted(app):
    watch(app, "Japan", "destination", "Japan", enabled=False)
    watch(app, "Paris", "destination", "CDG")
    interests = load_interests(app)
    assert interests.destinations_in("Seattle to Tokyo for $300") == ()
    assert interests.destinations_in("Seattle to Paris for $300") == ("CDG",)


def test_without_wanted_destinations_no_title_names_one(app):
    watch(app, "Home", "origin", "SAN")
    assert load_interests(app).destinations_in("San Diego to Tokyo for $199") == ()


def test_the_longest_place_name_in_a_title_wins():
    interests = Interests([], {"Mexico": ("MEX",), "New Mexico": ("ABQ",)})
    assert interests.destinations_in("Chicago to New Mexico for $99") == ("ABQ",)


def test_a_place_inside_a_longer_word_is_not_a_destination():
    interests = Interests([], {"Paris": ("CDG",)})
    assert interests.destinations_in("Boston to Parisian suburbs") == ()


def test_a_title_names_no_more_airports_than_one_search_takes():
    every_airport = tuple(f"A{number:02d}" for number in range(MAX_AIRPORTS_PER_SIDE + 2))
    interests = Interests([], {"Europe": every_airport})
    assert interests.destinations_in("Denver to Europe") == every_airport[:MAX_AIRPORTS_PER_SIDE]


def test_city_names_match_whatever_their_case():
    assert match_origin("SAN DIEGO to Lima $250", ["San Diego", "SAN"]) == "San Diego"


def test_wording_for_a_deal_that_is_over_is_recognised():
    assert is_gone("DEAL GONE: Boston to Bergen $410")
    assert is_gone("[Expired] Los Angeles to Tokyo")
    assert is_gone("This fare is no longer available")
    assert not is_gone("Going fast: Los Angeles to Tokyo")
