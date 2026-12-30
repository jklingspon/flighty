from flighty.clock import days_from_today
from flighty.geo.groups import seed_default_groups
from flighty.scan import homeward


def test_every_quarter_of_the_horizon_is_swept_from_every_watched_area(app):
    seed_default_groups(app.db)
    app.settings.update({"trip.min_lead_days": 10, "trip.horizon_days": 210})
    from_japan = [slot for slot in homeward.slots(app) if slot.origin == "Japan"]
    requests = [homeward.request_for(app, slot) for slot in from_japan]
    assert {(request.origin, request.area) for request in requests} == {("JP", "LAX,SAN")}
    assert [request.first_date for request in requests] == [
        days_from_today(day).isoformat() for day in (10, 60, 110, 160)
    ]
    assert requests[-1].last_date == days_from_today(210).isoformat()


def test_a_domestic_airport_is_swept_by_itself(app):
    seed_default_groups(app.db)
    assert "SEA" in {homeward.request_for(app, slot).origin for slot in homeward.slots(app)}
