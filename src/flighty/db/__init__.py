"""SQLite access with one connection per thread, typed rows and migration from schema.sql."""

import sqlite3
import threading
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import fields
from importlib import resources
from pathlib import Path
from typing import Any

Params = Sequence[Any] | Mapping[str, Any]
ColumnValue = str | float | int | None
BUSY_TIMEOUT_S = 30
TABLE_NAMES_SQL = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"


class TableRow:
    """Base of the dataclasses that mirror a table. Their field names are its column names."""

    @classmethod
    def column_names(cls) -> tuple[str, ...]:
        return tuple(field.name for field in fields(cls))

    @classmethod
    def columns(cls, qualifier: str = "") -> str:
        """The fields as a select list, each prefixed with a table or alias when one is given."""
        prefix = f"{qualifier}." if qualifier else ""
        return ", ".join(prefix + name for name in cls.column_names())


class Database:
    def __init__(self, path: Path | str) -> None:
        self._path = str(path)
        self._local = threading.local()

    @property
    def path(self) -> Path:
        return Path(self._path)

    @property
    def conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn"):
            self._local.conn = self._connect()
        return self._local.conn

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, isolation_level=None, timeout=BUSY_TIMEOUT_S)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def migrate(self) -> None:
        """Applies schema.sql, after adding the columns it declares that an older file lacks."""
        schema = resources.files("flighty.db").joinpath("schema.sql").read_text()
        declared = _declared_columns(schema)
        for table, existing in _columns_by_table(self.conn).items():
            for column, definition in declared.get(table, {}).items():
                if column not in existing:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        self.conn.executescript(schema)

    def execute(self, sql: str, params: Params = ()) -> sqlite3.Cursor:
        return self.conn.execute(sql, params)

    def executemany(self, sql: str, rows: Iterable[Params]) -> None:
        with self.transaction():
            self.conn.executemany(sql, rows)

    def query(self, sql: str, params: Params = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: Params = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, params).fetchone()

    def scalar(self, sql: str, params: Params = ()) -> Any:
        row = self.one(sql, params)
        return None if row is None else row[0]

    def select[Row](self, row_type: type[Row], sql: str, params: Params = ()) -> list[Row]:
        """The result as dataclasses of the given type, each filled by column name."""
        return [row_type(**dict(row)) for row in self.query(sql, params)]

    def select_one[Row](self, row_type: type[Row], sql: str, params: Params = ()) -> Row | None:
        row = self.one(sql, params)
        return None if row is None else row_type(**dict(row))

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """One atomic batch of writes. Inside an open transaction it joins that one."""
        if self.conn.in_transaction:
            yield
            return
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")


def open_database(path: Path) -> Database:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = Database(path)
    db.migrate()
    return db


def placeholders(values: Sequence) -> str:
    """One question mark per value, for an IN list bound from those values."""
    return ",".join("?" * len(values))


def value_rows(rows: Collection[Sequence]) -> str:
    """One parenthesised row of question marks per given row, for a VALUES list. Needs a row."""
    return ", ".join(f"({placeholders(row)})" for row in rows)


def insert_into(table: str, columns: Sequence[str]) -> str:
    """An INSERT of the given columns whose values are bound by the column names."""
    names = ", ".join(columns)
    values = ", ".join(f":{column}" for column in columns)
    return f"INSERT INTO {table}({names}) VALUES ({values})"


def upsert_into(
    table: str, columns: Sequence[str], key: Sequence[str], kept: Sequence[str] = ()
) -> str:
    """An insert_into that, on a row with the same key, overwrites all but the kept columns."""
    overwritten = [column for column in columns if column not in (*key, *kept)]
    conflict = f"ON CONFLICT({', '.join(key)}) DO UPDATE SET {set_to_inserted(overwritten)}"
    return f"{insert_into(table, columns)} {conflict}"


def named(row: object) -> dict[str, Any]:
    """The fields of a flat dataclass as named parameters, without the deep copy of asdict."""
    return dict(vars(row))


def set_by_name(columns: Sequence[str]) -> str:
    """The SET list of an UPDATE whose values are bound by the column names."""
    return ", ".join(f"{column} = :{column}" for column in columns)


def set_to_inserted(columns: Sequence[str]) -> str:
    """The SET list of an upsert that overwrites the given columns with the inserted values."""
    return ", ".join(f"{column} = excluded.{column}" for column in columns)


def _declared_columns(schema: str) -> dict[str, dict[str, str]]:
    with closing(sqlite3.connect(":memory:")) as reference:
        reference.row_factory = sqlite3.Row
        reference.executescript(schema)
        return _columns_by_table(reference)


def _columns_by_table(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """Every table's columns, each with the definition that ALTER TABLE takes."""
    tables = [row["name"] for row in conn.execute(TABLE_NAMES_SQL)]
    return {table: _column_definitions(conn, table) for table in tables}


def _column_definitions(conn: sqlite3.Connection, table: str) -> dict[str, str]:
    columns = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {column["name"]: _definition(column) for column in columns}


def _definition(column: sqlite3.Row) -> str:
    parts = [column["type"]]
    if column["notnull"]:
        parts.append("NOT NULL")
    if column["dflt_value"] is not None:
        parts.append(f"DEFAULT {column['dflt_value']}")
    return " ".join(parts)
