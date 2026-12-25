from flighty.analysis.refusals import RefusalShare, refusal_shares
from flighty.analysis.report import refusal_lines, report_lines
from flighty.clock import SECONDS_PER_DAY, days_from_today, now
from stored import store_row

NO_PUBLISHED_DEALS = (
    "published deals to places of interest in the last 1 days: "
    "0 found first, 0 found after the post, 0 missed"
)
T_FIRST = now() - 3600
NEXT_MONTH = days_from_today(35).isoformat()
NEXT_SPRING = days_from_today(130).isoformat()


def log_explore(app, label: str, t_started: int, took_s: int, **logged) -> None:
    outcome = {"purpose": "scan"} | logged
    store_row(
        app,
        "probe_log",
        at=t_started + took_s,
        provider="google-explore",
        kind="explore",
        label=label,
        quotes=0,
        elapsed_ms=took_s * 1000,
        **outcome,
    )


def shares_of(app, split: str) -> dict[str, tuple[int, int]]:
    found = [share for share in refusal_shares(app.db, days=1) if share.split == split]
    return {share.value.strip(): (share.probes, share.refused) for share in found}


def log_a_morning(app) -> None:
    """Four sweeps: one answered, one refused right after it, two more after longer rests."""
    log_explore(app, f"LAX>AS {NEXT_MONTH} ow economy", T_FIRST, took_s=10, ok=1)
    log_explore(app, f"LAX>EU {NEXT_MONTH} ow business", T_FIRST + 12, took_s=20, ok=0)
    log_explore(app, f"SAN>AS {NEXT_SPRING} ow economy", T_FIRST + 40, took_s=20, ok=0)
    log_explore(
        app, f"SAN>AS {NEXT_SPRING} ow economy", T_FIRST + 400, 10, ok=1, purpose="sentinel"
    )


def test_refusals_are_counted_by_the_shape_of_the_request(app):
    log_a_morning(app)
    assert shares_of(app, "purpose") == {"scan": (3, 2), "sentinel": (1, 0)}
    assert shares_of(app, "origin") == {"LAX": (2, 1), "SAN": (2, 1)}
    assert shares_of(app, "region") == {"AS": (3, 1), "EU": (1, 1)}
    assert shares_of(app, "cabin") == {"economy": (3, 1), "business": (1, 1)}
    assert shares_of(app, "months ahead") == {"0 to 2": (2, 1), "4 to 6": (2, 1)}


def test_refusals_are_counted_by_the_rest_and_the_outcome_before_the_request(app):
    log_a_morning(app)
    assert shares_of(app, "previous probe") == {"answered": (1, 1), "refused": (2, 1)}
    assert shares_of(app, "rest before, s") == {
        "0 to 5": (1, 1),
        "5 to 15": (1, 1),
        "300 and more": (1, 0),
    }


def test_only_explore_probes_of_the_period_are_counted(app):
    log_explore(app, f"LAX>AS {NEXT_MONTH} ow economy", now() - 2 * SECONDS_PER_DAY, 10, ok=0)
    store_row(
        app,
        "probe_log",
        at=now(),
        provider="google",
        kind="search",
        purpose="scan",
        label=f"LAX>NRT {NEXT_MONTH}",
        ok=0,
        quotes=0,
        elapsed_ms=900,
    )
    assert refusal_shares(app.db, days=1) == []
    assert refusal_lines(app, days=1) == ["no Explore probes in the last 1 days"]


def test_the_whole_report_has_a_section_for_deals_recall_and_refusals(app):
    assert report_lines(app, days=1) == [
        "no deals opened in the last 1 days",
        "",
        NO_PUBLISHED_DEALS,
        "",
        "no Explore probes in the last 1 days",
    ]


def test_a_share_is_the_refused_part_of_its_probes():
    assert RefusalShare("region", "AS", probes=8, refused=2).share == 0.25


def test_the_report_prints_one_line_per_value_of_each_split(app):
    log_a_morning(app)
    heading, columns, *lines = refusal_lines(app, days=1)
    assert heading == "Explore refusals in the last 1 days"
    assert columns.split() == ["split", "value", "probes", "refused", "share"]
    assert lines[0].split() == ["purpose", "scan", "3", "2", "67%"]
    assert len(lines) == 15
