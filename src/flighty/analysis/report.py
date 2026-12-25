"""The measurements of how well flighty does its job, as lines of text."""

from flighty.analysis import recall
from flighty.analysis.deal_outcomes import DealOutcomes, deal_outcomes
from flighty.analysis.refusals import RefusalShare, refusal_shares
from flighty.app import App
from flighty.clock import SECONDS_PER_MINUTE

DEAL_COLUMNS = (
    f"{'tier':<8} {'source':<15} {'opened':>6} {'confirmed':>9} {'expired unconfirmed':>19} "
    f"{'unchecked':>9} {'false alarms':>12} {'median life':>11}"
)
REFUSAL_COLUMNS = f"{'split':<16} {'value':<14} {'probes':>6} {'refused':>7} {'share':>6}"
NOT_MEASURED = "-"


def report_lines(app: App, days: int) -> list[str]:
    return [*deal_lines(app, days), "", *recall_lines(app, days), "", *refusal_lines(app, days)]


def deal_lines(app: App, days: int) -> list[str]:
    outcomes = deal_outcomes(app.db, days)
    if not outcomes:
        return [f"no deals opened in the last {days} days"]
    heading = f"deals opened in the last {days} days"
    return [heading, DEAL_COLUMNS, *(_deal_line(row) for row in outcomes)]


def recall_lines(app: App, days: int) -> list[str]:
    """The outcomes of the published deals to places of interest and the causes of the misses."""
    rows = recall.recall_rows(app.db, days)
    outcomes = [f"{count} {outcome}" for outcome, count in recall.summary(rows).items()]
    heading = f"published deals to places of interest in the last {days} days: "
    causes = [f"{count:>6} {cause}" for cause, count in recall.cause_counts(rows).items()]
    return [heading + ", ".join(outcomes), *causes]


def refusal_lines(app: App, days: int) -> list[str]:
    shares = refusal_shares(app.db, days)
    if not shares:
        return [f"no Explore probes in the last {days} days"]
    heading = f"Explore refusals in the last {days} days"
    return [heading, REFUSAL_COLUMNS, *(_refusal_line(share) for share in shares)]


def _refusal_line(share: RefusalShare) -> str:
    return (
        f"{share.split:<16} {share.value:<14} {share.probes:>6} {share.refused:>7} "
        f"{share.share:>6.0%}"
    )


def _deal_line(row: DealOutcomes) -> str:
    return (
        f"{row.tier:<8} {row.source:<15} {row.opened:>6} {row.confirmed:>9} "
        f"{row.expired_unconfirmed:>19} {row.unchecked:>9} "
        f"{_share(row.false_alarm_share):>12} {_minutes(row.median_life_s):>11}"
    )


def _share(share: float | None) -> str:
    return NOT_MEASURED if share is None else f"{share:.0%}"


def _minutes(seconds: int | None) -> str:
    return NOT_MEASURED if seconds is None else f"{seconds // SECONDS_PER_MINUTE} min"
