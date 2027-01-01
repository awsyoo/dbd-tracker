"""Local observation-only match timeline. No game process or memory access."""
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import datetime
import json
import re
import sqlite3
import time
import unicodedata
import uuid
from dbd_tracker.timeline_catalog import canonical_notification, notification_details, event_group, IGNORED_NOTIFICATIONS, ignored_event

SCHEMA = """
CREATE TABLE IF NOT EXISTS timeline_sessions(
 id TEXT PRIMARY KEY, match_id INTEGER UNIQUE REFERENCES matches(id) ON DELETE CASCADE,
 started_at TEXT NOT NULL, duration_ms INTEGER NOT NULL DEFAULT 0,
 status TEXT NOT NULL, partial INTEGER NOT NULL DEFAULT 1,
 names TEXT NOT NULL DEFAULT '{}', participants TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS timeline_events(
 id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES timeline_sessions(id) ON DELETE CASCADE,
 participant_id INTEGER, type TEXT NOT NULL, category TEXT NOT NULL,
 timestamp_ms INTEGER NOT NULL, detected_at TEXT NOT NULL, duration_ms INTEGER,
 source TEXT NOT NULL, confidence REAL NOT NULL, payload TEXT NOT NULL, raw_text TEXT
);
CREATE INDEX IF NOT EXISTS timeline_events_session ON timeline_events(session_id,timestamp_ms,id);
CREATE TABLE IF NOT EXISTS timeline_feedback(
 id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES timeline_sessions(id) ON DELETE CASCADE,
 event_id INTEGER REFERENCES timeline_events(id) ON DELETE CASCADE,
 timestamp_ms INTEGER NOT NULL, verdict TEXT NOT NULL, note TEXT NOT NULL
);
"""

def wall_time():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")

def name_key(value):
    return unicodedata.normalize("NFC", value).strip().casefold()

@dataclass(frozen=True)
class Observation:
    now: float
    valid: bool = False
    states: tuple = (None,)*4
    generators: int | None = None
    intro: str | None = None
    end: bool | None = None
    names: tuple = (None,)*4
    scores: tuple | None = None
    confidence: tuple = (0.,)*4
    bot_slots: tuple | None = None
    deep_wounds: tuple = (None,)*4
    chases: tuple = (None,)*4
    exit_ready: bool | None = None
    collapse: bool | None = None
    activities: tuple = (None,)*4
    hook_counts: tuple = (None,)*4
    hatch_open: bool | None = None
    # None preserves the legacy full-frame observation contract. A missing
    # sampled group is not an unknown/negative visual observation.
    sampled: frozenset | None = None
    # Ephemeral thumbnails from the user’s visible HUD. Never persisted.
    portrait_tiles: tuple = field(default=(None,)*4,repr=False,compare=False)

    def sampled_group(self,group):return self.sampled is None or group in self.sampled

@dataclass
class Event:
    type: str
    category: str
    timestamp_ms: int
    participant_id: int | None = None
    duration_ms: int | None = None
    source: str = "hud"
    confidence: float = 1.
    payload: dict = field(default_factory=dict)
    raw_text: str | None = None
    detected_at: str = field(default_factory=wall_time)

def parse_scores(lines):
    """Only explicit +points/MAX notifications; retain original OCR, not guesses."""
    result=[]
    for i,(raw, confidence) in enumerate(lines):
        if not re.search(r"(?:\+\s*\d+|\bMAX|\bМАКС\.?)$",raw.strip(),re.I) and i+1<len(lines) and re.fullmatch(r"(?:\+\s*[0-9]{1,5}|MAX|МАКС\.?)",lines[i+1][0].strip(),re.I):
            raw=raw+" "+lines[i+1][0];confidence=min(confidence,lines[i+1][1])
        if confidence < .80: continue
        match=re.fullmatch(r"(.+?)(?:\s*\+\s*([0-9]{1,5})|\s+(MAX|МАКС\.?))",raw.strip(),re.I)
        if match and any(c.isalpha() for c in match[1]):
            label=match[1].strip()
            if canonical_notification(label) in IGNORED_NOTIFICATIONS:continue
            result.append((name_key(label), raw, int(match[2]) if match[2] else None, bool(match[3]), confidence))
    return tuple(result)

SURVIVOR_STATES=frozenset(("free","injured","hooked","downed","carried","dead","escaped","sacrificed"))
TERMINAL_STATES=frozenset(("dead","escaped","sacrificed"))
STATE_INTERVALS=frozenset(("hooked","downed","carried","injured"))
STATE_TIMEOUT=3.
HEAL_CONFIRM_SECONDS=2.
MEND_CONFIRM_SECONDS=2.
# A single strong intermediate may be confirmed by a subsequent stable state.
# These sequences describe observed intermediate states, not invented ones.
STATE_BRIDGES={
    "downed": (frozenset(("free","injured")),frozenset(("carried","hooked"))),
    "carried": (frozenset(("free","injured","downed")),frozenset(("hooked","injured","free","downed"))),
    "hooked": (frozenset(("carried","downed")),frozenset(("injured","free","sacrificed"))),
    "injured": (frozenset(("hooked","carried","downed")),frozenset(("downed",))),
}
BLOCKED_ACTION_STATES=frozenset(("carried","hooked"))|TERMINAL_STATES
BLOCKED_CHASE_STATES=BLOCKED_ACTION_STATES|{"downed"}
MOBILE_STATES=frozenset(("free","injured"))
# Retain plausible skipped transitions, but do not label them as continuous.
SKIPPED_STATES=frozenset((("downed","hooked"),("hooked","downed"),("hooked","carried"),
    ("free","hooked"),("injured","hooked"),("free","sacrificed"),("injured","sacrificed"),
    ("downed","sacrificed"),("carried","sacrificed"),("hooked","escaped"),("carried","escaped")))
WEAK_STATE_CONFIDENCE=.80
WEAK_STATE_CONFIRM_SECONDS=.35

@dataclass(frozen=True)
class StateCandidate:
    state: str
    at: float
    confidence: float
    approximate: bool=False
    bridge: "StateCandidate | None"=None
    hits: int=1
    last_at: float | None=None

class Recorder:
    """Confirm coherent observations with shared boundaries, never invent unseen stages."""
    def __init__(self,managed=False,shared_portraits=False):
        self.managed=managed;self.shared_portraits=shared_portraits;self.portrait_sequence=0
        self.id=None; self.started=0.; self.last=0.; self.partial=True
        self.start_candidate=None; self.intro=None; self.awaiting_hud=False; self.ended_at=None; self.end_hits=0; self.end_seen=None
        self.stable=[None]*4; self.pending=[None]*4; self.intervals={}
        self.gen=None; self.gen_pending=None; self.gen_floor=None; self.gap=False
        self.names={}; self.name_pending={}; self.score_visible={}; self.events=[]; self.status="idle"
        self.started_at=None; self.last_frame=None; self.slot_seen=[None]*4;self.state_seen=[None]*4;self.state_since=[None]*4;self.state_unknown=[False]*4
        self.bot_seen=set();self.bot_pending=set();self.last_release={}
        self.portrait_tiles=[None]*4;self.portrait_tile_states=[None]*4
        self.flags={};self.flag_pending={};self.flag_seen={};self.chase_started={};self.endgame_seen=set();self.activities=[None]*4;self.activity_pending={};self.activity_started={};self.activity_seen={};self.terminal={};self.hook_counts=[0]*4;self.hook_pending={};self.hatch_pending=None;self.hatch_visible=False

    def ms(self,now):
        return max(0,round((now-self.started)*1000))

    def emit(self,kind,category,now,slot=None,**kwargs):
        if kind=="recovered" or kind.startswith("recover_dying"):return
        self.events.append(Event(kind,category,self.ms(now),slot,**kwargs))

    def begin(self,now,intro=None,match_id=None):
        if self.managed and not match_id:raise ValueError("Managed timeline requires a session ID")
        self.id=match_id or uuid.uuid4().hex; self.started=now; self.last=now; self.started_at=wall_time()
        self.partial=not bool(intro); self.status="recording"
        self.emit("start","match",now,payload={"partial":self.partial,"map":intro})

    def begin_from_intro(self,now,map_id):
        """A confirmed map banner starts the session before HUD appears."""
        if self.id or not map_id:return
        self.intro=(map_id,now)
        self.begin(now,map_id);self.awaiting_hud=True

    def close_interval(self,slot,now,complete=True,approximate=False,missing_intermediate=False):
        item=self.intervals.pop(slot,None)
        if item:
            state,start,confidence,known_start,start_approximate=item
            payload={"complete":complete and known_start}
            if approximate or start_approximate:payload["approximate"]=True
            if missing_intermediate:payload["missing_intermediate"]=True
            self.emit(state+"_interval","state",start,slot,duration_ms=max(0,self.ms(now)-self.ms(start)),
                      confidence=confidence,payload=payload)

    def expire_slot(self,slot):
        """Stop at the last confirmed observation; do not span a blind period."""
        last=self.state_seen[slot]
        if last is not None:self.close_interval(slot,last,False)
        if slot in self.chase_started:
            self.close_chase(slot,self.flag_seen.get(("chase",slot),last or self.last),False)
        if slot in self.activity_started:
            self.close_activity(slot,self.activity_seen.get(slot,last or self.last),False)
        for kind in ("chase","deep_wound"):
            key=(kind,slot)
            self.flags.pop(key,None);self.flag_pending.pop(key,None);self.flag_seen.pop(key,None)
        self.activity_pending.pop(slot,None);self.activity_seen.pop(slot,None)
        self.hook_pending.pop(slot,None);self.activities[slot]=None
        self.stable[slot]=self.terminal.get(slot);self.pending[slot]=None
        self.slot_seen[slot]=None;self.state_seen[slot]=None;self.state_since[slot]=None;self.state_unknown[slot]=False
        self.partial=True

    def stop_incompatible_actions(self,slot,state,at):
        """A confirmed incapacitating state is a common end boundary for activities."""
        if state in BLOCKED_CHASE_STATES:
            key=("chase",slot)
            if slot in self.chase_started:
                start,_=self.chase_started[slot]
                end=max(start,at)
                last=self.flag_seen.get(key,start)
                if end-last<STATE_TIMEOUT:
                    self.emit("chase_end","state",end,slot,confidence=.80,payload={"state_boundary":True})
                    self.close_chase(slot,end,True)
                else:self.close_chase(slot,max(start,last),False)
            self.flags[key]=False;self.flag_pending.pop(key,None);self.flag_seen[key]=at
            deep=("deep_wound",slot)
            self.flags.pop(deep,None);self.flag_pending.pop(deep,None);self.flag_seen.pop(deep,None)
        current=self.activities[slot]
        if state in BLOCKED_ACTION_STATES or (state=="downed" and current!="recover_dying") or (state!="downed" and current=="recover_dying") or (state=="free" and current in ("self_heal","mend_self")):
            if slot in self.activity_started:
                kind,start,_=self.activity_started[slot]
                end=max(start,at)
                last=self.activity_seen.get(slot,start)
                if end-last<STATE_TIMEOUT:
                    self.emit(kind+"_end","state",end,slot,confidence=.80,payload={"state_boundary":True})
                    self.close_activity(slot,end)
                else:self.close_activity(slot,max(start,last),False)
            self.activities[slot]=None if state=="downed" and current is None else "idle"
            self.activity_pending.pop(slot,None);self.activity_seen.pop(slot,None)

    def commit_state(self,slot,candidate,confidence,sequence=False,source="hud",*,confirmed_kind=None,continuous=True):
        state,at=candidate.state,candidate.at
        old=self.stable[slot]
        # A direct jump from the ground to a hook has an unobserved carrying
        # stage. Keep a common visual boundary, but do not claim its duration.
        missing=(old,state) in SKIPPED_STATES
        approximate=candidate.approximate or sequence or missing
        end=at if continuous else self.state_seen[slot] if self.state_seen[slot] is not None else at
        self.close_interval(slot,end,complete=not missing and continuous,approximate=approximate,missing_intermediate=missing)
        if missing or not continuous and old is not None:self.partial=True
        self.stable[slot]=state;self.state_seen[slot]=at;self.state_since[slot]=at
        self.hook_pending.pop(slot,None)
        self.stop_incompatible_actions(slot,state,at)
        if state=="free":
            # A healthy portrait cannot prove a separate mending action.
            key=("deep_wound",slot)
            self.flags[key]=False;self.flag_pending.pop(key,None);self.flag_seen[key]=at
        if state in TERMINAL_STATES:self.terminal[slot]=state
        kind=state
        if old=="hooked" and state in ("free","injured"):kind="unhook"
        elif old=="downed" and state in ("free","injured"):kind="recovered"
        elif old=="carried" and state in ("free","injured"):kind="released"
        elif old=="carried" and state=="downed":kind="dropped"
        elif old=="injured" and state=="free":kind="healed"
        if confirmed_kind is not None:kind=state if confirmed_kind=="observed" else confirmed_kind
        payload={"previous":old,"initial":old is None or not continuous}
        if approximate:payload["approximate"]=True
        if sequence:payload["sequence_confirmed"]=True
        if missing:payload["missing_intermediate"]=True
        duplicate=False
        if kind in ("unhook","recovered"):
            duplicate=self.release_duplicate(slot,kind,at)
            if not duplicate:self.last_release[slot]=(kind,at)
        elif state in ("hooked","downed") and old!=state:
            self.last_release.pop(slot,None)
        if (state!="free" or old is not None) and not duplicate and not (confirmed_kind=="observed" and old==state):self.emit(kind,"state",at,slot,confidence=confidence,payload=payload,source=source)
        if state in STATE_INTERVALS:self.intervals[slot]=(state,at,confidence,old is not None and continuous,approximate)

    def apply_portraits(self,result):
        """Apply the owner's confirmed states; no independent transition inference."""
        if not self.shared_portraits or self.status!="recording" or result.frame.sequence<=self.portrait_sequence:return
        now=result.frame.captured_at
        if now<self.started:return
        self.portrait_sequence=result.frame.sequence
        if result.coherent:self.last=max(self.last,now)
        changes={t.slot:t for t in result.transitions}
        for i,state in enumerate(result.states):
            t=changes.get(i)
            if t is not None:
                continuous=t.continuous and self.stable[i]==t.previous
                kind=t.kind
                self.commit_state(i,StateCandidate(t.state,max(self.started,t.at),t.strength,not continuous),
                                  t.strength,source="portrait_core",confirmed_kind=kind,continuous=continuous)
            elif state is not None and self.stable[i]!=state and result.anchored[i]:
                # Timeline enabled mid-match or after a local HUD gap:
                # synchronize the visible state without replaying an old event.
                self.commit_state(i,StateCandidate(state,now,result.readings[i].strength,True),
                                  result.readings[i].strength,source="portrait_core",confirmed_kind="observed",continuous=False)
            if result.anchored[i] and state==self.stable[i] and result.readings[i].state==state:
                self.state_seen[i]=self.slot_seen[i]=result.seen[i]
                self.state_unknown[i]=False
            elif not result.anchored[i]:
                self.state_unknown[i]=True
                if self.state_seen[i] is not None and now-self.state_seen[i]>=STATE_TIMEOUT:
                    self.close_interval(i,self.state_seen[i],False)

    def release_duplicate(self,slot,kind,at):
        previous=self.last_release.get(slot)
        return bool(previous and previous[0]==kind and abs(at-previous[1])<=4)

    def record_timer_release(self,slot,kind,at,seen,state,confidence):
        """Use timer evidence only when the timeline independently saw both states."""
        kind={"unhook":"unhook","revive":"recovered"}.get(kind)
        if (not kind or self.status!="recording" or not self.id or slot not in range(4)
                or slot in self.terminal or state not in ("free","injured")
                or not self.started<=at<=seen or seen-at>4 or self.release_duplicate(slot,kind,at)):
            return False
        prior="hooked" if kind=="unhook" else "downed"
        # The release may have spent time in another worker. It must not
        # cross a newer incapacitating transition or contradict a later
        # positive observation of the same hook/downed state.
        since=self.state_since[slot]
        if self.stable[slot] in BLOCKED_CHASE_STATES and (
                (since is not None and since>at) or
                ((self.state_seen[slot] or 0)>at)):
            return False
        candidate=self.pending[slot]
        if confidence<.85 or candidate is None or candidate.state!=state or candidate.confidence<.80 or abs(candidate.at-at)>2.:
            return False
        if self.stable[slot]==prior:
            self.commit_state(slot,StateCandidate(state,at,confidence),confidence,source="hook_timer")
            self.pending[slot]=None;self.slot_seen[slot]=seen;self.state_unknown[slot]=False
        else:
            # A separate timer must not invent a release without a confirmed
            # prior hook/downed state in this participant's timeline.
            return False
        return True

    def observe_state(self,o,slot,state,confirmed_terminal_count=0):
        if slot in self.terminal:return
        now=o.now;last=self.slot_seen[slot]
        # Duplicate snapshots cannot provide independent confirmation.
        if last is not None and now<=last:return
        confidence=o.confidence[slot]
        # A zero confidence is the legacy "not supplied" value used by
        # callers with already classified states. Real weak matches are not
        # allowed to replace a confirmed state or keep it alive.
        known=state in SURVIVOR_STATES and (confidence==0 or confidence>=.65)
        if last is not None and (now-last>STATE_TIMEOUT or (not known and now-last>=STATE_TIMEOUT)):
            self.expire_slot(slot)
        if not known:
            # A brief missed glyph does not erase positive evidence immediately.
            self.state_unknown[slot]=True
            if self.pending[slot] and (self.pending[slot].state in TERMINAL_STATES or self.pending[slot].state=="hooked" or (self.stable[slot] in ("hooked","injured") and self.pending[slot].state in MOBILE_STATES)):
                self.pending[slot]=None
            return
        self.slot_seen[slot]=now
        old=self.stable[slot]
        if state==old:
            self.pending[slot]=None;self.state_seen[slot]=now;self.state_unknown[slot]=False
            return
        candidate=self.pending[slot]
        if candidate is not None and now-(candidate.last_at if candidate.last_at is not None else candidate.at)>STATE_TIMEOUT:candidate=None
        if candidate is None or candidate.state!=state:
            bridge=None
            if candidate is not None and old is not None and candidate.confidence>=.90 and confidence>=.85:
                before,after=STATE_BRIDGES.get(candidate.state,((),()))
                preceding=candidate.bridge.state if candidate.bridge is not None else old
                # At most two single-frame stages may be retained; the whole
                # chain must span a short window. Never recursively extend it.
                bounded=candidate.bridge is None or (candidate.bridge.bridge is None and now-candidate.bridge.at<=STATE_TIMEOUT)
                # A single carry flash between mobile portraits is not
                # enough to assert a pickup/release. A preceding downed
                # state or an ensuing hook independently supports it.
                plausible=not (candidate.state=="carried" and preceding in MOBILE_STATES and state!="hooked")
                if preceding in before and state in after and now-candidate.at<=STATE_TIMEOUT and bounded and plausible:
                    bridge=candidate
            candidate=StateCandidate(state,now,confidence,self.state_unknown[slot],bridge,last_at=now)
            # Only the final, strongly identified sacrifice can be accepted
            # from one frame: the other three outcomes must already be
            # confirmed, not just guessed from this same image.
            terminal_now=(state=="sacrificed" and old=="hooked" and confidence>=.94
                          and confirmed_terminal_count==3 and all(o.states[i]==v for i,v in self.terminal.items()))
            self.pending[slot]=candidate
            if not terminal_now:return
        else:
            # Each candidate retains its earliest time and weakest evidence.
            candidate=replace(candidate,hits=candidate.hits+1,last_at=now,
                              confidence=min(candidate.confidence,confidence))
            self.pending[slot]=candidate
        threshold=.90 if state in TERMINAL_STATES else WEAK_STATE_CONFIDENCE
        if 0<candidate.confidence<threshold and (
                candidate.hits<3 or now-candidate.at<WEAK_STATE_CONFIRM_SECONDS):return
        # Healing only after continuous healthy evidence, regardless of
        # capture FPS. Backdate to the first agreeing frame. Injuries and
        # hook transitions remain fast.
        if old=="injured" and state=="free" and now-candidate.at<HEAL_CONFIRM_SECONDS:return
        if old=="free" and state=="injured" and min(candidate.confidence,confidence)<.90 and now-candidate.at<.40:return
        self.pending[slot]=None
        if candidate.bridge is not None and confidence>=.85:
            bridge=candidate.bridge
            if bridge.bridge is not None:
                first=bridge.bridge
                self.commit_state(slot,first,first.confidence,sequence=True)
            self.commit_state(slot,bridge,bridge.confidence,sequence=True)
        self.commit_state(slot,candidate,min(candidate.confidence,confidence))
        self.state_seen[slot]=now;self.state_unknown[slot]=False

    def close_chase(self,slot,now,complete):
        if slot in self.chase_started:
            start,known=self.chase_started.pop(slot)
            self.emit("chase_interval","state",start,slot,duration_ms=max(0,self.ms(now)-self.ms(start)),
                      confidence=.80,payload={"complete":complete and known})

    def observe_deep_wounds(self,o):
        for slot,value in enumerate(o.deep_wounds):
            key=("deep_wound",slot);old=self.flags.get(key)
            if self.stable[slot] in BLOCKED_CHASE_STATES:continue
            boundary=self.state_since[slot] if self.shared_portraits else self.slot_seen[slot]
            if (boundary is not None and o.now<boundary) or 0<o.confidence[slot]<.65:
                self.flag_pending.pop(key,None);continue
            if value is True and o.states[slot]!="injured":
                self.flag_pending.pop(key,None);continue
            if value is None or o.states[slot] not in ("free","injured"):
                self.flag_pending.pop(key,None)
                continue
            # Only an injured, visible portrait with a missing bar can
            # establish mending. Healthy misreads cannot end a deep wound.
            if value is False and (self.stable[slot]!="injured" or o.states[slot]!="injured"):
                self.flag_pending.pop(key,None)
                if old is None and self.stable[slot]=="free":self.flags[key]=False
                continue
            self.flag_seen[key]=o.now
            if value==old:self.flag_pending.pop(key,None);continue
            prev=self.flag_pending.get(key)
            count=prev[2]+1 if prev and prev[0]==value and 0<=o.now-prev[3]<=STATE_TIMEOUT else 1
            at=prev[1] if count>1 else o.now
            self.flag_pending[key]=(value,at,count,o.now)
            if count<2 or (value is True and self.stable[slot]!="injured") or (value is False and old is True and (count<3 or o.now-at<MEND_CONFIRM_SECONDS)):continue
            self.flags[key]=value;self.flag_pending.pop(key,None)
            if value or old is True:
                self.emit("deep_wound" if value else "deep_wound_end","state",at,slot,confidence=.85,payload={"initial":old is None})

    def flags_observe(self,o):
        if o.sampled_group("activity"):self.observe_deep_wounds(o)
        for kind,values in (("chase",o.chases),):
            if not o.sampled_group("activity" if kind=="deep_wound" else "chase"):continue
            for slot,value in enumerate(values):
                key=(kind,slot);old=self.flags.get(key)
                if self.stable[slot] in BLOCKED_CHASE_STATES:
                    continue
                if kind=="deep_wound" and value is True and (o.states[slot]!="injured" or self.stable[slot]!="injured"):
                    # No wound event from a yellow effect beside healthy HUD.
                    self.flag_pending.pop(key,None);continue
                if not self.mobile_evidence(o,slot):
                    # Keep an already running interval until the confirmed
                    # state boundary, but never start/end it on a conflicting
                    # or missing portrait.
                    self.flag_pending.pop(key,None)
                    if o.states[slot] is not None:continue
                    value=None
                if value is None:
                    self.flag_pending.pop(key,None)
                    last=self.flag_seen.get(key)
                    if last is not None and o.now-last>=3:
                        if kind=="chase":self.close_chase(slot,last,False)
                        self.flags.pop(key,None);self.flag_seen.pop(key,None)
                    continue
                self.flag_seen[key]=o.now
                if value==old:self.flag_pending.pop(key,None);continue
                prev=self.flag_pending.get(key)
                count=prev[2]+1 if prev and prev[0]==value and 0<=o.now-prev[3]<=STATE_TIMEOUT else 1
                at=prev[1] if count>1 else o.now
                self.flag_pending[key]=(value,at,count,o.now)
                # A missed animated frame must not terminate a chase or deep wound.
                if count<(2 if value or old is None else 3):continue
                self.flags[key]=value;self.flag_pending.pop(key,None)
                if value:
                    self.emit("chase_start" if kind=="chase" else kind,"state",at,slot,confidence=.80,payload={"initial":old is None})
                    if kind=="chase":self.chase_started[slot]=(at,old is False)
                elif old is True:
                    if kind=="chase" or o.states[slot] in ("free","injured"):
                        self.emit("chase_end" if kind=="chase" else "deep_wound_end","state",at,slot,confidence=.80)
                    if kind=="chase":self.close_chase(slot,at,True)
        for kind,value in (("exit_ready",o.exit_ready),("gate_open",o.collapse)):
            if not o.sampled_group("objectives"):continue
            if kind in self.endgame_seen:continue
            key=(kind,None)
            if value is not True:
                self.flag_pending.pop(key,None)
                if value is False:self.flags[key]=False
                continue
            prev=self.flag_pending.get(key)
            if prev and 0<=o.now-prev[1]<=3:
                self.endgame_seen.add(kind);self.flag_pending.pop(key,None)
                self.emit(kind,"global",prev[1],source="hud",confidence=.85,payload={"initial":self.flags.get(key) is not False})
            else:self.flag_pending[key]=(True,o.now,1)

    def close_activity(self,slot,now,complete=True):
        start=self.activity_started.pop(slot,None)
        if start:
            kind,at,known=start
            self.emit(kind+"_interval","state",at,slot,duration_ms=max(0,self.ms(now)-self.ms(at)),
                      confidence=.80,payload={"complete":complete and known})

    def mobile_evidence(self,o,slot):
        boundary=self.state_since[slot] if self.shared_portraits else self.slot_seen[slot]
        if (self.stable[slot] not in MOBILE_STATES or o.states[slot] not in MOBILE_STATES
                or 0<o.confidence[slot]<.65
                or (boundary is not None and o.now<boundary)):
            return False
        pending=self.pending[slot]
        return not (pending and pending.bridge and pending.bridge.state in BLOCKED_CHASE_STATES)

    def survivor_observe(self,o):
        for slot,value in enumerate(o.activities if o.sampled_group("activity") else ()):
            state=self.stable[slot]
            if state in BLOCKED_CHASE_STATES:continue
            if not self.mobile_evidence(o,slot):
                self.activity_pending.pop(slot,None)
                if o.states[slot] is not None:continue
                value=None
            if value=="recover_dying":value="idle"
            if value in ("self_heal","mend_self") and o.states[slot]!="injured":
                # A healthy survivor cannot heal/mend themselves. A
                # lingering icon is not evidence of a new treatment.
                self.activity_pending.pop(slot,None);continue
            if value=="repair" and (self.gen_floor==0 or "gate_open" in self.endgame_seen):
                value="idle"
            if value not in ("repair","self_heal","heal_other","mend_self","bless_totem","cleanse_totem","killer_interaction","open_exit","invocation","open_chest","idle"):
                self.activity_pending.pop(slot,None)
                last=self.activity_seen.get(slot)
                if last is not None and o.now-last>=2:
                    self.close_activity(slot,last,False);self.activities[slot]=None;self.activity_seen.pop(slot,None)
                continue
            self.activity_seen[slot]=o.now
            if value==self.activities[slot]:
                self.activity_pending.pop(slot,None);continue
            prev=self.activity_pending.get(slot)
            if not prev or prev[0]!=value or not 0<=o.now-prev[1]<=STATE_TIMEOUT:
                self.activity_pending[slot]=(value,o.now);continue
            self.activity_pending.pop(slot,None)
            old=self.activities[slot];self.activities[slot]=value
            if old not in (None,"idle"):
                self.emit(old+"_end","state",prev[1],slot,confidence=.80)
                self.close_activity(slot,prev[1])
            if value!="idle":
                self.emit(value+"_start","state",prev[1],slot,confidence=.80,payload={"initial":old is None})
                self.activity_started[slot]=(value,prev[1],old is not None)
        for slot,value in enumerate(o.hook_counts if o.sampled_group("hooks") else ()):
            if self.stable[slot]!="hooked" or o.states[slot]!="hooked" or value not in (1,2) or value<=self.hook_counts[slot]:
                self.hook_pending.pop(slot,None);continue
            prev=self.hook_pending.get(slot)
            if not prev or prev[0]!=value or not 0<=o.now-prev[1]<=STATE_TIMEOUT:
                self.hook_pending[slot]=(value,o.now);continue
            self.hook_counts[slot]=value;self.hook_pending.pop(slot,None)
            self.emit("hook_stage","state",prev[1],slot,confidence=.85,payload={"stage":value})
        if not o.sampled_group("objectives"):return
        if o.hatch_open is True and not self.hatch_visible and "hatch_closed" not in self.endgame_seen:
            if self.hatch_pending and self.hatch_pending[0] and 0<=o.now-self.hatch_pending[1]<=3:
                self.hatch_visible=True
                if "hatch_open" not in self.endgame_seen:
                    self.endgame_seen.add("hatch_open")
                    self.emit("hatch_open","global",self.hatch_pending[1],confidence=.85)
                self.hatch_pending=None
            else:self.hatch_pending=(True,o.now)
        elif self.hatch_visible and o.hatch_open is False and o.collapse is True:
            if self.hatch_pending and not self.hatch_pending[0] and 0<=o.now-self.hatch_pending[1]<=3:
                self.hatch_visible=False;self.endgame_seen.add("hatch_closed")
                self.emit("hatch_closed","global",self.hatch_pending[1],confidence=.85)
                self.hatch_pending=None
            else:self.hatch_pending=(False,o.now)
        else:self.hatch_pending=None

    def lose(self,now):
        if not self.id or self.status!="recording" or self.gap:return
        self.partial=True;self.gap=True
        for slot in range(4):self.expire_slot(slot)
        self.emit("gap","match",self.last,payload={"reason":"HUD unavailable"})
        if self.gen is not None:self.gen_floor=self.gen
        self.gen=None;self.gen_pending=None;self.score_visible={};self.bot_pending.clear()
        for slot in list(self.chase_started):self.close_chase(slot,self.last,False)
        for slot in list(self.activity_started):self.close_activity(slot,self.last,False)
        self.flags.clear();self.flag_pending.clear();self.flag_seen.clear();self.activity_pending.clear();self.activity_seen.clear();self.activities=[None]*4;self.hook_pending.clear();self.hatch_pending=None;self.hatch_visible=False

    def finish(self,now,confirmed=False):
        if not self.id or self.status!="recording":return
        for slot in list(self.intervals):self.close_interval(slot,self.state_seen[slot] if self.state_seen[slot] is not None else self.last,False)
        for slot in list(self.chase_started):self.close_chase(slot,self.flag_seen.get(("chase",slot),self.last),False)
        for slot in list(self.activity_started):self.close_activity(slot,self.activity_seen.get(slot,self.last),False)
        self.partial=self.partial or not confirmed or self.gap or self.awaiting_hud
        self.emit("end" if confirmed else "interrupted","match",self.last)
        self.ended_at=now
        self.status="finished" if confirmed else "interrupted"

    def observe_names(self,o,slots=None):
        for i,nick in enumerate(o.names):
            if nick and (slots is None or i in slots):
                prev=self.names.get(str(i))
                if prev is None:self.names[str(i)]=nick
                elif prev and name_key(prev)!=name_key(nick):
                    if self.name_pending.get(i)==name_key(nick):self.names[str(i)]=""  # confirmed ambiguity, never remap
                    else:self.name_pending[i]=name_key(nick)
                else:self.name_pending.pop(i,None)
        if o.bot_slots is not None:
            visible=set(o.bot_slots)
            for slot in visible & self.bot_pending - self.bot_seen:
                # Internal takeover boundary: do not expose as a journal
                # action. Player attribution still needs this marker.
                self.emit("bot_present","state",o.now,slot,source="nickname_badge",confidence=.88)
                self.bot_seen.add(slot)
            self.bot_pending=visible if slots is None else (self.bot_pending-slots)|visible

    def accepts_counter(self,n):
        # A HUD gap resets the display, not the progress of the match.
        limit=self.gen if self.gen is not None else self.gen_floor
        return isinstance(n,int) and not isinstance(n,bool) and 0<=n<=5 and (limit is None or n<=limit)

    def confirm_counter(self,n,at):
        if not self.accepts_counter(n):return False
        previous=self.gen if self.gen is not None else self.gen_floor
        if previous is not None and n<previous:
            uncertain={"approximate":True,"after_gap":True} if self.gen is None else {}
            self.emit("generator","global",at,payload={"remaining":n,"count":previous-n,**uncertain},source="counter",confidence=.85)
            if n==0:self.emit("generators_complete","global",at,source="counter",confidence=.85,payload=uncertain)
        if self.gen is None or n<self.gen:self.gen=n
        self.gen_floor=self.gen
        return True

    def observe_counter(self,o):
        n=0 if o.exit_ready is True and o.hatch_open is not True and "hatch_open" not in self.endgame_seen and o.collapse is False else o.generators
        if not o.sampled_group("objectives"):pass
        elif self.accepts_counter(n):
            if n==self.gen:self.gen_pending=None
            elif self.gen_pending and self.gen_pending[0]==n and o.now-self.gen_pending[1]<=3:
                _,at=self.gen_pending
                self.confirm_counter(n,at)
                self.gen_pending=None
            else:self.gen_pending=(n,o.now)
        elif n is not None or (self.gen_pending and o.now-self.gen_pending[1]>3):self.gen_pending=None

    def observe_scores(self,o):
        if o.scores is not None:
            current={}
            for key,raw,points,maxed,confidence in o.scores:
                canonical=canonical_notification(key)
                if canonical in IGNORED_NOTIFICATIONS:continue
                # The OCR API has discarded coordinates. Identical text in
                # one frame cannot prove two separate visual notifications.
                # Remove whitespace for identity only; retain original text.
                token=("".join(canonical.split()),points,maxed)
                if token not in current or confidence>current[token][-1]:
                    current[token]=(key,raw,points,maxed,confidence)
            for token,(key,raw,points,maxed,confidence) in current.items():
                if token not in self.score_visible:
                    self.emit("score","score",o.now,source="notification",confidence=confidence,
                              raw_text=raw,payload={**notification_details(key),"points":points,"max":maxed})
                self.score_visible[token]=0
            for identity in list(self.score_visible):
                if identity not in current:
                    self.score_visible[identity]+=1
                    if self.score_visible[identity]>=2:del self.score_visible[identity]

    def observe(self,o):
        if self.status in ("finished","interrupted"):return
        if self.last_frame is not None and o.now<self.last_frame:return
        if o.end is True:
            if self.managed:return
            # Async text can arrive for the same snapshot as the fast HUD.
            # It is independent evidence, but repeated reads of it are not.
            if self.end_seen is not None and o.now<=self.end_seen:return
            if self.end_seen is None or o.now-self.end_seen>6:self.end_hits=0
            self.end_hits+=1;self.end_seen=o.now
            if self.end_hits>=2:self.finish(o.now,True)
            return
        # Missing OCR is not a negative observation. Periodic end checks
        # can be separated by several unsampled HUD frames.
        if o.end is False or (self.end_seen is not None and o.now-self.end_seen>6):
            self.end_hits=0;self.end_seen=None
        if self.last_frame is not None and o.now==self.last_frame:return
        self.last_frame=o.now
        if o.intro:self.intro=(o.intro,o.now)
        if not o.valid:
            self.start_candidate=None
            if self.id and not self.awaiting_hud and o.now-self.last>=3:self.lose(o.now)
            return
        if not self.id:
            if self.managed:return
            if all(s in ("escaped","sacrificed","dead") for s in o.states):return
            if self.start_candidate is None:self.start_candidate=o.now;return
            if o.now-self.start_candidate>10:self.start_candidate=o.now;return
            intro=self.intro[0] if self.intro and o.now-self.intro[1]<15 else None
            self.begin(self.start_candidate,intro)
        if not self.awaiting_hud and o.now-self.last>STATE_TIMEOUT:self.lose(o.now)
        self.awaiting_hud=False
        if self.gap:
            self.emit("resume","match",o.now);self.gap=False
        self.last=max(self.last,o.now) if self.shared_portraits else o.now
        if o.sampled_group("activity"):
            # Adjacent power markers / yellow scenery are not primary health evidence.
            o=replace(o,deep_wounds=tuple(False if s=="free" else w for s,w in zip(o.states,o.deep_wounds)))
        if (o.sampled_group("objectives") and o.exit_ready is True and o.collapse is False
                and o.hatch_open is not True and isinstance(o.generators,int) and o.generators>0):
            # A positive digit and normal powered exits contradict each
            # other. Neither may establish a generator or exit transition.
            o=replace(o,generators=None,exit_ready=None)
            self.gen_pending=None
        self.observe_names(o)
        confirmed_terminal_count=len(self.terminal)
        if not self.shared_portraits:
            for i,state in enumerate(o.states):self.observe_state(o,i,state,confirmed_terminal_count)
        for i,(tile,state) in enumerate(zip(o.portrait_tiles,o.states)):
            if tile and state==self.stable[i] and state in ("free","injured") and (
                    self.portrait_tiles[i] is None or (state=="free" and self.portrait_tile_states[i]=="injured")):
                self.portrait_tiles[i]=tile;self.portrait_tile_states[i]=state
        self.flags_observe(o)
        self.survivor_observe(o)
        self.observe_counter(o)
        self.observe_scores(o)
        if len(self.terminal)==4 and not self.managed:self.finish(o.now,True)

class TimelineStore:
    def __init__(self,path):
        self.path=path
        with self.connect() as db:db.executescript(SCHEMA)

    def connect(self):
        from dbd_tracker.storage.database import write
        return write(self.path)

    def read(self):
        from dbd_tracker.storage.database import read
        return read(self.path)

    def recover(self):
        with self.connect() as db:
            db.execute("UPDATE timeline_sessions SET partial=1,status='interrupted' WHERE status='recording'")

    def flush(self,r):
        if not r.id:return
        batch=list(r.events)
        with self.connect() as db:
            db.execute("""INSERT INTO timeline_sessions(id,started_at,duration_ms,status,partial,names)
                VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                duration_ms=excluded.duration_ms,status=excluded.status,partial=excluded.partial,names=excluded.names""",
                (r.id,r.started_at,r.ms(r.last),r.status,int(r.partial),json.dumps(r.names,ensure_ascii=False)))
            db.executemany("""INSERT INTO timeline_events(session_id,participant_id,type,category,timestamp_ms,
                detected_at,duration_ms,source,confidence,payload,raw_text) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                [(r.id,e.participant_id,e.type,e.category,e.timestamp_ms,e.detected_at,e.duration_ms,
                  e.source,e.confidence,json.dumps(e.payload,ensure_ascii=False),e.raw_text) for e in batch])
        del r.events[:len(batch)]

    @staticmethod
    def link(db,session_id,match_id,rows):
        if not session_id:return
        saved=db.execute("SELECT names FROM timeline_sessions WHERE id=? AND match_id IS NULL AND status<>'recording'",(session_id,)).fetchone()
        if not saved:return
        names=json.loads(saved[0]); mapping={}
        for slot,nick in names.items():
            if not nick:continue
            matches=[r for r in rows if r.role=="survivor" and r.status in ("player","self") and name_key(r.nickname)==name_key(nick)]
            if len(matches)==1 and sum(name_key(v)==name_key(nick) for v in names.values())==1:
                mapping[slot]={"slot":matches[0].slot,"nickname":matches[0].nickname,"character":matches[0].character}
            elif not matches:
                # Anonymous HUDs carry the public character label. Do not infer
                # an identity or match ambiguous duplicate characters.
                anon=[r for r in rows if r.role=="survivor" and r.status=="anonymous" and name_key(r.character)==name_key(nick)]
                if len(anon)==1 and sum(name_key(v)==name_key(nick) for v in names.values())==1:
                    mapping[slot]={"slot":anon[0].slot,"nickname":"","character":anon[0].character}
        nonempty=sum(bool(v) for v in names.values())
        # The session was explicitly reserved for this scoreboard by F9.
        # OCR disagreement must not erase the entire chronology. Keep only
        # uniquely verified identities, leaving other HUD slots unnamed.
        db.execute("""UPDATE timeline_sessions SET match_id=?,participants=?,names='{}',
                   partial=CASE WHEN ? THEN 1 ELSE partial END
                   WHERE id=? AND NOT EXISTS(SELECT 1 FROM timeline_sessions WHERE match_id=?)""",
                   (match_id,json.dumps(mapping,ensure_ascii=False),int(nonempty>len(mapping)),session_id,match_id))

    def live(self,session_id):
        if not session_id:return None
        with self.read() as db:
            row=db.execute("SELECT duration_ms,status,partial,names,participants FROM timeline_sessions WHERE id=?",(session_id,)).fetchone()
            if not row:return None
            duration,status,partial,names,participants=row
            names=json.loads(names)
            for slot,participant in json.loads(participants).items():
                names[slot]=participant.get("nickname") or participant.get("character","")
            events=[dict(id=e[0],participant_id=e[1],type=e[2],timestamp_ms=e[3],confidence=e[4],
                         payload=json.loads(e[5]),raw_text=e[6],source=e[7],detected_at=e[8],duration_ms=e[9])
                    for e in db.execute("""SELECT id,participant_id,type,timestamp_ms,confidence,payload,
                         raw_text,source,detected_at,duration_ms FROM timeline_events
                         WHERE session_id=? ORDER BY timestamp_ms DESC,id DESC LIMIT 500""",(session_id,))]
            feedback=[dict(event_id=e[0],timestamp_ms=e[1],verdict=e[2],note=e[3])
                      for e in db.execute("SELECT event_id,timestamp_ms,verdict,note FROM timeline_feedback WHERE session_id=? ORDER BY id",(session_id,))]
            return dict(duration_ms=duration,status=status,partial=bool(partial),names=names,events=[e for e in events if not ignored_event(e)],feedback=feedback)

    def add_feedback(self,session_id,timestamp_ms,verdict,note,event_id=None):
        if verdict not in ("correct","incorrect","missing"):raise ValueError("Invalid feedback")
        with self.connect() as db:
            if event_id is not None:
                row=db.execute("SELECT timestamp_ms FROM timeline_events WHERE id=? AND session_id=?",(event_id,session_id)).fetchone()
                if not row:raise ValueError("Event is not in this session")
                timestamp_ms=row[0]
            db.execute("INSERT INTO timeline_feedback(session_id,event_id,timestamp_ms,verdict,note) VALUES(?,?,?,?,?)",
                       (session_id,event_id,max(0,int(timestamp_ms)),verdict,note.strip()[:2000]))

    def session_id_for_match(self,match_id):
        with self.read() as db:
            row=db.execute("SELECT id FROM timeline_sessions WHERE match_id=?",(match_id,)).fetchone()
            return row[0] if row else None

    def load(self,match_id):
        with self.read() as db:
            row=db.execute("SELECT id,duration_ms,status,partial,participants FROM timeline_sessions WHERE match_id=?",(match_id,)).fetchone()
            if not row:return None
            sid,duration,status,partial,participants=row
            events=[dict(id=e[0],participant_id=e[1],type=e[2],category=e[3],timestamp_ms=e[4],
                         duration_ms=e[5],confidence=e[6],payload=json.loads(e[7]),raw_text=e[8])
                    for e in db.execute("""SELECT id,participant_id,type,category,timestamp_ms,duration_ms,
                    confidence,payload,raw_text FROM timeline_events WHERE session_id=? ORDER BY timestamp_ms,id""",(sid,))]
            return dict(duration_ms=duration,status=status,partial=bool(partial),participants=json.loads(participants),events=[e for e in events if not ignored_event(e)])

def metrics(data):
    """Confirmed aggregate values only. A missing event is not a measured zero."""
    events=[e for e in data["events"] if not ignored_event(e)]
    totals={}
    for event in events:
        if event["duration_ms"] is not None and event["payload"].get("complete"):
            kind=event["type"]
            totals[kind]=totals.get(kind,0)+event["duration_ms"]
    generators=[e for e in events if e["type"]=="generator"]
    score_counts={};group_counts={}
    for event in events:
        group=event_group(event);group_counts[group]=group_counts.get(group,0)+1
        if event["type"]=="score":
            semantic=notification_details(event["payload"].get("event","")).get("semantic")
            if semantic:score_counts[semantic]=score_counts.get(semantic,0)+1
    return {"observed_ms":data["duration_ms"],"partial":data["partial"],
            "generators_observed":sum(e["payload"]["count"] for e in generators),
            "confirmed_interval_ms":totals,
            "score_notifications":sum(e["type"]=="score" for e in events),"recognized_score_events":score_counts,"event_groups":group_counts}
