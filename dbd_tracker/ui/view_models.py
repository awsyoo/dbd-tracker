"""Qt presentation models and cancellable-by-generation background requests."""
from PySide6.QtCore import (QAbstractTableModel, QModelIndex, QObject, QRunnable,
                            QThreadPool, Qt, Signal, Slot)
from PySide6.QtGui import QColor
from threading import Event
from contextlib import nullcontext
from .theme.tokens import KILLER, SURVIVOR

LABELS = {
    "ru": {"id":"Матч", "date":"Дата", "role":"Роль", "character":"Персонаж",
           "result":"Исход", "survivor":"Выживший", "killer":"Убийца",
           "escaped":"Побег", "dead":"Погиб", "three":"3 убийства"},
    "en": {"id":"Match", "date":"Date", "role":"Role", "character":"Character",
           "result":"Outcome", "survivor":"Survivor", "killer":"Killer",
           "escaped":"Escaped", "dead":"Died", "three":"3 kills"},
}

class MatchesModel(QAbstractTableModel):
    def __init__(self, language="ru", parent=None):
        super().__init__(parent)
        self.rows = ()
        self.language = language

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 5

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            if 0 <= section < 5:
                return LABELS[self.language][("id", "date", "role", "character", "result")[section]]
        return super().headerData(section, orientation, role)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows) or not 0 <= index.column() < 5:
            return None
        row = self.rows[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            labels = LABELS[self.language]
            return (str(row.id), row.played_at, labels.get(row.role, row.role),
                    row.character, labels.get(row.outcome, row.outcome))[index.column()]
        if role == Qt.ItemDataRole.ForegroundRole and index.column() == 2:
            return QColor(SURVIVOR if row.role == "survivor" else KILLER)
        if role == Qt.ItemDataRole.UserRole:
            return row.id
        return None

    def replace(self, rows):
        self.beginResetModel()
        self.rows = tuple(rows)
        self.endResetModel()

    def set_language(self, language):
        self.language = language
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, 4)
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows)-1, 4))

class _Signals(QObject):
    finished = Signal(int, object, object)

class _Work(QRunnable):
    def __init__(self, generation, function, cancel_reads=False):
        super().__init__()
        self.generation = generation
        self.function = function
        self.signals = _Signals()
        self.cancel = Event() if cancel_reads else None

    def run(self):
        try:
            from dbd_tracker.storage.database import cancellable_reads
            with cancellable_reads(self.cancel) if self.cancel is not None else nullcontext():
                result = self.function()
        except Exception as exc:
            self.signals.finished.emit(self.generation, None, str(exc))
        else:
            self.signals.finished.emit(self.generation, result, None)

class LatestRequest(QObject):
    """Only the current generation reaches the view. Bounded queue, one active worker."""
    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, parent=None, *, cancel_reads=False):
        super().__init__(parent)
        self._cancel_reads=cancel_reads
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._generation = 0
        self._running = None
        self._pending = None
        self._closed = False

    def submit(self, function):
        if self._closed:
            return
        self.invalidate()
        self._pending = (self._generation, function)
        self._start()

    def _start(self):
        if self._closed or self._running is not None or self._pending is None:
            return
        generation, function = self._pending
        self._pending = None
        self._running = _Work(generation, function,self._cancel_reads)
        self._running.signals.finished.connect(self._finished, Qt.ConnectionType.QueuedConnection)
        self._pool.start(self._running)

    @Slot(int, object, object)
    def _finished(self, generation, result, error):
        self._running = None
        if not self._closed and generation == self._generation:
            if error is None:
                self.ready.emit(result)
            else:
                self.failed.emit(error)
        self._start()

    def invalidate(self):
        self._generation += 1
        self._pending = None
        if self._running is not None and self._running.cancel is not None:
            self._running.cancel.set()

    def close(self):
        self._closed = True
        self.invalidate()
        self._pool.waitForDone()
