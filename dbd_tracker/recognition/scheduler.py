"""Bounded, priority-ordered admission for existing recognition workers.

It is not a thread pool: worker ownership and native-process timeouts remain
with the existing controllers. Queued live work can expire or be displaced;
active native calls are never killed from another thread.
"""
from dataclasses import dataclass
from enum import IntEnum
from itertools import count
import threading
import time

from dbd_tracker.capture_broker import CaptureCancelled


class Priority(IntEnum):
    CRITICAL = 0
    HIGH = 10
    MEDIUM = 20
    NORMAL = 30
    BACKGROUND = 40


@dataclass(eq=False, slots=True)
class _Ticket:
    number: int
    priority: Priority
    key: object
    retained: bool
    revision: tuple | None
    created: float
    cancelled: bool = False


class PriorityScheduler:
    def __init__(self, *, max_pending=6, parallelism=1, clock=time.monotonic):
        if max_pending < 1 or parallelism < 1:
            raise ValueError("Invalid recognition queue limits")
        self._cv = threading.Condition()
        self._pending = []
        self._counter = count()
        self._active = 0
        self._closed = False
        self._max_pending = max_pending
        self._parallelism = parallelism
        self._clock = clock
        self._stats = dict(admitted=0, completed=0, failed=0, cancelled=0,
                           evicted=0, rejected=0, queue_ms=0., run_ms=0., peak_pending=0)

    @staticmethod
    def _rank(ticket):
        return (ticket.priority,ticket.number)

    def _remove(self, ticket, *, evicted=False):
        # Caller holds _cv. Counting at removal avoids double counting by the
        # displaced waiter, which will subsequently see ticket.cancelled.
        if ticket in self._pending:
            self._pending.remove(ticket)
            ticket.cancelled = True
            self._stats["cancelled"] += 1
            if evicted:
                self._stats["evicted"] += 1
            self._cv.notify_all()

    def _enqueue(self, priority, key, retained, revision):
        with self._cv:
            if self._closed:
                self._stats["rejected"] += 1
                raise CaptureCancelled("Recognition scheduler closed")
            if key is not None and not retained:
                matching=[old for old in self._pending if old.key==key and not old.retained]
                if revision is not None and any(old.revision is not None and old.revision>=revision
                                                for old in matching):
                    self._stats["rejected"] += 1
                    raise CaptureCancelled("A newer recognition request is already queued")
                for old in matching:
                    self._remove(old,evicted=True)
            if len(self._pending) >= self._max_pending:
                victims = [t for t in self._pending if not t.retained and t.priority > priority]
                if not victims:
                    self._stats["rejected"] += 1
                    raise CaptureCancelled("Recognition queue full")
                self._remove(max(victims,key=self._rank),evicted=True)
            ticket = _Ticket(next(self._counter),priority,key,retained,revision,self._clock())
            self._pending.append(ticket)
            self._stats["peak_pending"] = max(self._stats["peak_pending"],len(self._pending))
            self._cv.notify_all()
            return ticket

    def run(self, operation, *, priority=Priority.NORMAL, key=None, valid=lambda: True,
            max_wait=3., retained=False, revision=None):
        priority = Priority(priority)
        if max_wait is not None and max_wait < 0:
            raise ValueError("Negative recognition queue timeout")
        if not valid():
            with self._cv:
                self._stats["cancelled"] += 1
            raise CaptureCancelled("Recognition cancelled before admission")
        ticket = self._enqueue(priority,key,retained,revision)
        deadline = None if max_wait is None else ticket.created+max_wait
        waited=False
        try:
            while True:
                # Never call a controller or application callback under the
                # scheduler lock; it may acquire a capture or session lock.
                if not valid():
                    raise CaptureCancelled("Queued recognition is no longer valid")
                with self._cv:
                    if ticket.cancelled or self._closed:
                        raise CaptureCancelled("Queued recognition cancelled")
                    eligible=self._active < self._parallelism and min(self._pending,key=self._rank) is ticket
                    remaining = None if deadline is None else deadline-self._clock()
                    # A released slot does not revive an expired ticket.
                    # Zero wait means an immediate, non-blocking attempt.
                    if remaining is not None and remaining <= 0 and not (
                        max_wait==0 and not waited and eligible
                    ):
                        raise CaptureCancelled("Recognition queue timed out")
                    if eligible:
                        self._pending.remove(ticket)
                        self._active += 1
                        self._stats["admitted"] += 1
                        self._stats["queue_ms"] += (self._clock()-ticket.created)*1000
                        self._cv.notify_all()
                        break
                    waited=True
                    self._cv.wait(.05 if remaining is None else min(.05,remaining))
        except BaseException:
            with self._cv:
                self._remove(ticket)
            raise

        started = self._clock()
        outcome = "failed"
        try:
            if not valid():
                raise CaptureCancelled("Recognition cancelled before inference")
            value = operation()
            if not valid():
                raise CaptureCancelled("Expired recognition result discarded")
            with self._cv:
                if self._closed and not retained:
                    raise CaptureCancelled("Recognition scheduler closed")
            outcome = "completed"
            return value
        except CaptureCancelled:
            outcome = "cancelled"
            raise
        finally:
            with self._cv:
                self._active -= 1
                self._stats[outcome] += 1
                self._stats["run_ms"] += (self._clock()-started)*1000
                self._cv.notify_all()

    def stats(self):
        with self._cv:
            return {**self._stats, "pending":len(self._pending), "active":self._active,
                    "max_pending":self._max_pending,"parallelism":self._parallelism}

    def close(self):
        with self._cv:
            self._closed = True
            for ticket in tuple(self._pending):
                self._remove(ticket)
            self._cv.notify_all()
