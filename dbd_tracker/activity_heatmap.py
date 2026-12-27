"""Local weekday/hour statistics with explicit coverage and no inferred outcomes."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from dbd_tracker.personal_stats import summarize

MIN_SAMPLE = 5
# Stable metric IDs; percentages use [0, 1].
METRICS = ("matches", "win_rate", "score", "escape_rate",
           "kills_per_match", "kill_rate", "four_k_rate")
PERCENT_METRICS = frozenset(("win_rate", "escape_rate", "kill_rate", "four_k_rate"))
KILLER_METRICS = frozenset(("kills_per_match", "kill_rate", "four_k_rate"))


def local_timestamp(value, tz=None):
    """Convert at the timestamp's date, not at today's fixed UTC offset.

    Naive legacy values are interpreted as local wall time. If tz is None,
    Windows/Python's local time rules apply, including historical DST.
    """
    try:
        dt = datetime.fromisoformat(value)
        if tz is None:
            return dt.astimezone()
        return dt.replace(tzinfo=tz) if dt.tzinfo is None else dt.astimezone(tz)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


@dataclass(frozen=True)
class TimedMatch:
    match: object
    timestamp: datetime | None
    character: str


def prepare_matches(matches, canonical=lambda s:s, tz=None):
    """Use only the timestamp of the saved scoreboard, never the timeline."""
    return tuple(TimedMatch(m, local_timestamp(m.date, tz), canonical(m.character or "")) for m in matches)


@dataclass(frozen=True)
class MetricValue:
    value: float | None
    sample: int

    @property
    def small(self):
        return 0 < self.sample < MIN_SAMPLE


@dataclass(frozen=True)
class Cell:
    total: int
    survivor: int
    killer: int
    values: dict

    def metric(self, key):
        return self.values[key]


def make_cell(rows):
    matches = [r.match for r in rows]
    s = summarize(matches)
    surv, kill = s.survivor, s.killer
    scores = [m.score for m in matches if m.score >= 0]
    def stat(numerator, denominator):
        return MetricValue(numerator / denominator if denominator else None, denominator)
    # A survivor escape and a killer 3–4K are our explicitly defined wins.
    # A 2K is not a win; exits and unconfirmed outcomes are excluded.
    values = {
        "matches": MetricValue(s.total, s.total),
        "win_rate": stat(surv.wins + sum(kill.distribution[3:]), surv.known + kill.known),
        "score": stat(sum(scores), len(scores)),
        "escape_rate": stat(surv.wins, surv.known),
        "kills_per_match": stat(kill.kills, kill.known),
        "kill_rate": stat(kill.kills, kill.known * 4),
        "four_k_rate": stat(kill.distribution[4], kill.known),
    }
    # Kill rate counts survivor outcomes, but its sample is complete matches.
    values["kill_rate"] = MetricValue(values["kill_rate"].value, kill.known)
    return Cell(s.total, surv.matches, kill.matches, values)


@dataclass(frozen=True)
class Heatmap:
    cells: tuple
    total: Cell
    undated: int


def build_heatmap(rows, *, start=None, end=None, role="", character="", now=None):
    """Inclusive local calendar dates; rows are assigned once to 7 x 24 cells."""
    if start and end and start > end:
        raise ValueError("Invalid date range")
    now = now or datetime.now().astimezone()
    cutoff=now.timestamp()
    groups = defaultdict(list)
    selected = []
    undated = 0
    for r in rows:
        if (role and r.match.role != role) or (character and r.character != character):
            continue
        d = r.timestamp
        if d is None or d.timestamp() > cutoff:
            undated += 1
            continue
        if (start and d.date() < start) or (end and d.date() > end):
            continue
        selected.append(r)
        groups[d.weekday(), d.hour].append(r)
    cells = tuple(tuple(make_cell(groups[day, hour]) for hour in range(24)) for day in range(7))
    return Heatmap(cells, make_cell(selected), undated)


def scale_max(data, metric):
    if metric in PERCENT_METRICS:
        return 1.
    if metric == "kills_per_match":
        return 4.
    return max(1., max((cell.metric(metric).value or 0 for row in data.cells for cell in row), default=0))


def color_for(metric, stat, ceiling):
    """Neutral missing values; muted low-sample result cells; sequential red."""
    if stat.value is None or (metric == "matches" and not stat.sample):
        return "#28282D"
    fraction = max(0., min(1., stat.value / ceiling))
    lo, hi = (51, 35, 42), (192, 54, 66)
    if metric != "matches" and stat.small:
        hi = (115, 72, 76)
    return "#" + "".join(f"{round(a+(b-a)*fraction):02x}" for a,b in zip(lo,hi))
