"""Derive sessions from recorded scoreboard timestamps, never from game duration."""
from dataclasses import dataclass
from datetime import datetime
from dbd_tracker.personal_stats import PERIODS, timestamp, summarize

GAPS=(30,60,90,120,180)
DEFAULT_GAP=60

@dataclass(frozen=True)
class Streak:
    best_positive:int=0
    best_negative:int=0
    current_positive:int=0
    current_negative:int=0

def session_streaks(matches):
    # The other role does not interrupt a role-specific streak. Unknown role
    # breaks both; uncertainty and disconnects are not counted as defeats.
    values={"survivor":[0,0,0,0],"killer":[0,0,0,0]}
    for m in matches:
        if m.role not in values:
            for v in values.values():v[2:]=[0,0]
            continue
        v=values[m.role]
        if m.role=="survivor":
            positive=m.my_outcome=="escaped";negative=m.my_outcome in ("dead","sacrificed")
        else:
            positive=3<=(m.dead or 0)<=4 and m.known>=3
            negative=m.complete and (m.dead or 0)<=2
        v[2]=v[2]+1 if positive else 0
        v[3]=v[3]+1 if negative else 0
        v[0]=max(v[0],v[2]);v[1]=max(v[1],v[3])
    return tuple(Streak(*values[r]) for r in ("survivor","killer"))

@dataclass(frozen=True)
class Session:
    start:datetime
    end:datetime
    matches:tuple
    summary:object
    survivor_streak:Streak
    killer_streak:Streak
    @property
    def id(self):return self.matches[0].id

@dataclass(frozen=True)
class SessionReport:
    sessions:tuple[Session,...]
    undated:int
    @property
    def total_matches(self):return sum(s.summary.total for s in self.sessions)

def build_sessions(matches,gap=DEFAULT_GAP,days=None,now=None):
    if gap not in GAPS or days not in PERIODS:raise ValueError("Invalid session filter")
    now=now or datetime.now().astimezone()
    if now.tzinfo is None:now=now.astimezone()
    valid=[];undated=0
    for m in matches:
        dt=timestamp(m.date,now)
        if dt is None or dt.timestamp()>now.timestamp():
            undated+=1;continue
        valid.append((dt.timestamp(),m.id,dt,m))
    valid.sort(key=lambda x:x[:2])
    groups=[]
    for entry in valid:
        if not groups or entry[0]-groups[-1][-1][0]>gap*60:groups.append([])
        groups[-1].append(entry)
    # Group before filtering so a session crossing midnight or the period
    # boundary is shown in full, once. Period refers to the last recorded match.
    cutoff=now.timestamp()-days*86400 if days is not None else float("-inf")
    sessions=[]
    for g in reversed(groups):
        if g[-1][0]<cutoff:continue
        items=tuple(x[3] for x in g)
        sessions.append(Session(g[0][2],g[-1][2],items,summarize(items),*session_streaks(items)))
    return SessionReport(tuple(sessions),undated)
