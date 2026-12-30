"""Map metadata independent of the optional timeline, and local map statistics."""
from dataclasses import dataclass
from datetime import datetime
from collections import defaultdict
from dbd_tracker.map_catalog import BY_ID, MAPS
from dbd_tracker.personal_stats import filter_matches, PERIODS, role_stats

def canonical_map_id(value):
    return value if isinstance(value,str) and value in BY_ID else ""

def map_label(value,language):
    m=BY_ID.get(value)
    return m.label(language) if m else ("Не определена" if language=="ru" else "Unknown")

def map_choices(language):
    return {map_label("",language):"",**{m.label(language):m.id for m in sorted(MAPS,key=lambda m:m.label(language).casefold())}}

class MapVisit:
    """Latch a verified intro for the current foreground match, never the overlay's manual map."""
    def __init__(self):self.reset()
    def reset(self):
        self.phase="unknown";self.map_id="";self.at=None;self.entered_at=None
    def observe(self,phase,map_id,now):
        if phase not in ("menu","lobby","loading","match","results"):return
        if self.at is not None and now-self.at>5400:self.reset()
        if phase in ("menu","lobby") or (phase=="loading" and self.phase in ("match","results")) or (phase=="match" and self.phase=="results"):
            self.map_id=""
        if phase in ("loading","match") and canonical_map_id(map_id):
            self.map_id=map_id
        if phase!=self.phase:self.entered_at=now
        self.phase=phase;self.at=now
    def candidate(self,now,scoreboard=False):
        if self.at is None or not self.map_id:return ""
        age=now-self.at
        if scoreboard and self.phase in ("loading","match","results") and 0<=age<=5400:return self.map_id
        # F9 may be pressed before phase confirmation; the review remains editable.
        if self.phase=="results" and 0<=age<=30:return self.map_id
        if self.phase in ("loading","match") and 0<=age<=30:return self.map_id
        return ""

@dataclass(frozen=True)
class MapRow:
    map_id:str
    role:str
    stats:object
    matches:tuple
    @property
    def rate(self):
        return self.stats.escape_rate if self.role=="survivor" else self.stats.kill_rate
    @property
    def secondary(self):
        return self.stats.kills_per_match if self.role=="killer" else None

def analyze_maps(matches,role="all",days=None,character="",now=None):
    if days not in PERIODS or role not in ("all","survivor","killer"):raise ValueError("Invalid map filter")
    now=now or datetime.now().astimezone()
    if now.tzinfo is None:now=now.astimezone()
    selected=[m for m in filter_matches(matches,days,now) if m.role in ("survivor","killer") and (role=="all" or m.role==role) and (not character or m.character==character)]
    groups=defaultdict(list)
    for m in selected:groups[canonical_map_id(m.map_id),m.role].append(m)
    rows=[MapRow(k,r,role_stats(items,r=="killer"),tuple(items)) for (k,r),items in groups.items()]
    return sorted(rows,key=lambda r:(not bool(r.map_id),-r.stats.matches,r.role,r.map_id)),len(selected),sum(bool(canonical_map_id(m.map_id)) for m in selected)
