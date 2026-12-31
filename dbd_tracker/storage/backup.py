"""Consistent SQLite backups, including pending captures and user corrections."""
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import shutil
import tempfile
from .database import connect, integrity, lock_for

DEFAULT_KEEP = 7


def validate_backup(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError("Backup file does not exist")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        integrity(db)
        required = {"matches", "encounters"}
        if not required <= {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
            raise ValueError("Not a DBD Tracker database")
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='schema_migrations'").fetchone():
            from .migrations import VERSION
            if (db.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0] or 0) > VERSION:
                raise ValueError("Backup requires a newer tracker version")


def backup(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or not source.is_file():
        raise ValueError("Invalid backup destination")
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".backup-", suffix=".sqlite", dir=destination.parent)
    os.close(fd)
    try:
        # SQLite's backup API includes committed WAL data, unlike copying the file.
        with closing(connect(source)) as db, closing(sqlite3.connect(name)) as out:
            integrity(db)
            db.backup(out)
            out.execute("PRAGMA journal_mode=DELETE")
            integrity(out)
        with open(name, "rb+") as f:
            os.fsync(f.fileno())
        os.replace(name, destination)
        return destination
    finally:
        Path(name).unlink(missing_ok=True)


def daily(source, keep=DEFAULT_KEEP, now=None):
    if not isinstance(keep, int) or not 1 <= keep <= 365:
        raise ValueError("Backup retention must be 1–365")
    source = Path(source)
    folder = source.parent / "backups"
    date = (now or datetime.now().astimezone()).date().isoformat()
    dest = folder / ("daily-" + date + ".sqlite")
    if not dest.exists():
        backup(source, dest)
    else:
        validate_backup(dest)
    for old in sorted(folder.glob("daily-????-??-??.sqlite"), reverse=True)[keep:]:
        old.unlink()
    return dest


def stage_restore(source, target):
    """Prepare a validated snapshot; do not replace a live database."""
    target = Path(target)
    validate_backup(source)
    return backup(source, target.with_name(target.name + ".restore"))


def apply_staged_restore(target):
    """Run before migration or opening any application database consumers."""
    target = Path(target)
    staged = target.with_name(target.name + ".restore")
    if not staged.exists():
        return False
    validate_backup(staged)
    with lock_for(target):
        stamp=datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        if target.exists():
            try:
                # A damaged DB cannot be copied through the backup API.
                with closing(sqlite3.connect(target)) as db:
                    integrity(db)
            except sqlite3.DatabaseError as exc:
                if isinstance(exc,sqlite3.OperationalError):
                    raise  # A busy or inaccessible database is not corruption.
                quarantine=target.parent / "backups" / ("damaged-"+stamp)
                quarantine.mkdir(parents=True)
                files=[target]+[Path(str(target)+suffix) for suffix in ("-wal","-shm","-journal")]
                for original in files:
                    if original.exists():
                        preserved=quarantine / original.name
                        shutil.copy2(original,preserved)
                        with open(preserved,"rb+") as f:os.fsync(f.fileno())
                # Prepare a validated replacement before altering any live files.
                prepared=target.with_name(target.name+".replacement-"+stamp)
                try:
                    backup(staged,prepared)
                    validate_backup(prepared)
                    for sidecar in files[1:]:sidecar.unlink(missing_ok=True)
                    os.replace(prepared,target)
                    validate_backup(target)
                    staged.unlink()
                    return True
                finally:
                    prepared.unlink(missing_ok=True)
            backup(target, target.parent / "backups" / ("before-restore-" + stamp + ".sqlite"))
        # Backup API writes the restored snapshot as one transaction, including
        # active WAL state. Keep staged source until the destination validates.
        with closing(sqlite3.connect(staged)) as src, closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
            integrity(dst)
        staged.unlink()
    return True
