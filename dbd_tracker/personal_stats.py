"""Local personal statistics. No UI, database writes or network calls."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta

PERIODS=(None,7,30,90)

def fraction(n,d):
    return n/d if d else None

def timestamp(value,now):
    try:
        dt=datetime.fromisoformat(value)
        return dt.replace(tzinfo=now.tzinfo) if dt.tzinfo is None else dt.astimezone(now.tzinfo)
    except (ValueError,TypeError,OverflowError):
        return None

def filter_matches(matches,days,now):
    if days is None:return list(matches)
    # Rolling 24-hour periods, as in the existing Sheets statistics.
    start=now.timestamp()-days*86400
    end=now.timestamp()
    result=[]
    for m in matches:
        dt=timestamp(m.date,now)
        if dt is not None and start<=dt.timestamp()<=end:result.append(m)
    return result

@dataclass(frozen=True)
class RoleStats:
    matches: int
    known: int
    wins: int
    deaths: int
    disconnects: int
    kills: int
    distribution: tuple[int,...]
    avg_score: float | None
    scored: int
    @property
    def escape_rate(self):return fraction(self.wins,self.known)
    @property
    def kill_rate(self):return fraction(self.kills,self.known*4)
    @property
    def kills_per_match(self):return fraction(self.kills,self.known)
    @property
    def three_four_rate(self):return fraction(sum(self.distribution[3:]),self.known)

@dataclass(frozen=True)
class Summary:
    total: int
    survivor: RoleStats
    killer: RoleStats
    unknown: int

def role_stats(matches,killer):
    scores=[m.score for m in matches if m.score>=0]
    if killer:
        complete=[m for m in matches if m.complete]
        dist=tuple(sum((m.dead or 0)==i for m in complete) for i in range(5))
        # Only completely recorded 0–4K outcomes contribute to the rate.
        return RoleStats(len(matches),len(complete),0,0,0,sum(m.dead or 0 for m in complete),dist,
                         fraction(sum(scores),len(scores)),len(scores))
    results=Counter(m.my_outcome for m in matches)
    return RoleStats(len(matches),results["escaped"]+results["dead"]+results["sacrificed"],results["escaped"],results["dead"]+results["sacrificed"],
                     results["left"],0,(0,)*5,fraction(sum(scores),len(scores)),len(scores))

def summarize(matches):
    survivor=role_stats([m for m in matches if m.role=="survivor"],False)
    killer=role_stats([m for m in matches if m.role=="killer"],True)
    return Summary(len(matches),survivor,killer,len(matches)-survivor.matches-killer.matches)

@dataclass(frozen=True)
class Bucket:
    start: date
    end: date
    summary: Summary
    @property
    def label(self):
        return self.start.strftime("%d.%m") if self.start==self.end else self.start.strftime("%d.%m.%y")
    @property
    def full_label(self):
        start=self.start.strftime("%d.%m.%Y")
        return start if self.start==self.end else start+" – "+self.end.strftime("%d.%m.%Y")

def trend_buckets(matches,days,now):
    valid=[]
    for m in matches:
        dt=timestamp(m.date,now)
        if dt is not None and dt.timestamp()<=now.timestamp():valid.append((dt.date(),m))
    if days is None:
        if not valid:return []
        start=min(d for d,m in valid)
    else:
        start=datetime.fromtimestamp(now.timestamp()-days*86400,now.tzinfo).date()
    end=now.date()
    span=(end-start).days
    # Up to 32 daily points; longer periods use weeks or coarse date ranges,
    # keeping charts legible and memory bounded even for very old imports.
    step=1 if span<=31 else 7 if span<=180 else max(14,(span+23)//24)
    grouped={}
    for d,m in valid:
        index=(d-start).days//step
        if index>=0:grouped.setdefault(index,[]).append(m)
    result=[]
    for i in range(span//step+1):
        bucket_start=start+timedelta(days=i*step)
        # Avoid possible overflow close to date.max.
        bucket_end=bucket_start+timedelta(days=min(step-1,(end-bucket_start).days))
        result.append(Bucket(bucket_start,bucket_end,summarize(grouped.get(i,[]))))
    return result

def best_streaks(matches,now):
    """Role-specific consecutive observed wins, ordered by saved timestamp/id."""
    ordered=[]
    for m in matches:
        dt=timestamp(m.date,now)
        if dt is not None and dt.timestamp()<=now.timestamp():
            ordered.append((dt.timestamp(),m.id,m))
    current={"survivor":0,"killer":0}
    best=dict(current)
    for _,_,m in sorted(ordered,key=lambda item:item[:2]):
        role=m.role
        if role not in current:
            # Unknown role may have been a loss for either sequence.
            current={"survivor":0,"killer":0}
            continue
        won=m.my_outcome=="escaped" if role=="survivor" else 3<=(m.dead or 0)<=4 and m.known>=3
        current[role]=current[role]+1 if won else 0
        best[role]=max(best[role],current[role])
    return best["survivor"],best["killer"]

@dataclass(frozen=True)
class Dashboard:
    summary: Summary
    activity: tuple[Summary,Summary,Summary]
    trend: tuple[Bucket,...]
    undated: int
    best_escape_streak: int=0
    best_kill_streak: int=0

def build_stats(matches,days=None,now=None):
    if days not in PERIODS:raise ValueError("Unsupported statistics period")
    now=now or datetime.now().astimezone()
    if now.tzinfo is None:now=now.astimezone()
    matches=list(matches)
    selected=filter_matches(matches,days,now)
    trend=tuple(trend_buckets(selected,days,now))
    summary=summarize(selected)
    activity=tuple(summarize(filter_matches(matches,p,now)) for p in (None,7,30))
    return Dashboard(summary,activity,trend,summary.total-sum(b.summary.total for b in trend),*best_streaks(selected,now))
