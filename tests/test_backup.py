import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from flighty.clock import today
from flighty.db.backup import BACKUPS_KEPT, back_up, backups
from flighty.scan.maintenance import Maintenance
from stored import store_fare

CHRISTMAS = date(2098, 12, 25)


def fares_in(copy_path: Path) -> int:
    with closing(sqlite3.connect(copy_path)) as copy:
        return copy.execute("SELECT COUNT(*) FROM fare").fetchone()[0]


def test_a_backup_is_a_dated_copy_beside_the_database(app):
    store_fare(app)
    backup = back_up(app.db, CHRISTMAS)
    assert backup == app.db.path.with_name("backup-2098-12-25-test.sqlite")
    assert fares_in(backup) == 1
    assert backups(app.db) == [backup]


def test_a_second_backup_on_the_same_day_replaces_the_first(app):
    back_up(app.db, CHRISTMAS)
    store_fare(app)
    backup = back_up(app.db, CHRISTMAS)
    assert fares_in(backup) == 1
    assert backups(app.db) == [backup]


def test_only_the_newest_backups_are_kept(app):
    days = [CHRISTMAS + timedelta(days=offset) for offset in range(BACKUPS_KEPT + 2)]
    made = [back_up(app.db, day) for day in days]
    assert backups(app.db) == made[-BACKUPS_KEPT:]
    assert list(app.db.path.parent.glob("*.part")) == []


def test_the_maintenance_lane_backs_the_database_up_under_today(app):
    Maintenance(app).back_up_database()
    (backup,) = backups(app.db)
    assert today().isoformat() in backup.name
