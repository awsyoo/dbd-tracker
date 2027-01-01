"""Connection policy and serialized transactions for every local writer."""
from contextlib import contextmanager, closing
from pathlib import Path
import sqlite3
import threading
from .write_queue import WriteQueue

_locks = {}
_guard = threading.Lock()
_read_context = threading.local()


@contextmanager
def cancellable_reads(event):
    """Only read transactions use this thread-local UI cancellation token."""
    previous=getattr(_read_context,"event",None)
    _read_context.event=event
    try:
        yield
    finally:
        _read_context.event=previous


def check_read_cancelled():
    event=getattr(_read_context,"event",None)
    if event is not None and event.is_set():
        raise InterruptedError("Read cancelled")


def lock_for(path):
    key = str(Path(path).resolve())
    with _guard:
        return _locks.setdefault(key, WriteQueue())


def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.execute("PRAGMA busy_timeout=15000")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA synchronous=FULL")
    db.execute("PRAGMA secure_delete=ON")
    return db


@contextmanager
def read(path):
    check_read_cancelled()
    with closing(connect(path)) as db:
        event=getattr(_read_context,"event",None)
        if event is not None:
            db.set_progress_handler(lambda:int(event.is_set()),1000)
        db.execute("BEGIN")
        yield db


@contextmanager
def write(path):
    with lock_for(path), closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        yield db


def integrity(db):
    result = db.execute("PRAGMA quick_check").fetchall()
    if result != [("ok",)]:
        raise sqlite3.DatabaseError("Database integrity check failed")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise sqlite3.DatabaseError("Database contains invalid references")
