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


@dataclass(frozen=True)
class JournalRow:
    nickname: str
    character: str
    state: str
    confidence: float
    channel: str=""
    checked_at: float=0
    refreshing: bool=False


class LobbyJournal:
    def __init__(self):
        self.rows=()
        self.active=False
        self.reason="waiting"
        self.captured_at=0
        self.scan_count=0
        self.attempted_at=0

    def scan(self,observations,confirmed,now=None):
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
        self.active=True
        self.reason="lobby" if rows else "empty"
        self.captured_at=now
        self.attempted_at=now
        self.scan_count+=1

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
                        if self.active and row.nickname in names and row.state not in ("recognizing","queued","anonymous","self","unsupported","ambiguous_ocr")
                        else row for row in self.rows)

    def freeze(self,reason="paused",observed=False):
        if observed:
            self.attempted_at=time.time();self.scan_count+=1
        self.rows=tuple(replace(row,state="interrupted",refreshing=False) if row.state in ("queued","checking","recognizing")
                        else replace(row,refreshing=False) for row in self.rows)
        self.active=False
        self.reason=reason
