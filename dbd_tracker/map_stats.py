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
    """Latch a verified map independently of volatile HUD and phase OCR."""
    def __init__(self):self.reset()
    def reset(self):
        self.phase="unknown";self.map_id="";self.at=None;self.entered_at=None
        self.boundary_at=-1e9;self.map_sample_at=-1e9;self.confirmed_at=-1e9;self.pending_map="";self.map_hits=0;self.pending_times=set();self.history=[];self.last_scoreboard_at=-1e9
    def _clear_map(self,now):
        start=self.confirmed_at if self.map_id else self.boundary_at
        if start!=-1e9 and start<now:
            self.history.append((self.map_id,start,now))
            self.history=self.history[-6:]
        self.map_id="";self.pending_map="";self.map_hits=0;self.pending_times=set()
        self.boundary_at=now;self.map_sample_at=-1e9;self.confirmed_at=-1e9
    def note_map(self,map_id,now,confirmed=False):
        """Each capture votes independently; later HUD frames cannot erase a vote."""
        if not canonical_map_id(map_id):return False
        if now<self.boundary_at:
            # A buffered intro may be recognized after the next lobby.
            # Attach strong evidence only to the archived interval containing
            # that frame, never to the new match or over a known map.
            if confirmed:
                for i in range(len(self.history)-1,-1,-1):
                    old,start,end=self.history[i]
                    if start<=now<end and not old:
                        self.history[i]=(map_id,now,end)
                        return True
            return False
        if now<self.map_sample_at and (map_id!=self.pending_map or abs(now-self.map_sample_at)>20) and not confirmed:return False
        if not confirmed:
            if map_id!=self.pending_map or abs(now-self.map_sample_at)>20:self.pending_times=set()
            if now in self.pending_times:return False
            self.pending_times.add(now)
            self.pending_times=set(sorted(self.pending_times)[-8:])
            self.pending_map=map_id;self.map_sample_at=max(now,self.map_sample_at)
            self.map_hits=len(self.pending_times)
            if self.map_hits<2:return False
            evidence_at=min(self.pending_times)
        else:
            evidence_at=now
            if map_id!=self.pending_map:self.pending_times=set()
        # A post-scoreboard intro can identify a new trial even if the game
        # phase watcher missed the intervening lobby (including the same map).
        if evidence_at>self.last_scoreboard_at and self.last_scoreboard_at>=self.confirmed_at and self.map_id:
            self._clear_map(evidence_at)
        elif self.map_id and self.map_id!=map_id:
            if evidence_at<self.confirmed_at:return False
            self._clear_map(evidence_at)
        self.map_sample_at=max(now,self.map_sample_at);self.pending_map=map_id;self.map_hits=max(2,self.map_hits)
        if self.map_id!=map_id:self.confirmed_at=evidence_at
        self.map_id=map_id
        if self.phase in ("unknown","menu","lobby") or (self.phase=="results" and self.at is not None and now>self.at):
            self.phase="loading";self.entered_at=now
        self.at=max(now,self.at if self.at is not None else now)
        return True
    def observe(self,phase,map_id,now):
        if phase not in ("menu","lobby","loading","match","results"):return
        if phase=="results":self.last_scoreboard_at=max(self.last_scoreboard_at,now)
        if self.at is not None and now<self.at:
            if map_id:self.note_map(map_id,now,confirmed=True)
            return
        if self.at is not None and now-self.at>5400:self.reset()
        if (phase in ("menu","lobby") and phase!=self.phase) or (phase=="loading" and self.phase in ("match","results") and map_id!=self.map_id):
            self._clear_map(now)
        if phase!=self.phase:self.entered_at=now
        self.phase=phase;self.at=now
        if phase in ("loading","match") and canonical_map_id(map_id):self.note_map(map_id,now,confirmed=True)
    def scoreboard_map(self,now,overlay_detection=None):
        """Snapshot before overlay cleanup; only automatic detection can be supplied."""
        if overlay_detection:
            map_id,at=overlay_detection
            if self.boundary_at<at<=now and at>=self.confirmed_at:
                self.note_map(map_id,at,confirmed=True)
        # A stored screenshot can precede the latest phase observation or
        # even the next lobby. Resolve by the actual capture timestamp.
        return self.at_capture(now)
    def at_capture(self,now):
        if self.map_id and self.boundary_at<=self.confirmed_at<=now and now-self.confirmed_at<=5400:
            return self.map_id
        for map_id,start,end in reversed(self.history):
            if start<=now<end and now-start<=5400:return map_id
        return ""
    def candidate(self,now,scoreboard=False):
        if self.at is None or not self.map_id:return ""
        age=now-self.at
        if scoreboard and self.phase in ("loading","match","results") and 0<=age<=5400:return self.map_id
        if self.phase in ("loading","match","results") and 0<=age<=30:return self.map_id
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
