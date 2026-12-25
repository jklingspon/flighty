import pytest

from flighty.clock import start_of_local_day
from flighty.db.rows import LoggedProbe
from flighty.providers import (
    ExploreRequest,
    Findings,
    HiddenCityQuote,
    ProviderBlockedError,
    ProviderError,
    Quote,
    SearchRequest,
)
from flighty.providers.throttle import Throttle
from flighty.scan.probe import (
    MAX_ERROR_CHARS,
    VERIFY,
    Probe,
    Prober,
    explore_probe,
    search_probe,
    skiplagged_anywhere_probe,
    skiplagged_search_probe,
)

DEPART = "2099-03-10"
TOKYO = SearchRequest(("SAN",), ("NRT",), DEPART)
FARE = Quote("SAN", "NRT", DEPART, "", 420.0, 1, "NH", 700, "", "google")
DEARER_FARE = Quote("SAN", "NRT", DEPART, "", 480.0, 0, "JL", 660, "", "google")
HIDDEN_FARE = HiddenCityQuote("SAN", "SEA", "PDX", DEPART, 60.0, 100.0, "AS", "")
TWO_FARES = Findings([FARE, DEARER_FARE], [])
NOTHING = Findings([], [])
TIMED_OUT = ProviderError("google timed out")
REFUSED = ProviderBlockedError("HTTP 429")


class ScriptedProvider:
    def __init__(self, *outcomes):
        self._outcomes = list(outcomes)
        self.calls = []

    def cheapest(self, request):
        return self._next(request)

    def explore(self, request):
        return self._next(request)

    def anywhere(self, origin, depart_date):
        return self._next(origin, depart_date)

    def search(self, origin, destination, depart_date):
        return self._next(origin, destination, depart_date)

    def _next(self, *call):
        self.calls.append(call)
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def search(app, purpose: str = "scan") -> Probe:
    return search_probe(app, TOKYO, purpose)


def logged(app) -> list[LoggedProbe]:
    newest_last = f"SELECT {LoggedProbe.columns()} FROM probe_log ORDER BY id"
    return app.db.select(LoggedProbe, newest_last)


def run_searches(app, count: int, purpose: str = "scan") -> None:
    app.google = ScriptedProvider(*[NOTHING] * count)
    for _ in range(count):
        Prober(app).run(search(app, purpose))


def test_a_search_that_answers_returns_its_findings_and_is_logged_with_their_count(app):
    app.google = ScriptedProvider(TWO_FARES)
    assert Prober(app).run(search(app)) == TWO_FARES
    (entry,) = logged(app)
    assert app.google.calls == [(TOKYO,)]
    assert (entry.provider, entry.kind, entry.purpose) == ("google", "search", "scan")
    assert entry.label == f"SAN>NRT {DEPART}"
    assert (entry.ok, entry.quotes, entry.error) == (1, 2, "")


def test_every_probe_is_published_to_the_live_view(app):
    inbox = app.events.subscribe()
    app.google = ScriptedProvider(TWO_FARES, TIMED_OUT)
    Prober(app).run(search(app))
    Prober(app).run(search(app))
    answered, failed = inbox.get_nowait(), inbox.get_nowait()
    assert answered["topic"] == failed["topic"] == "probe"
    assert answered["data"] == {"provider": "google", "label": f"SAN>NRT {DEPART}", "error": ""}
    assert failed["data"]["error"] == "google timed out"


def test_a_failed_search_returns_nothing_and_is_logged_with_its_error(app):
    app.google = ScriptedProvider(TIMED_OUT)
    assert Prober(app).run(search(app)) is None
    (entry,) = logged(app)
    assert (entry.ok, entry.quotes, entry.error) == (0, 0, "google timed out")


def test_an_empty_answer_still_counts_as_a_success(app):
    app.google = ScriptedProvider(NOTHING)
    assert Prober(app).run(search(app)) == NOTHING
    assert logged(app)[0].ok == 1


def test_a_long_error_is_cut_before_it_is_stored(app):
    app.google = ScriptedProvider(ProviderError("x" * (MAX_ERROR_CHARS + 50)))
    Prober(app).run(search(app))
    assert logged(app)[0].error == "x" * MAX_ERROR_CHARS


def test_failures_slow_the_provider_down_without_blocking_it(app):
    app.throttles["google"] = Throttle(10.0)
    app.google = ScriptedProvider(TIMED_OUT, TIMED_OUT, TIMED_OUT, TIMED_OUT)
    prober = Prober(app)
    for _ in range(4):
        prober.run(search(app))
    assert app.throttles["google"].interval_s == 30.0
    assert app.throttles["google"].blocked_until == 0


def test_a_success_after_failures_speeds_the_provider_up_again(app):
    app.throttles["google"] = Throttle(10.0)
    app.google = ScriptedProvider(TIMED_OUT, TIMED_OUT, TIMED_OUT, NOTHING)
    prober = Prober(app)
    for _ in range(4):
        prober.run(search(app))
    assert app.throttles["google"].interval_s == 11.25


def test_a_refusal_backs_off_at_once_and_is_logged_as_a_block(app):
    app.google = ScriptedProvider(REFUSED)
    assert Prober(app).run(search(app)) is None
    assert app.throttles["google"].seconds_until_ready() > 0
    assert logged(app)[0].error == "blocked: HTTP 429"


def test_a_block_on_search_leaves_the_other_lanes_open(app):
    app.google = ScriptedProvider(REFUSED)
    Prober(app).run(search(app))
    assert app.throttles["google-explore"].seconds_until_ready() == 0
    assert app.throttles["skiplagged"].seconds_until_ready() == 0


def test_each_probe_reserves_the_pause_before_the_next_one(app):
    app.throttles["google"] = Throttle(30.0)
    app.google = ScriptedProvider(NOTHING)
    Prober(app).run(search(app))
    assert app.throttles["google"].seconds_until_ready() > 0


def test_an_explore_sweep_is_paced_and_logged_on_its_own_lane(app):
    request = ExploreRequest("SAN", "AS", DEPART, 1, "business")
    app.google = ScriptedProvider([FARE])
    findings = Prober(app).run(explore_probe(app, request, "sentinel"))
    (entry,) = logged(app)
    assert findings == Findings([FARE], [])
    assert app.google.calls == [(request,)]
    assert (entry.provider, entry.kind) == ("google-explore", "explore")
    assert (entry.purpose, entry.label) == ("sentinel", f"SAN>AS {DEPART} ow business")


def test_skiplagged_is_asked_for_everywhere_from_an_origin(app):
    app.skiplagged = ScriptedProvider(Findings([FARE], [HIDDEN_FARE]))
    findings = Prober(app).run(skiplagged_anywhere_probe(app, "SAN", DEPART))
    (entry,) = logged(app)
    assert findings.hidden == [HIDDEN_FARE]
    assert app.skiplagged.calls == [("SAN", DEPART)]
    assert (entry.provider, entry.kind) == ("skiplagged", "anywhere")
    assert (entry.purpose, entry.label) == ("scan", f"SAN>anywhere {DEPART}")


def test_skiplagged_is_asked_for_one_route_under_the_purpose_given(app):
    app.skiplagged = ScriptedProvider(TIMED_OUT)
    probe = skiplagged_search_probe(app, ("SAN", "SEA"), DEPART, "detail")
    assert Prober(app).run(probe) is None
    (entry,) = logged(app)
    assert app.skiplagged.calls == [("SAN", "SEA", DEPART)]
    assert (entry.kind, entry.purpose) == ("search", "detail")
    assert entry.label == f"SAN>SEA {DEPART}"


def test_the_daily_budget_is_spent_by_google_requests_of_both_lanes(app):
    app.settings.update({"scan.daily_budget": 2})
    prober = Prober(app)
    app.google = ScriptedProvider(TIMED_OUT, [FARE])
    prober.run(search(app))
    assert not prober.budget_spent()
    prober.run(explore_probe(app, ExploreRequest("SAN", "AS", DEPART), "scan"))
    assert prober.budget_spent()


def test_skiplagged_requests_cost_nothing_of_the_google_budget(app):
    app.settings.update({"scan.daily_budget": 1})
    app.skiplagged = ScriptedProvider(NOTHING)
    prober = Prober(app)
    prober.run(skiplagged_anywhere_probe(app, "SAN", DEPART))
    assert not prober.budget_spent()


def test_the_budget_starts_again_at_local_midnight(app):
    app.settings.update({"scan.daily_budget": 2})
    run_searches(app, 2)
    app.db.execute("UPDATE probe_log SET at = ?", (start_of_local_day() - 1,))
    assert not Prober(app).budget_spent()


@pytest.mark.parametrize(("verifications", "spent"), [(2, False), (3, True)])
def test_verifications_may_use_their_share_of_the_daily_budget(app, verifications, spent):
    app.settings.update({"scan.daily_budget": 10, "scan.verify_budget_share": 0.3})
    run_searches(app, 5, purpose="scan")
    run_searches(app, verifications, purpose=VERIFY)
    assert Prober(app).verify_budget_spent() == spent
