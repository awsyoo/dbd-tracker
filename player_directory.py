"""Read-only aggregation of encounters by visible nickname, not account ID."""
from dataclasses import dataclass
from datetime import datetime
import unicodedata


def nickname_key(value):
    return unicodedata.normalize("NFC", value.strip()).casefold()


def date_key(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, TypeError, OSError, OverflowError):
        return float("-inf")


@dataclass(frozen=True)
class Player:
    key: str
    nick: str
    encounters: tuple
    matches: int
    ally_matches: int
    opponent_matches: int
    first: str
    last: str

    @property
    def relation(self):
        if self.ally_matches and self.opponent_matches:
            return "both"
        if self.ally_matches:
            return "ally"
        if self.opponent_matches:
            return "opponent"
        return "unknown"

    @property
    def ambiguous(self):
        return len(self.encounters) > self.matches


def build_players(encounters):
    groups = {}
    for e in encounters:
        if e.status == "player" and nickname_key(e.nick):
            groups.setdefault(nickname_key(e.nick), []).append(e)
    players = []
    for key, entries in groups.items():
        entries.sort(key=lambda e: (date_key(e.date), e.match_id, -e.slot), reverse=True)
        ids = {e.match_id for e in entries}
        ally = {e.match_id for e in entries if e.relation == "ally"}
        enemy = {e.match_id for e in entries if e.relation == "opponent"}
        dated = [e.date for e in entries if date_key(e.date) != float("-inf")]
        players.append(Player(key, entries[0].nick.strip(), tuple(entries), len(ids),
                              len(ally), len(enemy), dated[-1] if dated else "", dated[0] if dated else ""))
    return players


def filter_players(players, query="", relation="", repeats=False, sort="matches", descending=True):
    q = nickname_key(query)
    def include(p):
        return (q in p.key and (not repeats or p.matches > 1)
                and (not relation or p.relation == relation
                     or (p.relation == "both" and relation in ("ally", "opponent"))))
    keys = {"nick": lambda p: p.key, "matches": lambda p: p.matches,
            "relation": lambda p: p.relation, "first": lambda p: date_key(p.first),
            "last": lambda p: date_key(p.last)}
    result = sorted((p for p in players if include(p)), key=lambda p: p.key)
    return sorted(result, key=keys[sort], reverse=descending)


def encounter_outcome(e, match):
    if e.role == "survivor":
        return e.outcome if e.outcome in ("dead", "escaped", "left") else "unknown"
    if e.role == "killer" and match:
        if match.complete:
            return f"{match.dead}K"
        if match.known:
            return "partial"
    return "unknown"
