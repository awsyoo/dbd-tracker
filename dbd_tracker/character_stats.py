"""Character usage and outcomes from local participant observations."""
from collections import defaultdict
from dataclasses import dataclass
from dbd_tracker.perk_analysis import Observation, build_analysis, select_observations
from dbd_tracker.player_directory import date_key


@dataclass(frozen=True)
class CharacterStats:
    name: str
    entries: tuple[Observation, ...]
    total: int
    matches: int
    known: int
    result_sum: float
    average_score: float | None

    @property
    def picks(self):
        return len(self.entries)

    @property
    def share(self):
        return self.picks / self.total if self.total else None

    @property
    def result_rate(self):
        return self.result_sum / self.known if self.known else None

    @property
    def last(self):
        return next((e.date for e in self.entries if date_key(e.date) != float("-inf")), "")

    def builds(self, role):
        # The entries already satisfy the exact source, role and period filters.
        return build_analysis(self.entries, role, "all")


@dataclass(frozen=True)
class CharacterSummary:
    total: int
    matches: int
    known_characters: int
    catalog_size: int
    unknown: int
    rows: tuple[CharacterStats, ...]


def build_character_stats(observations, catalog, role="survivor", source="self", days=None, now=None):
    selected = select_observations(observations,role,source,days,now)
    allowed = {name for name, data in catalog.items() if data.get("role") == role}
    groups = defaultdict(list)
    for o in selected:
        groups[o.character if o.character in allowed else ""].append(o)
    rows = []
    for name in sorted(allowed | set(groups)):
        entries = tuple(sorted(groups[name], key=lambda e:(date_key(e.date), e.match_id),reverse=True))
        results = [e.result for e in entries if e.result is not None]
        scores = [e.score for e in entries if e.score >= 0]
        rows.append(CharacterStats(name,entries,len(selected),len({e.match_id for e in entries}),
                                   len(results),sum(results),sum(scores)/len(scores) if scores else None))
    return CharacterSummary(len(selected),len({e.match_id for e in selected}),
                            sum(bool(name) and bool(entries) for name,entries in groups.items()),
                            len(allowed),len(groups.get("",())),tuple(rows))


def sort_characters(rows, column, descending, display):
    keys = {"name": lambda r: display(r.name).casefold(), "picks": lambda r:r.picks,
            "matches": lambda r:r.matches,"share":lambda r:r.share,"known":lambda r:r.known,
            "rate":lambda r:r.result_rate,"score":lambda r:r.average_score,
            "last":lambda r:date_key(r.last) if r.last else None}
    get = keys[column]
    stable = sorted(rows,key=keys["name"])
    return sorted((r for r in stable if get(r) is not None),key=get,reverse=descending) + [
        r for r in stable if get(r) is None]
