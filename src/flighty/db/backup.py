"""Dated copies of the database beside it, made with sqlite's online backup."""

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from flighty.db import Database

BACKUPS_KEPT = 3
BACKUP_PREFIX = "backup-"
UNFINISHED_SUFFIX = ".part"


def back_up(db: Database, day: date) -> Path:
    """Writes the day's copy, replacing an earlier one of the same day, and drops the oldest."""
    backup = db.path.with_name(f"{BACKUP_PREFIX}{day.isoformat()}-{db.path.name}")
    unfinished = backup.with_name(backup.name + UNFINISHED_SUFFIX)
    with closing(sqlite3.connect(unfinished)) as copy:
        db.conn.backup(copy)
    unfinished.replace(backup)
    for outdated in backups(db)[:-BACKUPS_KEPT]:
        outdated.unlink()
    return backup


def backups(db: Database) -> list[Path]:
    """The finished copies, oldest first."""
    return sorted(db.path.parent.glob(f"{BACKUP_PREFIX}*-{db.path.name}"))
