"""Watch groups, watch rules, their matches and the progress of their hunts."""

from dataclasses import dataclass

from flighty.api import schemas
from flighty.api.decoration import destination_place, place, shown, ticket
from flighty.app import App
from flighty.clock import today
from flighty.db.rows import HuntCell, RuleMatch, StoredRule
from flighty.geo.groups import WatchGroup, load_groups
from flighty.scan import split

HUNT_CELLS_SHOWN = 4
SPLITS_SHOWN = 3
RULES_WITH_MATCHES = (
    f"SELECT {StoredRule.columns('watch_rule')}, COUNT(rule_match.id) AS matches, "
    "MIN(rule_match.price) AS best "
    "FROM watch_rule LEFT JOIN rule_match ON rule_match.rule_id = watch_rule.id "
    "GROUP BY watch_rule.id ORDER BY watch_rule.id"
)
MATCHES_WITH_RULE = (
    f"SELECT {RuleMatch.columns('rule_match')}, watch_rule.name AS rule, watch_rule.max_price "
    "FROM rule_match JOIN watch_rule ON watch_rule.id = rule_match.rule_id "
    "WHERE rule_match.depart_date >= ? ORDER BY rule_match.price LIMIT ?"
)
CHEAPEST_CELLS_PER_RULE = (
    f"SELECT {HuntCell.columns()} FROM (SELECT {HuntCell.columns()}, ROW_NUMBER() OVER "
    "(PARTITION BY rule_id ORDER BY price) AS price_rank FROM hunt_cell "
    "WHERE price IS NOT NULL) WHERE price_rank <= ? ORDER BY rule_id, price"
)
CELLS_SEARCHED_PER_RULE = "SELECT rule_id, COUNT(*) AS searched FROM hunt_cell GROUP BY rule_id"


@dataclass(frozen=True)
class MatchWithRule(RuleMatch):
    rule: str
    max_price: float


def group_list(app: App) -> list[schemas.Group]:
    return [_group(app, group) for group in load_groups(app.db, app.index)]


def watch_rules(app: App) -> list[schemas.WatchRule]:
    return app.db.select(schemas.WatchRule, RULES_WITH_MATCHES)


def rule_matches(app: App, limit: int) -> list[schemas.WatchedTrip]:
    matches = app.db.select(MatchWithRule, MATCHES_WITH_RULE, (today().isoformat(), limit))
    return [
        shown(
            schemas.WatchedTrip,
            match,
            ticket(app, match.trip, match.carrier, match.link),
            destination_place(app, match.destination),
        )
        for match in matches
    ]


def hunt_progress(app: App) -> list[schemas.Hunt]:
    """How far each watch rule's hunt has got, with its cheapest date pairs so far."""
    rules = app.db.query("SELECT id, name, max_price FROM watch_rule WHERE enabled = 1")
    cheapest = _cheapest_cells_by_rule(app)
    searched = {row["rule_id"]: row["searched"] for row in app.db.query(CELLS_SEARCHED_PER_RULE)}
    splits = split.savings_by_rule(app.db)
    return [
        schemas.Hunt(
            id=rule["id"],
            name=rule["name"],
            max_price=rule["max_price"],
            searched=searched.get(rule["id"], 0),
            cheapest=cheapest.get(rule["id"], []),
            splits=splits.get(rule["id"], [])[:SPLITS_SHOWN],
        )
        for rule in rules
    ]


def _group(app: App, group: WatchGroup) -> schemas.Group:
    return schemas.Group(
        id=group.id,
        name=group.name,
        role=group.role,
        spec=group.spec,
        weight=group.weight,
        enabled=group.enabled,
        airports=list(group.airports),
        places=[place(app, code) for code in group.airports],
        unresolved=list(group.unresolved),
    )


def _cheapest_cells_by_rule(app: App) -> dict[int, list[schemas.HuntCell]]:
    """The cheapest priced date pairs of every rule, read in one query."""
    by_rule: dict[int, list[schemas.HuntCell]] = {}
    for cell in app.db.select(HuntCell, CHEAPEST_CELLS_PER_RULE, (HUNT_CELLS_SHOWN,)):
        shown_cell = shown(
            schemas.HuntCell,
            cell,
            ticket(app, cell.trip),
            destination_place(app, cell.destination),
        )
        by_rule.setdefault(cell.rule_id, []).append(shown_cell)
    return by_rule
