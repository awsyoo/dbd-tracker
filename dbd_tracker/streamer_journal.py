"""Ephemeral, last-lobby diagnostic snapshot; never written to disk."""
from dataclasses import dataclass, replace
import time


@dataclass(frozen=True)
class Observation:
    nickname: str
    character: str
    state: str  # candidate / anonymous / self / unsupported / ambiguous
    confidence: float
    box: tuple=()
    header_box: tuple=()


@dataclass(frozen=True)
class JournalRow:
    nickname: str
    character: str
    state: str
    confidence: float
    channel: str=""
    checked_at: float=0
    refreshing: bool=False
    meetings: int | None=None


def lobby_status_text(role,tr):
    return {"survivor":tr("Обнаружено лобби за выжившего","Survivor lobby detected"),
            "killer":tr("Обнаружено лобби за убийцу","Killer lobby detected")}.get(
                role,tr("Лобби обнаружено · роль уточняется","Lobby detected · identifying role"))


class LobbyJournal:
    def __init__(self):
        self.rows=()
        self.active=False
        self.reason="waiting"
        self.role=""
        self.captured_at=0
        self.scan_count=0
        self.capture_count=0
        self.processed_count=0
        self.stale_count=0
        self.scan_ms=0.
        self.attempted_at=0
        self.request_count=0
        self.overlay_error=False
        self.overlay_count=0

    def scan(self,observations,confirmed,now=None,*,role=None,provisional=False):
        now=time.time() if now is None else now
        # Retain completed checks only during the same live snapshot sequence.
        old={(row.nickname,row.character):row for row in self.rows} if self.active else {}
        rows=[]
        for item in observations:
            if item.state!="candidate":
                row=JournalRow(item.nickname,item.character,item.state,item.confidence)
            elif item.nickname not in confirmed:
                row=JournalRow(item.nickname,item.character,"recognizing",item.confidence)
            else:
                previous=old.get((item.nickname,item.character))
                if previous and previous.state not in ("recognizing","interrupted"):
                    row=replace(previous,confidence=item.confidence)
                else:
                    row=JournalRow(item.nickname,item.character,"queued",item.confidence)
            rows.append(row)
        self.rows=tuple(rows)
        if role in ("survivor","killer"):self.role=role
        elif not self.active:self.role=""
        self.active=not provisional
        self.reason="confirming_lobby" if provisional else "lobby" if rows else "empty"
        self.captured_at=now
        self.attempted_at=now
        if not provisional:self.scan_count+=1

    def started(self,names):
        names=set(names)
        self.rows=tuple(replace(row,state="checking") if row.nickname in names and row.state in ("recognizing","queued","interrupted","error")
                        else replace(row,refreshing=True) if row.nickname in names else row for row in self.rows)

    def finished(self,names,outcomes,now=None):
        now=time.time() if now is None else now
        names=set(names)
        self.rows=tuple(replace(row,state=outcomes.get(row.nickname,("unknown",""))[0],
                                channel=outcomes.get(row.nickname,("unknown",""))[1],
                                checked_at=now,refreshing=False)
                        if self.active and row.nickname in names and row.state not in ("recognizing","queued","anonymous","self","unsupported","ambiguous_ocr","unreadable")
                        else row for row in self.rows)

    def freeze(self,reason="paused",observed=False):
        if observed:
            self.attempted_at=time.time()
        self.rows=tuple(replace(row,state="interrupted",refreshing=False) if row.state in ("queued","checking","recognizing")
                        else replace(row,refreshing=False) for row in self.rows)
        self.active=False
        self.role=""
        self.overlay_count=0
        self.reason=reason


class LobbyMembership:
    """One active lookup per stable visit; retry only inconclusive failures."""
    def __init__(self):
        self.sequence=0
        self.visits={}
        self.misses={}
        self.results={}
        self.inflight={}
        self.meetings={}
        self.retry_until={}

    def reset(self):
        self.visits.clear();self.misses.clear();self.results.clear()
        self.inflight.clear();self.meetings.clear();self.retry_until.clear()

    def interrupt(self):
        self.inflight.clear()

    def departed(self,names):
        for name in names:
            self.visits.pop(name,None);self.misses.pop(name,None)
            self.results.pop(name,None);self.inflight.pop(name,None);self.meetings.pop(name,None);self.retry_until.pop(name,None)

    def update(self, current, confirmed):
        current=set(current)
        for name in list(self.visits):
            self.misses[name]=0 if name in current else self.misses[name]+1
            if self.misses[name]>=3:
                self.visits.pop(name);self.misses.pop(name)
                self.results.pop(name,None);self.inflight.pop(name,None);self.meetings.pop(name,None);self.retry_until.pop(name,None)
        for name in confirmed:
            if name not in self.visits:
                self.sequence+=1
                self.visits[name]=self.sequence;self.misses[name]=0

    def pending(self, confirmed, now=None):
        now=time.time() if now is None else now
        def expired(name):
            result=self.results.get(name)
            if result is None:return True
            state,_,checked=result
            return state in ("error","unknown") and now-checked>=20
        return {n:self.visits[n] for n in confirmed if n in self.visits and n not in self.inflight and now>=self.retry_until.get(n,0.) and expired(n)}

    def started(self,batch):
        self.inflight.update(batch)

    def finished(self,batch,outcomes,now=None,*,retry_seconds=0):
        now=time.time() if now is None else now
        for name,token in batch.items():
            if self.visits.get(name)==token and self.inflight.get(name)==token:
                state,channel=outcomes.get(name,("unknown",""))
                self.results[name]=(state,channel,now)
                if retry_seconds>0:self.retry_until[name]=now+retry_seconds
                else:self.retry_until.pop(name,None)
                self.inflight.pop(name,None)

    def apply(self,journal):
        rows=[]
        for row in journal.rows:
            n=row.nickname
            if row.state in ("anonymous","self","unsupported","ambiguous_ocr","unreadable"):
                rows.append(replace(row,meetings=self.meetings.get(n) if row.state=="unsupported" else None));continue
            if n in self.results:
                state,channel,checked=self.results[n]
                row=replace(row,state=state,channel=channel,checked_at=checked,refreshing=n in self.inflight)
            elif n in self.inflight:
                row=replace(row,state="checking",refreshing=False)
            elif n in self.visits:
                row=replace(row,state="queued",refreshing=False)
            rows.append(replace(row,meetings=self.meetings.get(n)))
        journal.rows=tuple(rows)
