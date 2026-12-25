from flighty.providers import Quote, SearchRequest
from flighty.scan import sentinel
from flighty.scan.jobs import FinishedSearch


def sweep_price(price: float, destination: str = "NRT", cabin: str = "business") -> Quote:
    return Quote(
        "LAX", destination, "2099-03-09", "", price, 0, "NH", 700, "", "google-explore", cabin
    )


def collapses_after(app, usual_prices: list[float], price: float) -> list[sentinel.Collapse]:
    for usual in usual_prices:
        sentinel.judge_sweep(app, [sweep_price(usual)])
    return sentinel.judge_sweep(app, [sweep_price(price)])


def test_price_at_half_its_usual_level_is_a_collapse(app):
    (collapse,) = collapses_after(app, [2400.0, 2500.0, 2600.0, 2500.0], 1100.0)
    assert collapse.usual == 2500.0
    assert collapse.quote.cabin == "business"


def test_ordinary_movement_and_thin_history_raise_nothing(app):
    assert collapses_after(app, [2400.0, 2500.0, 2600.0, 2500.0], 1900.0) == []
    assert sentinel.judge_sweep(app, [sweep_price(900.0, destination="KIX")]) == []


def test_long_haul_fare_below_the_distance_floor_needs_no_history(app):
    (collapse,) = sentinel.judge_sweep(app, [sweep_price(60.0, cabin="economy")])
    assert collapse.reason == "below the per-distance floor"


def test_same_route_is_not_raised_twice_in_a_row(app):
    (collapse,) = collapses_after(app, [2400.0, 2500.0, 2600.0, 2500.0], 1100.0)
    sentinel.store_hit(app.db, collapse)
    assert sentinel.judge_sweep(app, [sweep_price(1000.0)]) == []


def test_live_search_result_is_written_beside_the_collapse(app):
    (collapse,) = collapses_after(app, [2400.0, 2500.0, 2600.0, 2500.0], 1100.0)
    hit_id = sentinel.store_hit(app.db, collapse)
    request = SearchRequest(("LAX",), ("NRT",), "2099-03-09")
    live_search = FinishedSearch(f"sentinel:{hit_id}", request, [sweep_price(1150.0)])
    sentinel.record(app.db, live_search)
    assert app.db.scalar("SELECT confirmed_one_way FROM sentinel_hit") == 1150.0


def test_slots_rotate_so_the_stalest_runs_next(app):
    every_slot = sentinel.slots(app.settings)
    first = sentinel.stalest_slot(app.db, every_slot)
    sentinel.mark_run(app.db, first)
    assert sentinel.stalest_slot(app.db, every_slot) != first
    assert len(every_slot) == 24
