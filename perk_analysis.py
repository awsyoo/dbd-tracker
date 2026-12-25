"""Local perk and exact-build usage; no cross-role or missing-data imputation."""
from dataclasses import dataclass
from collections import defaultdict
from datetime import datetime
from personal_stats import filter_matches, PERIODS


@dataclass(frozen=True)
class Observation:
    match_id: int
    date: str
    role: str
    relation: str
    perks: tuple
    result: float | None
    character: str = ""
    score: int = -1
    outcome: str = "unknown"

    @property
    def complete(self):
        # Empty slots are known; None means unrecognized; () means never recorded.
        return len(self.perks) == 4 and all(p is not None for p in self.perks)


@dataclass(frozen=True)
class Usage:
    perks: tuple
    confirmed: int
    complete_picks: int
    complete_total: int
    known: int
    result_sum: float

    @property
    def pick_rate(self):
        return self.complete_picks / self.complete_total if self.complete_total else None

    @property
    def result_rate(self):
        return self.result_sum / self.known if self.known else None


@dataclass(frozen=True)
class Analysis:
    matches: int
    total: int
    recorded: int
    complete: int
    known: int
    result_sum: float
    perks: tuple[Usage, ...]
    builds: tuple[Usage, ...]

    @property
    def baseline(self):
        return self.result_sum / self.known if self.known else None


def select_observations(observations, role="survivor", source="self", days=None, now=None):
    if role not in ("survivor", "killer"):
        raise ValueError("Unsupported role")
    if source not in ("self", "ally", "opponent", "others", "all", "unknown"):
        raise ValueError("Unsupported player source")
    if days not in PERIODS:
        raise ValueError("Unsupported period")
    now = now or datetime.now().astimezone()
    if now.tzinfo is None:
        now = now.astimezone()
    return filter_matches(
        (o for o in observations if o.role == role and
         (source == "all" or o.relation == source or
          (source == "others" and o.relation != "self"))),
        days, now)

def build_analysis(observations, role="survivor", source="self", days=None, now=None):
    selected = select_observations(observations, role, source, days, now)
    complete = sum(o.complete for o in selected)
    known = [o.result for o in selected if o.result is not None]
    perk_groups = defaultdict(list)
    build_groups = defaultdict(list)
    for o in selected:
        for p in set(o.perks):
            if p:
                perk_groups[(p,)].append(o)
        if o.complete:
            key = tuple(sorted(o.perks, key=lambda p: (not bool(p), p.casefold())))
            build_groups[key].append(o)

    def summarize(groups):
        rows = []
        for key, samples in groups.items():
            results = [o.result for o in samples if o.result is not None]
            rows.append(Usage(key, len(samples), sum(o.complete for o in samples),
                              complete, len(results), sum(results)))
        return tuple(sorted(rows, key=lambda r: (-r.confirmed, tuple(p.casefold() for p in r.perks))))

    return Analysis(len({o.match_id for o in selected}), len(selected),
                    sum(bool(o.perks) for o in selected), complete,
                    len(known), sum(known), summarize(perk_groups), summarize(build_groups))


def sort_usage(rows, column, descending):
    getters = {"name": lambda r: tuple(p.casefold() for p in r.perks),
               "confirmed": lambda r: r.confirmed, "complete": lambda r: r.complete_picks,
               "pick": lambda r: r.pick_rate, "known": lambda r: r.known,
               "result": lambda r: r.result_rate}
    get = getters[column]
    # Unknown percentages remain last even when sorting ascending.
    stable = sorted(rows, key=getters["name"])
    valid = [r for r in stable if get(r) is not None]
    return sorted(valid, key=get, reverse=descending) + [r for r in stable if get(r) is None]
