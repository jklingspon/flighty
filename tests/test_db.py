import sqlite3
import threading
from dataclasses import dataclass

import pytest

from flighty.db import (
    insert_into,
    named,
    open_database,
    placeholders,
    set_by_name,
    upsert_into,
    value_rows,
)
from flighty.db.rows import Fare, StoredGroup

FARE_BEFORE_CABINS_AND_FLIGHTS = """
CREATE TABLE fare (
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    depart_date TEXT NOT NULL,
    return_date TEXT NOT NULL DEFAULT '',
    price REAL NOT NULL,
    source TEXT NOT NULL,
    first_seen INTEGER NOT NULL,
    last_seen INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT 'live',
    PRIMARY KEY (origin, destination, depart_date, return_date)
) WITHOUT ROWID;
INSERT INTO fare VALUES ('SAN', 'NRT', '2099-03-01', '', 400.0, 'google', 1, 1, 'live');
"""


def test_an_older_file_gains_the_columns_the_schema_declares(tmp_path):
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as old:
        old.executescript(FARE_BEFORE_CABINS_AND_FLIGHTS)
    db = open_database(path)
    fare = db.select_one(Fare, f"SELECT {Fare.columns()} FROM fare")
    assert fare.price == 400.0
    assert (fare.cabin, fare.t_depart, fare.link) == ("economy", "", "")
    assert fare.z is None


def test_an_older_file_gains_the_indexes_the_schema_declares(tmp_path):
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as old:
        old.executescript(FARE_BEFORE_CABINS_AND_FLIGHTS)
    db = open_database(path)
    indexes = {index["name"] for index in db.query("PRAGMA index_list(fare)")}
    assert {"fare_state_z", "fare_destination", "fare_live_price"} <= indexes
    assert db.scalar("SELECT COUNT(*) FROM fare INDEXED BY fare_live_price") == 1


def test_opening_a_current_file_again_changes_nothing(tmp_path):
    path = tmp_path / "current.sqlite"
    first = open_database(path).query("SELECT sql FROM sqlite_master ORDER BY name")
    second = open_database(path).query("SELECT sql FROM sqlite_master ORDER BY name")
    assert [row["sql"] for row in first] == [row["sql"] for row in second]


def insert_the_same_key_twice(db) -> None:
    with db.transaction():
        db.execute("INSERT INTO setting VALUES ('kept', '1')")
        db.execute("INSERT INTO setting VALUES ('kept', '2')")


def fail_after_an_inner_transaction(db) -> None:
    with db.transaction():
        with db.transaction():
            db.execute("INSERT INTO setting VALUES ('inner', '1')")
        raise RuntimeError


def test_a_failed_transaction_leaves_nothing_behind(app):
    with pytest.raises(sqlite3.IntegrityError):
        insert_the_same_key_twice(app.db)
    assert app.db.scalar("SELECT COUNT(*) FROM setting") == 0


def test_a_nested_transaction_commits_with_the_outer_one(app):
    with pytest.raises(RuntimeError):
        fail_after_an_inner_transaction(app.db)
    assert app.db.scalar("SELECT COUNT(*) FROM setting") == 0


@dataclass(frozen=True)
class NewGroup:
    name: str
    role: str
    spec: str


GROUP_COLUMNS = ("name", "role", "spec")
JAPAN = NewGroup("Japan", "destination", "JP")


def stored_groups(app) -> list[StoredGroup]:
    return app.db.select(StoredGroup, f"SELECT {StoredGroup.columns()} FROM watch_group")


def test_an_insert_binds_a_row_by_the_names_of_its_fields(app):
    app.db.execute(insert_into("watch_group", GROUP_COLUMNS), named(JAPAN))
    (group,) = stored_groups(app)
    assert (group.name, group.role, group.spec, group.weight) == ("Japan", "destination", "JP", 1.0)


def test_an_upsert_overwrites_all_but_the_key_and_the_kept_columns(app):
    store = upsert_into("watch_group", ("id", *GROUP_COLUMNS), key=("id",), kept=("role",))
    app.db.execute(store, named(JAPAN) | {"id": 7})
    app.db.execute(store, {"id": 7, "name": "Nippon", "role": "origin", "spec": "NRT"})
    (group,) = stored_groups(app)
    assert (group.id, group.name, group.role, group.spec) == (7, "Nippon", "destination", "NRT")


def test_an_update_sets_columns_by_name(app):
    app.db.execute(insert_into("watch_group", GROUP_COLUMNS), named(JAPAN))
    changed = {"name": "Kansai", "role": "destination", "spec": "KIX"}
    app.db.execute(f"UPDATE watch_group SET {set_by_name(GROUP_COLUMNS)}", changed)
    assert [group.spec for group in stored_groups(app)] == ["KIX"]


def test_named_parameters_are_a_copy_of_the_row(app):
    parameters = named(JAPAN)
    parameters["name"] = "changed"
    assert JAPAN.name == "Japan"


def test_one_row_is_selected_as_its_type_or_as_nothing(app):
    by_name = f"SELECT {StoredGroup.columns()} FROM watch_group WHERE name = ?"
    assert app.db.select_one(StoredGroup, by_name, ("Japan",)) is None
    app.db.execute(insert_into("watch_group", GROUP_COLUMNS), named(JAPAN))
    assert app.db.select_one(StoredGroup, by_name, ("Japan",)).spec == "JP"


def test_a_select_that_misses_a_field_of_its_row_type_fails(app):
    app.db.execute(insert_into("watch_group", GROUP_COLUMNS), named(JAPAN))
    with pytest.raises(TypeError):
        app.db.select(StoredGroup, "SELECT id, name FROM watch_group")


def test_lists_are_bound_with_one_mark_per_value(app):
    assert placeholders(["SAN", "LAX", "SNA"]) == "?,?,?"
    assert value_rows([("SAN", "NRT"), ("LAX", "CDG")]) == "(?,?), (?,?)"
    wanted = [("NRT", "JP"), ("CDG", "JP")]
    found = app.db.query(
        "SELECT iata FROM airport "
        f"WHERE (iata, country_code) IN (VALUES {value_rows(wanted)}) ORDER BY iata",
        ("NRT", "JP", "CDG", "JP"),
    )
    assert [airport["iata"] for airport in found] == ["NRT"]


def test_each_thread_has_a_connection_of_its_own(app):
    connections = [app.db.conn]

    def remember_connection() -> None:
        connections.append(app.db.conn)

    other = threading.Thread(target=remember_connection)
    other.start()
    other.join()
    assert connections[0] is app.db.conn
    assert connections[1] is not connections[0]
