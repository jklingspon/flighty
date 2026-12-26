import queue
from dataclasses import replace

import pytest

from flighty.analysis import insight
from flighty.analysis.deals import load_deal
from flighty.db.rows import Deal
from flighty.providers import Findings, HiddenCityQuote, PriceInsight, Quote
from flighty.scan import intake, jobs
from flighty.scan.ingest import ingest_quotes

DEPART = "2099-03-10"
BACK = "2099-03-17"
EXPLORE = "google-explore"
CACHED = "travelpayouts"
ADD_GROUP = "INSERT INTO watch_group(name, role, spec) VALUES (?, ?, ?)"
ADD_RULE = "INSERT INTO watch_rule(name, origins, destinations, max_price) VALUES (?, ?, ?, ?)"
FOLLOW_UP_ROUTES = [
    (origin, destination)
    for origin in ("SAN", "LAX")
    for destination in ("NRT", "KIX", "CDG", "SEA", "PDX")
]
CHEAP_ROUTES = FOLLOW_UP_ROUTES[:4]
CHEAP_FOLLOW_UP_TAGS = {f"follow:{origin}-{destination}" for origin, destination in CHEAP_ROUTES}


def quote(price: float, destination: str = "NRT", source: str = "google", **changes) -> Quote:
    fare = Quote("SAN", destination, DEPART, "", price, 1, "NH", 700, "", source)
    return replace(fare, **changes)


def found(*quotes: Quote) -> Findings:
    return Findings(list(quotes), [])


def hidden(destination: str, price: float, ticketed: str = "") -> HiddenCityQuote:
    return HiddenCityQuote("SAN", destination, ticketed, DEPART, price, 100.0, "AS", "")


def the_deal(app) -> Deal:
    return load_deal(app.db, app.db.scalar("SELECT id FROM deal"))


def published(inbox: queue.Queue) -> list[dict]:
    messages = []
    while not inbox.empty():
        messages.append(inbox.get_nowait())
    return messages


def queued_tags(app) -> list[str]:
    rows = app.db.query("SELECT tag FROM job WHERE state = 'queued' ORDER BY id")
    return [row["tag"] for row in rows]


def queued_routes(app, tag: str) -> list[tuple[str, str]]:
    routes = []
    while job := jobs.next_search_job(app.db):
        jobs.finish_job(app.db, job.id, ok=True)
        if job.tag == tag:
            routes.append((job.request.origins[0], job.request.destinations[0]))
    return routes


def follow_up_quotes() -> list[Quote]:
    quotes = []
    for origin, destination in FOLLOW_UP_ROUTES:
        price = 50.0 if (origin, destination) in CHEAP_ROUTES else 900.0
        quotes.append(quote(price, destination, EXPLORE, origin=origin))
    return quotes


def test_a_cached_price_below_a_live_deal_is_searched_live(app):
    intake.absorb(app, found(quote(40.0)))
    app.db.execute("DELETE FROM job")
    intake.absorb(app, found(quote(30.0, source=CACHED)))
    assert queued_tags(app) == ["check:SAN-NRT"]
    assert the_deal(app).price == 40.0


def test_a_new_live_mistake_fare_is_announced_published_and_searched_around(app):
    inbox = app.events.subscribe()
    report = intake.absorb(app, found(quote(40.0)))
    deal = the_deal(app)
    assert report.is_hit
    assert deal.alerted_price == 40.0
    assert jobs.progress(app.db, jobs.sweep_tag("SAN", "NRT")).queued == 6
    assert published(inbox) == [{"topic": "deal", "data": {"id": deal.id, "state": "live"}}]


def test_a_sale_is_looked_for_from_the_other_origins_and_at_hubs_in_the_same_country(app):
    app.db.execute(ADD_GROUP, ("Home", "origin", "SAN, LAX"))
    hub_sightings = [
        quote(600.0, "KIX", EXPLORE),
        quote(600.0, "NRT", EXPLORE, depart_date="2099-04-10"),
        quote(700.0, "CDG", EXPLORE),
    ]
    ingest_quotes(app, hub_sightings)
    intake.absorb(app, found(quote(40.0)))
    assert queued_routes(app, f"sale:{the_deal(app).id}") == [("LAX", "NRT"), ("SAN", "KIX")]


def test_a_deal_that_got_cheaper_is_announced_again_without_a_second_round_of_searches(app):
    intake.absorb(app, found(quote(40.0)))
    searches_after_opening = len(queued_tags(app))
    inbox = app.events.subscribe()
    intake.absorb(app, found(quote(30.0, depart_date="2099-03-12")))
    improved = the_deal(app)
    assert improved.alerted_price == 30.0
    assert len(queued_tags(app)) == searches_after_opening
    assert published(inbox) == [{"topic": "deal", "data": {"id": improved.id, "state": "live"}}]


def test_a_deal_from_a_cached_source_stays_a_quiet_candidate_until_verified(app):
    inbox = app.events.subscribe()
    intake.absorb(app, found(quote(40.0, source=CACHED)))
    candidate = the_deal(app)
    assert candidate.state == "candidate"
    assert candidate.alerted_at is None
    assert queued_tags(app) == []
    assert published(inbox) == [
        {"topic": "deal", "data": {"id": candidate.id, "state": "candidate"}}
    ]


def test_ordinary_fares_are_stored_without_any_follow_up(app):
    inbox = app.events.subscribe()
    report = intake.absorb(app, found(quote(600.0), quote(650.0, "KIX")))
    assert report.quotes == 2
    assert not report.deal_changes
    assert queued_tags(app) == []
    assert published(inbox) == []


def test_the_typical_range_reported_with_a_single_fare_is_kept(app):
    typical = PriceInsight(600.0, 550.0, 800.0, ())
    intake.absorb(app, Findings([quote(600.0)], [], typical))
    assert insight.typical_range(app.db, "SAN", "NRT", "ow") == (550.0, 800.0)


def test_a_typical_range_cannot_be_tied_to_one_of_several_fares(app):
    typical = PriceInsight(600.0, 550.0, 800.0, ())
    intake.absorb(app, Findings([quote(600.0), quote(650.0, "KIX")], [], typical))
    assert insight.typical_range(app.db, "SAN", "NRT", "ow") is None


def test_a_live_round_trip_under_the_usual_one_way_price_has_its_one_way_priced(app):
    intake.absorb(app, found(quote(100.0, return_date=BACK)))
    assert f"throwaway:SAN-NRT:{DEPART}" in queued_tags(app)


@pytest.mark.parametrize(
    "fare",
    [
        quote(100.0, return_date=BACK, source=CACHED),
        quote(1500.0, return_date=BACK),
        quote(100.0),
    ],
    ids=["cached round trip", "dear round trip", "one way"],
)
def test_no_one_way_is_priced_for_other_fares(app, fare):
    intake.absorb(app, found(fare))
    assert [tag for tag in queued_tags(app) if tag.startswith("throwaway:")] == []


def test_a_live_fare_under_the_ceiling_of_a_watch_rule_is_recorded_and_published(app):
    app.db.execute(ADD_RULE, ("Tokyo", "SAN", "NRT", 450.0))
    inbox = app.events.subscribe()
    intake.absorb(app, found(quote(420.0)))
    assert app.db.scalar("SELECT alerted_price FROM rule_match") == 420.0
    assert published(inbox) == [{"topic": "deal", "data": {"rule": "Tokyo"}}]
    assert queued_tags(app) == []


def test_a_cached_fare_under_the_ceiling_of_a_watch_rule_is_checked_live_first(app):
    app.db.execute(ADD_RULE, ("Tokyo", "SAN", "NRT", 450.0))
    inbox = app.events.subscribe()
    intake.absorb(app, found(quote(420.0, source=CACHED)))
    intake.absorb(app, found(quote(420.0, source=CACHED)))
    assert queued_tags(app) == [f"match:SAN-NRT:{quote(420.0).depart_date}/"]
    assert app.db.scalar("SELECT COUNT(*) FROM rule_match") == 0
    assert published(inbox) == []


def test_round_trips_follow_the_cheapest_one_ways_and_a_sample_of_the_rest(app):
    intake.follow_up_round_trips(app, follow_up_quotes())
    followed = queued_tags(app)
    assert len(followed) == intake.CHEAP_FOLLOW_UPS + intake.RANDOM_FOLLOW_UPS
    assert set(followed) >= CHEAP_FOLLOW_UP_TAGS
    assert len(set(followed)) == len(followed)


def test_a_small_sweep_is_followed_up_whole(app):
    intake.follow_up_round_trips(app, follow_up_quotes()[:3])
    assert len(queued_tags(app)) == 3


def test_no_follow_up_is_queued_while_the_queue_of_follow_ups_is_full(app):
    for _ in range(intake.FOLLOW_UP_QUEUE_LIMIT):
        jobs.enqueue_round_trip_follow_up(app.db, app.settings, "SAN", "NRT", DEPART)
    intake.follow_up_round_trips(app, follow_up_quotes())
    assert jobs.queued_follow_ups(app.db) == intake.FOLLOW_UP_QUEUE_LIMIT


def test_a_large_hidden_city_saving_without_its_ticketed_city_is_looked_up(app):
    intake.request_hidden_details(app, [hidden("SEA", 60.0)])
    job = jobs.next_skiplagged_job(app.db)
    assert (job.origin, job.destination, job.depart_date) == ("SAN", "SEA", DEPART)


@pytest.mark.parametrize(
    "fare",
    [hidden("SEA", 80.0), hidden("SEA", 60.0, ticketed="PDX"), hidden("ZZZ", 60.0)],
    ids=["small saving", "ticketed city known", "unknown airport"],
)
def test_other_hidden_city_fares_need_no_lookup(app, fare):
    intake.request_hidden_details(app, [fare])
    assert jobs.next_skiplagged_job(app.db) is None
