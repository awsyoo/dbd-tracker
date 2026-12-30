"""One automatic attempt per visible scoreboard visit, independent of focus gaps."""
from dataclasses import dataclass


@dataclass
class AutoRecordGate:
    handled: bool = False
    attempts: int = 0
    retry_at: float = 0.

    def observe(self, phase):
        # Unknown (including Alt+Tab, other results tabs, busy OCR) is not
        # evidence that a new match started. Gameplay after results may be
        # spectating the same trial, so require a genuine new lobby/loading.
        if phase in ("menu", "lobby", "loading"):
            self.handled=False;self.attempts=0;self.retry_at=0.

    def claim(self, now, *, enabled, scoreboard, busy):
        if not enabled or not scoreboard or busy or self.handled or now<self.retry_at:
            return False
        self.attempts+=1
        self.retry_at=now+(3. if self.attempts<2 else 12.)
        return True

    def recognized(self):
        # Includes a manual F9 capture and a review that the user cancels.
        self.handled=True
