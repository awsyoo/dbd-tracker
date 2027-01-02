"""Pure temporal confirmation of four observations from one HUD frame."""
from dataclasses import dataclass
from math import isfinite

from dbd_tracker.game_state.observations import FrameStamp
from dbd_tracker.recognition.observations import PortraitReading

TERMINAL=frozenset(("dead","escaped","sacrificed","disconnected"))
MOBILE=frozenset(("free","injured"))
STATES=TERMINAL|MOBILE|{"hooked","downed","carried"}
MAX_GAP=1.25
HOOK_OCCLUSION=2.5


@dataclass(frozen=True, slots=True)
class PortraitTransition:
    slot: int
    previous: str | None
    state: str
    kind: str
    at: float
    strength: float
    continuous: bool


@dataclass(frozen=True, slots=True)
class PortraitResult:
    frame: FrameStamp
    layout: object
    readings: tuple
    states: tuple
    seen: tuple
    anchored: tuple
    transitions: tuple
    coherent: bool


@dataclass
class _Slot:
    state: str | None=None
    seen: float | None=None
    anchored: bool=False
    pending: str | None=None
    first: float=0.
    hits: int=0
    weakest: float=0.
    pending_seen: float=0.

    def clear_pending(self):
        self.pending=None;self.hits=0

    def gap(self):
        self.anchored=False;self.clear_pending()

    def read(self,slot,reading,now,supported=False):
        name,score=reading.state,reading.strength
        if self.state in TERMINAL:
            if name==self.state:self.seen=now
            return None
        if self.state=="hooked" and self.anchored and name in MOBILE and score<.90 and not supported:
            # A weak isolated reading cannot erase a hook or claim release.
            name=None
        gap_limit=HOOK_OCCLUSION if self.state=="hooked" and supported else MAX_GAP
        if name is None:
            # A few unreadable animation frames do not erase a confirmed hook
            # while the other HUD slots remain visible. Unknown never counts.
            if self.seen is None or now-self.seen>gap_limit:self.gap()
            elif not (supported and self.state=="hooked" and self.pending in MOBILE
                      and now-self.pending_seen<=.45):self.clear_pending()
            return None
        if name==self.state and self.anchored:
            self.seen=now;self.clear_pending();return None
        compatible=self.anchored and self.state=="hooked" and self.pending in MOBILE and name in MOBILE
        if name!=self.pending and not compatible:
            if self.anchored and self.seen is not None and now-self.seen>gap_limit:self.gap()
            self.pending=name;self.first=now;self.hits=1;self.weakest=score
        else:
            self.pending=name;self.hits+=1;self.weakest=min(self.weakest,score)
        self.pending_seen=now
        # Terminal outcomes need three strong observations.
        needed=3 if name in TERMINAL or self.weakest<.90 else 2
        duration=2. if self.anchored and self.state=="injured" and name=="free" else .06 if self.weakest>=.90 else .35
        if self.anchored and self.state=="injured" and name=="free":
            # Missing red lines in low-confidence portrait reads are common
            # during lighting/animation changes. Do not log a heal from a
            # short burst of these; keep the previously confirmed injury.
            needed=max(needed,4)
            if self.weakest<.85:duration=5.
        # Animation frames after a pickup or a flash across a healthy
        # portrait cannot establish a new injury/recovery by themselves.
        if self.anchored and ((self.state=="free" and name=="injured") or
                (self.state in ("downed","carried") and name in MOBILE)):
            needed=max(needed,3);duration=max(duration,.30)
        if self.state=="hooked" and name in MOBILE and self.weakest<.90:
            # Healthy portraits legitimately score around .72; a blanket .90
            # threshold discarded real releases. Require independent, sustained
            # mobile observations and corroborating HUD slots instead.
            if self.anchored and supported:
                needed=max(needed,4);duration=max(duration,.40)
            elif self.anchored:
                return None
        if self.hits<needed or now-self.first<duration:return None
        old=self.state;continuous=self.anchored and old is not None
        kind="observed" if not continuous else {
            ("hooked","free"):"unhook",("hooked","injured"):"unhook",
            ("downed","free"):"recovered",("downed","injured"):"recovered",
            ("carried","free"):"released",("carried","injured"):"released",
            ("carried","downed"):"dropped",("injured","free"):"healed",
        }.get((old,name),name)
        # Timestamp the first observed state, never manufacture a missing stage.
        event=PortraitTransition(slot,old,name,kind,self.first,self.weakest,continuous)
        self.state=name;self.seen=now;self.anchored=True;self.clear_pending()
        return event


class PortraitValidator:
    """Match-scoped, monotonically ordered evidence; unknown is never a state."""
    def __init__(self):
        self.match_id=None;self.frame=None;self.layout=None;self.slots=[_Slot() for _ in range(4)]

    def interrupt(self):
        for slot in self.slots:slot.gap()

    def observe(self,match_id,frame,layout,readings):
        if len(readings)!=4:return None
        if self.match_id!=match_id:
            self.__init__();self.match_id=match_id
        if self.frame is not None:
            if frame.sequence<=self.frame.sequence or frame.captured_at<=self.frame.captured_at:return None
            if frame.window_epoch!=self.frame.window_epoch or frame.captured_at-self.frame.captured_at>MAX_GAP or layout!=self.layout:
                self.interrupt()
        self.frame=frame;self.layout=layout
        def normalize(r):
            if not isinstance(r,PortraitReading) or r.state not in STATES or not isfinite(r.strength):
                return PortraitReading(None,0.)
            # The portrait classifier deliberately returns .72 for a
            # chromatic non-symbol portrait. Permit repeated weak healthy
            # observations; a release requires sustained corroboration.
            minimum=.90 if r.state in TERMINAL else .72 if r.state=="free" else .80
            return r if minimum<=r.strength<=1. else PortraitReading(None,0.)
        clean=tuple(normalize(r) for r in readings)
        coherent=sum(r.state is not None for r in clean)>=2
        if not coherent:
            # Layout was independently established. A recent anchored slot
            # can still be observed when other portraits become unreadable.
            # Never acquire a new slot or accept weak evidence in isolation.
            clean=tuple(r if slot.anchored and slot.seen is not None
                        and frame.captured_at-slot.seen<=MAX_GAP and r.strength>=.90
                        else PortraitReading(None,0.) for slot,r in zip(self.slots,clean))
        readable=sum(r.state is not None for r in clean)
        changes=tuple(t for i,(slot,r) in enumerate(zip(self.slots,clean))
                      if (t:=slot.read(i,r,frame.captured_at,readable-int(r.state is not None)>=2)) is not None)
        return PortraitResult(frame,layout,clean,tuple(s.state for s in self.slots),
                              tuple(s.seen for s in self.slots),tuple(s.anchored for s in self.slots),
                              changes,coherent)
