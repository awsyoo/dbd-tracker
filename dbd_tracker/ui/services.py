"""Application-services contract and isolated data for the technology gate.

No Qt, capture, OCR, network, SQL or profile access. A production adapter
must be introduced only after the prototype passes its Windows checks.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

PAGE_SIZE = 100

@dataclass(frozen=True)
class MatchSummary:
    id: int
    played_at: str
    role: str
    character: str
    outcome: str

@dataclass(frozen=True)
class MatchPage:
    rows: tuple[MatchSummary, ...]
    total: int
    page: int
    page_size: int

@dataclass(frozen=True)
class Overview:
    matches: int
    survivor: int
    escaped: int
    review: int
    recent: tuple[MatchSummary, ...]

class ApplicationServices(Protocol):
    def matches(self, role: str, query: str, page: int, page_size: int = PAGE_SIZE) -> MatchPage: ...
    def overview(self) -> Overview: ...

class DemoServices:
    """Synthetic, immutable data. Never writes to the user profile."""
    def __init__(self, total=50000):
        if total < 0:
            raise ValueError("Invalid demo history size")
        self.total = total

    def _row(self, index):
        role = "killer" if index % 3 == 0 else "survivor"
        character = ("The Spirit" if role == "killer" else
                     ("Steve Harrington", "Nea Karlsson", "Jill Valentine")[index % 3])
        outcome = ("three" if role == "killer" else
                   ("escaped" if index % 2 == 0 else "dead"))
        played = datetime(2026, 12, 31, 23, 45) - timedelta(minutes=index * 25)
        return MatchSummary(self.total-index, played.strftime("%Y-%m-%d %H:%M"),
                            role, character, outcome)

    def matches(self, role="", query="", page=0, page_size=PAGE_SIZE):
        if role not in ("", "killer", "survivor"):
            raise ValueError("Invalid role")
        if page < 0 or not 1 <= page_size <= 500:
            raise ValueError("Invalid pagination")
        first = page * page_size
        query = query.strip().casefold()
        if not role and not query:
            return MatchPage(tuple(self._row(i) for i in
                range(first, min(first+page_size, self.total))), self.total, page, page_size)
        rows = []
        total = 0
        for index in range(self.total):
            if role and (index % 3 == 0) != (role == "killer"):
                continue
            row = self._row(index)
            if query and query not in f"{row.id} {row.played_at} {row.character} {row.role} {row.outcome}".casefold():
                continue
            if first <= total < first+page_size:
                rows.append(row)
            total += 1
        return MatchPage(tuple(rows), total, page, page_size)

    def overview(self):
        survivor = sum(i % 3 != 0 for i in range(self.total))
        escaped = sum(i % 3 != 0 and i % 2 == 0 for i in range(self.total))
        return Overview(self.total, survivor, escaped, 0,
                        self.matches(page_size=7).rows)
