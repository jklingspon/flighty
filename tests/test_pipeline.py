import math
from dataclasses import replace

from flighty.analysis.deals import SELECT_DEAL
from flighty.db.rows import Deal
from flighty.providers import HiddenCityQuote, Quote
from flighty.scan.ingest import LIVE_PRICE_HOLDS_S, ingest_hidden, ingest_quotes
from stored import store_row


def quote(
    price: float,
    depart: str = "2030-03-01",
    source: str = "google",
    back: str = "",
    carrier: str = "ZZ",
) -> Quote:
    return Quote("SAN", "NRT", depart, back, price, 1, carrier, 800, "", source)


def seed_history(app, price: float = 600.0, count: int = 12) -> None:
    days = [f"2030-04-{day:02d}" for day in range(1, count + 1)]
    spread = [price * (1 + 0.02 * (position % 5 - 2)) for position in range(count)]
    ingest_quotes(app, [quote(amount, day) for amount, day in zip(spread, days, strict=True)])


def test_typical_prices_open_no_deal(app):
    seed_history(app)
    report = ingest_quotes(app, [quote(590.0)])
    assert report.deal_changes == []
    assert app.db.scalar("SELECT COUNT(*) FROM deal") == 0


def test_live_low_price_opens_a_live_deal(app):
    seed_history(app)
    report = ingest_quotes(app, [quote(340.0)])
    (deal,) = app.db.select(Deal, SELECT_DEAL)
    assert report.is_hit
    assert deal.state == "live"
    assert deal.tier == "deal"


def test_cached_source_opens_a_candidate(app):
    seed_history(app)
    ingest_quotes(app, [quote(340.0, source="skiplagged")])
    assert app.db.scalar("SELECT state FROM deal") == "candidate"


def test_extreme_price_is_a_mistake_fare(app):
    seed_history(app)
    ingest_quotes(app, [quote(150.0)])
    assert app.db.scalar("SELECT tier FROM deal") == "mistake"


def test_mistake_fare_needs_no_history(app):
    ingest_quotes(app, [quote(40.0)])
    assert app.db.scalar("SELECT tier FROM deal") == "mistake"


def test_cheap_fare_without_history_waits(app):
    ingest_quotes(app, [quote(300.0)])
    assert app.db.scalar("SELECT COUNT(*) FROM deal") == 0


def test_a_base_fare_that_is_ordinary_with_a_carry_on_opens_no_deal(app):
    seed_history(app, price=200.0)
    ingest_quotes(app, [quote(160.0, carrier="NK")])
    assert app.db.scalar("SELECT COUNT(*) FROM deal") == 0
    assert app.db.scalar("SELECT z FROM fare WHERE carrier = 'NK'") > -2


def test_a_legacy_sale_on_a_budget_route_is_judged_against_prices_with_bags(app):
    days = [f"2030-04-{day:02d}" for day in range(1, 13)]
    ingest_quotes(app, [quote(300.0, day, carrier="NK") for day in days])
    ingest_quotes(app, [quote(230.0)])
    assert round(app.db.scalar("SELECT expected FROM fare WHERE carrier = 'ZZ'")) > 330


def test_the_cheapest_quote_of_a_trip_counts_the_carry_on(app):
    ingest_quotes(app, [quote(580.0, carrier="NK"), quote(600.0, carrier="AS")])
    assert app.db.scalar("SELECT carrier FROM fare") == "AS"


def test_a_deal_keeps_the_flight_it_was_opened_with(app):
    seed_history(app)
    ingest_quotes(app, [replace(quote(340.0), flight_numbers="ZG23", link="https://a.test/1")])
    dearer = replace(quote(700.0), flight_numbers="JL61", link="https://a.test/2")
    ingest_quotes(app, [dearer])
    (deal,) = app.db.select(Deal, SELECT_DEAL)
    assert (deal.price, deal.flight_numbers, deal.link) == (340.0, "ZG23", "https://a.test/1")


def test_a_dearer_live_price_for_the_deals_own_dates_has_it_checked_at_once(app):
    seed_history(app)
    ingest_quotes(app, [quote(340.0)])
    assert app.deals.due_for_verification(limit=1) == []
    ingest_quotes(app, [quote(700.0, "2030-03-09")])
    assert app.deals.due_for_verification(limit=1) == []
    ingest_quotes(app, [quote(700.0)])
    assert len(app.deals.due_for_verification(limit=1)) == 1


def test_a_confirmed_deal_takes_the_flight_that_was_found(app):
    seed_history(app)
    ingest_quotes(app, [quote(340.0, source="skiplagged")])
    found = replace(quote(345.0, carrier="JL"), flight_numbers="JL61", t_depart="13:20")
    assert app.deals.apply_verification(app.db.scalar("SELECT id FROM deal"), found) == "live"
    (deal,) = app.db.select(Deal, SELECT_DEAL)
    assert (deal.carrier, deal.flight_numbers, deal.t_depart) == ("JL", "JL61", "13:20")


def test_verification_confirms_then_expires(app):
    seed_history(app)
    ingest_quotes(app, [quote(340.0, source="skiplagged")])
    deal_id = app.db.scalar("SELECT id FROM deal")
    assert app.deals.apply_verification(deal_id, quote(345.0)) == "live"
    assert app.deals.apply_verification(deal_id, quote(610.0)) == "expired"


def test_a_deal_holds_at_its_price_however_often_that_price_is_seen(app):
    seed_history(app)
    ingest_quotes(app, [quote(340.0)])
    for day in range(1, 29):
        ingest_quotes(app, [quote(340.0, f"2030-05-{day:02d}")])
    (deal,) = app.db.select(Deal, SELECT_DEAL)
    assert app.deals.apply_verification(deal.id, quote(340.0)) == "live"
    (confirmed,) = app.db.select(Deal, SELECT_DEAL)
    assert (confirmed.expected, confirmed.tier) == (deal.expected, deal.tier)
    assert math.isclose(confirmed.z, deal.z)


def test_a_cached_price_below_a_live_deal_waits_for_a_live_search(app):
    seed_history(app)
    ingest_quotes(app, [quote(340.0)])
    cached = quote(150.0, "2030-03-05", source="skiplagged")
    (change,) = ingest_quotes(app, [cached]).deal_changes
    (deal,) = app.db.select(Deal, SELECT_DEAL)
    assert (deal.price, deal.depart_date, deal.tier) == (340.0, "2030-03-01", "deal")
    assert change.unconfirmed == cached


def test_a_cached_price_below_a_candidate_replaces_it(app):
    seed_history(app)
    ingest_quotes(app, [quote(340.0, source="skiplagged")])
    ingest_quotes(app, [quote(300.0, "2030-03-05", source="skiplagged")])
    (deal,) = app.db.select(Deal, SELECT_DEAL)
    assert (deal.price, deal.state) == (300.0, "candidate")


def stored_price(app) -> tuple[float, str]:
    return tuple(app.db.one("SELECT price, source FROM fare"))


def test_a_cached_price_does_not_replace_a_fresh_live_one(app):
    ingest_quotes(app, [quote(600.0)])
    ingest_quotes(app, [quote(580.0, source="kiwi")])
    assert stored_price(app) == (600.0, "google")
    assert app.db.scalar("SELECT COUNT(*) FROM observation") == 2
    ingest_quotes(app, [quote(610.0)])
    assert stored_price(app) == (610.0, "google")


def test_a_cached_price_replaces_a_live_one_that_is_hours_old_or_gone(app):
    ingest_quotes(app, [quote(600.0)])
    app.db.execute("UPDATE fare SET last_seen = last_seen - ?", (LIVE_PRICE_HOLDS_S + 60,))
    ingest_quotes(app, [quote(580.0, source="kiwi")])
    assert stored_price(app) == (580.0, "kiwi")
    ingest_quotes(app, [quote(600.0)])
    app.db.execute("UPDATE fare SET state = 'expired'")
    ingest_quotes(app, [quote(590.0, source="kiwi")])
    assert stored_price(app) == (590.0, "kiwi")


def test_two_missed_verifications_expire_a_deal(app):
    seed_history(app)
    ingest_quotes(app, [quote(340.0)])
    deal_id = app.db.scalar("SELECT id FROM deal")
    assert app.deals.apply_verification(deal_id, None) == "live"
    assert app.deals.apply_verification(deal_id, None) == "expired"


def test_one_active_deal_per_route_tracks_the_best_price(app):
    seed_history(app)
    ingest_quotes(app, [quote(340.0)])
    ingest_quotes(app, [quote(300.0, "2030-03-05")])
    (deal,) = app.db.select(Deal, SELECT_DEAL)
    assert deal.price == 300.0
    assert deal.depart_date == "2030-03-05"


def test_hidden_city_needs_a_real_saving(app):
    worthwhile = HiddenCityQuote("SAN", "SEA", "PDX", "2030-03-01", 60.0, 100.0, "AS", "")
    marginal = HiddenCityQuote("SAN", "SEA", "PDX", "2030-03-02", 95.0, 100.0, "AS", "")
    assert ingest_hidden(app, [worthwhile, marginal]) == 1


def test_a_flight_between_two_foreign_stops_is_stored_and_is_no_deal(app):
    store_row(app, "watch_group", name="Home", role="origin", spec="LAX")
    ingest_quotes(app, [quote(40.0)])
    assert app.db.scalar("SELECT COUNT(*) FROM fare") == 1
    assert app.db.scalar("SELECT COUNT(*) FROM deal") == 0
