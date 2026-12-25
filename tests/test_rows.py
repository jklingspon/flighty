from dataclasses import fields
from types import NoneType
from typing import get_args

import pytest

from factories import stored_fare
from flighty import geo
from flighty.db import TableRow, rows
from flighty.db.rows import Fare, StoredGroup
from flighty.trip import Trip

PYTHON_TYPE = {"INTEGER": int, "REAL": float, "TEXT": str}
MODULES_WITH_TABLE_ROWS = (rows, geo)


def mirrors_a_table(row_type: type) -> bool:
    return "TABLE" in vars(row_type)


def table_rows() -> list[type[TableRow]]:
    declared = [vars(module).values() for module in MODULES_WITH_TABLE_ROWS]
    candidates = [value for values in declared for value in values if isinstance(value, type)]
    mirrors = [value for value in candidates if issubclass(value, TableRow) and value != TableRow]
    return [row_type for row_type in mirrors if mirrors_a_table(row_type)]


def declared_columns(app, table: str) -> list[tuple[str, type, bool]]:
    """Each column's name, Python type and whether it may hold NULL."""
    columns = app.db.query(f"PRAGMA table_info({table})")
    return [
        (column["name"], PYTHON_TYPE[column["type"]], not column["notnull"] and not column["pk"])
        for column in columns
    ]


def row_fields(row_type: type[TableRow]) -> list[tuple[str, type, bool]]:
    described = []
    for field in fields(row_type):
        options = get_args(field.type) or (field.type,)
        (value_type,) = [option for option in options if option is not NoneType]
        described.append((field.name, value_type, NoneType in options))
    return described


def row_name(row_type: type[TableRow]) -> str:
    return row_type.__name__


def test_the_main_tables_have_a_row_type():
    tables = {row_type.TABLE for row_type in table_rows()}
    assert {"fare", "deal", "skiplag", "flight", "watch_rule", "rule_match", "airport"} <= tables


@pytest.mark.parametrize("row_type", table_rows(), ids=row_name)
def test_a_row_type_has_the_columns_of_its_table_in_order(app, row_type):
    assert row_fields(row_type) == declared_columns(app, row_type.TABLE)


def test_a_select_list_can_be_qualified_for_a_join():
    assert StoredGroup.columns() == "id, name, role, spec, weight, enabled"
    assert StoredGroup.columns("g").startswith("g.id, g.name, ")


def test_a_stored_fare_names_its_trip():
    fare = stored_fare(depart_date="2099-03-01", return_date="2099-03-08", cabin="business")
    assert fare.trip == Trip("SAN", "NRT", "2099-03-01", "2099-03-08", "business")
    assert fare.trip.nights == 7
    assert Fare.column_names()[:4] == ("origin", "destination", "depart_date", "return_date")
