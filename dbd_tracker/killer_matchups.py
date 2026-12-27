"""Personal survivor results grouped by the opposing base killer, including anonymous seats."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from dbd_tracker.personal_stats import PERIODS,filter_matches,role_stats,fraction

@dataclass(frozen=True)
class KillerMatchup:
    character:str
    matches:tuple
    personal:object
    team:object
    total:int
    @property
    def share(self):return fraction(self.personal.matches,self.total)
    @property
    def team_escape_rate(self):
        # Four known, non-disconnected survivor outcomes only.
        return None if not self.team.known else 1-self.team.kill_rate

@dataclass(frozen=True)
class MatchupReport:
    rows:tuple[KillerMatchup,...]
    total:int
    identified:int

def analyze_matchups(matches,seats,days=None,survivor="",now=None):
    """seats contains (match_id, validated canonical killer name) for actual saved seats."""
    if days not in PERIODS:raise ValueError("Invalid period")
    now=now or datetime.now().astimezone()
    if now.tzinfo is None:now=now.astimezone()
    selected=[m for m in filter_matches(matches,days,now) if m.role=="survivor" and (not survivor or m.character==survivor)]
    by_match=defaultdict(list)
    for mid,char in seats:by_match[mid].append(char)
    groups=defaultdict(list)
    for m in selected:
        names=by_match[m.id]
        # Missing/ambiguous seats must never be guessed, even if one name matched.
        groups[names[0] if len(names)==1 else ""].append(m)
    rows=[KillerMatchup(c,tuple(items),role_stats(items,False),role_stats(items,True),len(selected)) for c,items in groups.items()]
    rows.sort(key=lambda r:(not r.character,-r.personal.matches,r.character))
    return MatchupReport(tuple(rows),len(selected),sum(r.personal.matches for r in rows if r.character))
