"""Local observation-only match timeline. No game process or memory access."""
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
import json
import re
import sqlite3
import time
import unicodedata
import uuid
from timeline_catalog import canonical_notification, notification_details, event_group, IGNORED_NOTIFICATIONS, ignored_event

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
    end: bool = False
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

class Recorder:
    """Independent confirmed observations. Unseen intervals are never backfilled."""
    def __init__(self):
        self.id=None; self.started=0.; self.last=0.; self.partial=True
        self.start_candidate=None; self.intro=None; self.end_hits=0
        self.stable=[None]*4; self.pending=[None]*4; self.intervals={}
        self.gen=None; self.gen_pending=None; self.gap=False
        self.names={}; self.name_pending={}; self.score_visible={}; self.events=[]; self.status="idle"
        self.started_at=None; self.slot_seen=[None]*4
        self.bot_seen=set();self.bot_pending=set()
        self.flags={};self.flag_pending={};self.flag_seen={};self.chase_started={};self.endgame_seen=set();self.activities=[None]*4;self.activity_pending={};self.activity_started={};self.activity_seen={};self.terminal={};self.hook_counts=[0]*4;self.hook_pending={};self.hatch_pending=None;self.hatch_visible=False

    def ms(self,now):
        return max(0,round((now-self.started)*1000))

    def emit(self,kind,category,now,slot=None,**kwargs):
        self.events.append(Event(kind,category,self.ms(now),slot,**kwargs))

    def begin(self,now,intro=None):
        self.id=uuid.uuid4().hex; self.started=now; self.last=now; self.started_at=wall_time()
        self.partial=not bool(intro); self.status="recording"
        self.emit("start","match",now,payload={"partial":self.partial,"map":intro})

    def close_interval(self,slot,now,complete=True):
        item=self.intervals.pop(slot,None)
        if item:
            state,start,confidence,known_start=item
            self.emit(state+"_interval","state",start,slot,duration_ms=max(0,self.ms(now)-self.ms(start)),
                      confidence=confidence,payload={"complete":complete and known_start})

    def close_chase(self,slot,now,complete):
        if slot in self.chase_started:
            start,known=self.chase_started.pop(slot)
            self.emit("chase_interval","state",start,slot,duration_ms=max(0,self.ms(now)-self.ms(start)),
                      confidence=.80,payload={"complete":complete and known})

    def flags_observe(self,o):
        for kind,values in (("deep_wound",o.deep_wounds),("chase",o.chases)):
            for slot,value in enumerate(values):
                key=(kind,slot);old=self.flags.get(key)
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
                count=prev[2]+1 if prev and prev[0]==value else 1
                at=prev[1] if count>1 else o.now
                self.flag_pending[key]=(value,at,count)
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
            if kind in self.endgame_seen:continue
            key=(kind,None)
            if value is not True:
                self.flag_pending.pop(key,None)
                if value is False:self.flags[key]=False
                continue
            prev=self.flag_pending.get(key)
            if prev:
                self.endgame_seen.add(kind);self.flag_pending.pop(key,None)
                self.emit(kind,"global",prev[1],source="hud",confidence=.85,payload={"initial":self.flags.get(key) is not False})
            else:self.flag_pending[key]=(True,o.now,1)

    def close_activity(self,slot,now,complete=True):
        start=self.activity_started.pop(slot,None)
        if start:
            kind,at,known=start
            self.emit(kind+"_interval","state",at,slot,duration_ms=max(0,self.ms(now)-self.ms(at)),
                      confidence=.80,payload={"complete":complete and known})

    def survivor_observe(self,o):
        for slot,value in enumerate(o.activities):
            if value not in ("repair","self_heal","heal_other","mend_self","bless_totem","cleanse_totem","killer_interaction","open_exit","recover_dying","invocation","open_chest","idle"):
                self.activity_pending.pop(slot,None)
                last=self.activity_seen.get(slot)
                if last is not None and o.now-last>=2:
                    self.close_activity(slot,last,False);self.activities[slot]=None;self.activity_seen.pop(slot,None)
                continue
            self.activity_seen[slot]=o.now
            if value==self.activities[slot]:
                self.activity_pending.pop(slot,None);continue
            prev=self.activity_pending.get(slot)
            if not prev or prev[0]!=value:
                self.activity_pending[slot]=(value,o.now);continue
            self.activity_pending.pop(slot,None)
            old=self.activities[slot];self.activities[slot]=value
            if old not in (None,"idle"):
                self.emit(old+"_end","state",prev[1],slot,confidence=.80)
                self.close_activity(slot,prev[1])
            if value!="idle":
                self.emit(value+"_start","state",prev[1],slot,confidence=.80,payload={"initial":old is None})
                self.activity_started[slot]=(value,prev[1],old is not None)
        for slot,value in enumerate(o.hook_counts):
            if self.stable[slot]!="hooked" or value not in (1,2) or value<=self.hook_counts[slot]:
                self.hook_pending.pop(slot,None);continue
            prev=self.hook_pending.get(slot)
            if not prev or prev[0]!=value:
                self.hook_pending[slot]=(value,o.now);continue
            self.hook_counts[slot]=value;self.hook_pending.pop(slot,None)
            self.emit("hook_stage","state",prev[1],slot,confidence=.85,payload={"stage":value})
        if o.hatch_open is True and not self.hatch_visible and "hatch_closed" not in self.endgame_seen:
            if self.hatch_pending and self.hatch_pending[0]:
                self.hatch_visible=True;self.endgame_seen.add("hatch_open")
                self.emit("hatch_open","global",self.hatch_pending[1],confidence=.85)
                self.hatch_pending=None
            else:self.hatch_pending=(True,o.now)
        elif self.hatch_visible and o.hatch_open is False and o.collapse is True:
            if self.hatch_pending and not self.hatch_pending[0]:
                self.hatch_visible=False;self.endgame_seen.add("hatch_closed")
                self.emit("hatch_closed","global",self.hatch_pending[1],confidence=.85)
                self.hatch_pending=None
            else:self.hatch_pending=(False,o.now)
        else:self.hatch_pending=None

    def lose(self,now):
        if not self.id or self.status!="recording" or self.gap:return
        self.partial=True;self.gap=True
        for slot in list(self.intervals):self.close_interval(slot,self.last,False)
        self.emit("gap","match",self.last,payload={"reason":"HUD unavailable"})
        self.stable=[self.terminal.get(i) for i in range(4)];self.pending=[None]*4;self.slot_seen=[None]*4
        self.gen=None;self.gen_pending=None;self.score_visible={};self.bot_pending.clear()
        for slot in list(self.chase_started):self.close_chase(slot,self.last,False)
        for slot in list(self.activity_started):self.close_activity(slot,self.last,False)
        self.flags.clear();self.flag_pending.clear();self.flag_seen.clear();self.activity_pending.clear();self.activity_seen.clear();self.activities=[None]*4;self.hook_pending.clear();self.hatch_pending=None;self.hatch_visible=False

    def finish(self,now,confirmed=False):
        if not self.id or self.status!="recording":return
        for slot in list(self.intervals):self.close_interval(slot,self.last,False)
        for slot in list(self.chase_started):self.close_chase(slot,self.last,False)
        for slot in list(self.activity_started):self.close_activity(slot,self.last,False)
        self.partial=self.partial or not confirmed or self.gap
        self.emit("end" if confirmed else "interrupted","match",self.last)
        self.status="finished" if confirmed else "interrupted"

    def observe(self,o):
        if self.status in ("finished","interrupted"):return
        if o.intro:self.intro=(o.intro,o.now)
        if o.end:
            self.end_hits+=1
            if self.end_hits>=2:self.finish(o.now,True)
            return
        self.end_hits=0
        if not o.valid:
            self.start_candidate=None
            if self.id and o.now-self.last>=3:self.lose(o.now)
            return
        if not self.id:
            if all(s in ("escaped","sacrificed","dead") for s in o.states):return
            if self.start_candidate is None:self.start_candidate=o.now;return
            if o.now-self.start_candidate>5:self.start_candidate=o.now;return
            intro=self.intro[0] if self.intro and o.now-self.intro[1]<15 else None
            self.begin(self.start_candidate,intro)
        if self.gap:
            self.emit("resume","match",o.now);self.gap=False
        self.last=o.now
        for i,nick in enumerate(o.names):
            if nick:
                prev=self.names.get(str(i))
                if prev is None:self.names[str(i)]=nick
                elif prev and name_key(prev)!=name_key(nick):
                    if self.name_pending.get(i)==name_key(nick):self.names[str(i)]=""  # confirmed ambiguity, never remap
                    else:self.name_pending[i]=name_key(nick)
                else:self.name_pending.pop(i,None)
        if o.bot_slots is not None:
            visible=set(o.bot_slots)
            for slot in visible & self.bot_pending - self.bot_seen:
                self.emit("bot_present","state",o.now,slot,source="nickname_badge",confidence=.88)
                self.bot_seen.add(slot)
            self.bot_pending=visible
        for i,state in enumerate(o.states):
            if i in self.terminal:continue # Outcomes are irreversible within the observed match.
            if state not in ("free","injured","hooked","downed","carried","dead","escaped","sacrificed"):
                self.pending[i]=None
                if self.slot_seen[i] is not None and o.now-self.slot_seen[i]>=3:
                    self.close_interval(i,self.slot_seen[i],False);self.stable[i]=None;self.slot_seen[i]=None;self.partial=True
                continue
            self.slot_seen[i]=o.now
            if state==self.stable[i]:
                self.pending[i]=None;continue
            candidate=self.pending[i]
            if not candidate or candidate[0]!=state:
                # A final HUD frame can disappear immediately. Accept only a very
                # strong new terminal glyph after a previously confirmed state.
                if state in ("escaped","sacrificed","dead") and self.stable[i] is not None and o.confidence[i]>=.94 and sum(v in ("escaped","sacrificed","dead") for v in o.states)>=3:
                    candidate=(state,o.now)
                else:
                    self.pending[i]=(state,o.now);continue
            _,at=candidate;self.pending[i]=None
            old=self.stable[i];self.stable[i]=state
            if state in ("escaped","sacrificed","dead"):
                self.terminal[i]=state;self.close_activity(i,at,False);self.activities[i]="idle"
            # A missing intermediate is not a reason to fabricate it.
            self.close_interval(i,at)
            kind=state
            if old=="hooked" and state in ("free","injured"):kind="unhook"
            elif old=="downed" and state in ("free","injured"):kind="recovered"
            elif old=="carried" and state in ("free","injured"):kind="released"
            elif old=="injured" and state=="free":kind="healed"
            if state!="free" or old is not None:
                self.emit(kind,"state",at,i,confidence=o.confidence[i],payload={"previous":old,"initial":old is None})
            if state in ("hooked","downed","carried","injured"):
                self.intervals[i]=(state,at,o.confidence[i],old is not None)
        self.flags_observe(o)
        self.survivor_observe(o)
        n=0 if o.exit_ready is True and o.hatch_open is not True and "hatch_open" not in self.endgame_seen and o.collapse is not True else o.generators
        if isinstance(n,int) and 0<=n<=5:
            if n==self.gen:self.gen_pending=None
            elif self.gen_pending and self.gen_pending[0]==n and o.now-self.gen_pending[1]<=3:
                _,at=self.gen_pending
                if self.gen is not None and n<self.gen:
                    self.emit("generator","global",at,payload={"remaining":n,"count":self.gen-n},source="counter",confidence=.85)
                    if n==0:self.emit("generators_complete","global",at,source="counter",confidence=.85)
                if self.gen is None or n<self.gen:self.gen=n
                self.gen_pending=None
            else:self.gen_pending=(n,o.now)
        elif self.gen_pending and o.now-self.gen_pending[1]>3:self.gen_pending=None
        if o.scores is not None:
            current={}
            # Occurrence index preserves simultaneous identical messages.
            for key,raw,points,maxed,confidence in o.scores:
                if canonical_notification(key) in IGNORED_NOTIFICATIONS:continue
                token=(canonical_notification(key),points,maxed)
                index=current.get(token,0);current[token]=index+1
                identity=(*token,index)
                if identity not in self.score_visible:
                    self.emit("score","score",o.now,source="notification",confidence=confidence,
                              raw_text=raw,payload={**notification_details(key),"points":points,"max":maxed})
                self.score_visible[identity]=0
            for identity in list(self.score_visible):
                if identity[-1]>=current.get(identity[:-1],0):
                    self.score_visible[identity]+=1
                    if self.score_visible[identity]>=2:del self.score_visible[identity]
        if len(self.terminal)==4:self.finish(o.now,True)

class TimelineStore:
    def __init__(self,path):
        self.path=path
        with self.connect() as db:db.executescript(SCHEMA)

    def connect(self):
        # contextlib.closing is required on Windows; sqlite context manager alone
        # does not close the file handle.
        from contextlib import contextmanager
        @contextmanager
        def connection():
            with closing(sqlite3.connect(self.path)) as db,db:
                db.execute("PRAGMA foreign_keys=ON")
                yield db
        return connection()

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
        if nonempty>=2 and not mapping:return
        db.execute("UPDATE timeline_sessions SET match_id=?,participants=?,names='{}' WHERE id=?",
                   (match_id,json.dumps(mapping,ensure_ascii=False),session_id))

    def live(self,session_id):
        if not session_id:return None
        with self.connect() as db:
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
                         WHERE session_id=? ORDER BY id DESC LIMIT 500""",(session_id,))]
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

    def load(self,match_id):
        with self.connect() as db:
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
