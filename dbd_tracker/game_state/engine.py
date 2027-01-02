"""Single writer on the GUI thread, immutable snapshots for all consumers."""
from collections import deque
from dataclasses import replace
import threading
import time
import math
from dbd_tracker.game_state import events as E
from dbd_tracker.game_state.event_bus import EventBus
from dbd_tracker.game_state.models import Snapshot, GamePhase as P, CaptureHealth as C, PlayerRole
from dbd_tracker.game_state.machine import ACTIVE, IDLE, decision, allows
from dbd_tracker.game_state.observations import Kind
from dbd_tracker.game_state.session import new_session, contains
from dbd_tracker.game_state.validation import validate
from dbd_tracker.game_state.portraits import PortraitValidator

class GameStateEngine:
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self._owner=threading.get_ident()
        self._snapshot=Snapshot();self._sessions=()
        self._pending=None;self._hits=0;self._phase_seq=0;self._last_idle_frame=None
        self._seen=deque(maxlen=512);self._map_pending={}
        self._map_orphans=deque(maxlen=24)
        self._journal=deque(maxlen=100);self.bus=EventBus();self._dispatch=False
        self._portraits=PortraitValidator()
        self._portrait_stats={"accepted":0,"coherent":0,"unreadable":0,"transitions":0,"rejected":0,"last_reason":"waiting","last_readings":()}
    def _writer(self):
        if threading.get_ident()!=self._owner or self._dispatch:
            raise RuntimeError("Game state mutations require its owning thread, outside subscribers")
    def snapshot(self):return self._snapshot
    def sessions(self):return self._sessions
    def session(self,match_id):
        return next((s for s in reversed(self._sessions) if s.match_id==match_id),None)
    def session_for(self,frame):
        if frame is None:return None
        return next((s for s in reversed(self._sessions) if contains(s,frame)),None)
    def at_capture(self,at):
        stamp=getattr(at,"stamp",None)
        if stamp is not None:return self.session_for(stamp)
        return next((s for s in reversed(self._sessions) if s.started_at<=at and (s.closed_at is None or at<s.closed_at)),None)
    def allows(self,module):return allows(self._snapshot.phase,module)
    def journal(self):return tuple(self._journal)
    def portrait_stats(self):return dict(self._portrait_stats)
    def _note(self,reason,o=None):
        self._journal.append((self.clock(),reason,o.source if o else "",o.frame_id if o else "",self._snapshot.match_id))
    def _store(self,s):
        old=tuple(x for x in self._sessions if x.match_id!=s.match_id)
        self._sessions=tuple(sorted((*old,s),key=lambda x:x.start_sequence))[-64:]
    def _publish(self,before,after,reason,at,items=()):
        after=replace(after,revision=before.revision+1,reason=reason)
        self._snapshot=after;self._note(reason)
        self._dispatch=True
        try:
            for cls,mid in (*items,(E.GameStateChanged,after.match_id)):
                self.bus.publish(cls(before,after,at,mid,reason))
        finally:self._dispatch=False
    def set_capture(self,health,epoch=None):
        self._writer();before=self._snapshot
        new_epoch=before.window_epoch if epoch is None else max(before.window_epoch,epoch)
        if health==before.capture and new_epoch==before.window_epoch:return
        if new_epoch!=before.window_epoch or health!=C.RUNNING:
            self._pending=None;self._hits=0
            self._portraits.interrupt()
            self._map_orphans.clear()
            if new_epoch!=before.window_epoch:self._last_idle_frame=None
        events=[]
        if before.capture!=C.RUNNING and health==C.RUNNING:events.append((E.CaptureRestored,before.match_id))
        elif before.capture==C.RUNNING and health!=C.RUNNING:events.append((E.CaptureUnavailable,before.match_id))
        self._publish(before,replace(before,capture=health,window_epoch=new_epoch,pending=P.UNKNOWN),"capture "+health.value,self.clock(),events)
    def _replace_session(self,session,reason,at,event=None):
        self._store(session);before=self._snapshot
        if before.match_id==session.match_id:
            self._publish(before,replace(before,session=session),reason,at,((event,session.match_id),) if event else ())
        else:
            self._note(reason+" (archived)")
            if event:
                self._dispatch=True
                try:self.bus.publish(event(before,before,at,session.match_id,reason))
                finally:self._dispatch=False
    def update_session(self,match_id,*,recognition=None,save=None,role=None):
        self._writer();s=self.session(match_id)
        if not s:return False
        s=replace(s,recognition=recognition if recognition is not None else s.recognition,
                  save=save if save is not None else s.save,role=role if role is not None else s.role)
        self._replace_session(s,"session status",self.clock());return True

    def _map_vote(self,session,o):
        """Aggregate distinct retained frames in capture order, not completion order."""
        f=o.frame
        if not o.map_id or session.map_id or (session.ended_sequence is not None and f.sequence>session.ended_sequence):
            return session
        if session.closed_sequence is not None and f.window_epoch<session.window_epoch:return session
        votes=self._map_pending.setdefault(session.match_id,{})
        if f.sequence in votes:return session
        votes[f.sequence]=o
        latest=max(v.frame.captured_at for v in votes.values())
        votes={seq:v for seq,v in sorted(votes.items())[-12:] if 0<=latest-v.frame.captured_at<=8}
        self._map_pending[session.match_id]=votes
        self._map_pending={k:v for k,v in self._map_pending.items() if self.session(k)}
        if f.sequence not in votes:return session
        strong={v.map_id for v in votes.values() if v.verified}
        candidates={v.map_id for v in votes.values()}
        # Two agreeing exact TAB reads are a separate, explicit recovery
        # source. A single weak fading intro must not block that recovery.
        # Conflicting TAB reads or contradictory verified votes still do.
        tab=[v for v in votes.values() if v.source=="map_tab" and v.map_exact]
        tab_ids={v.map_id for v in tab}
        accepted=next(iter(strong)) if len(strong)==1 else None
        if not strong:
            if len(tab)>=2 and len(tab_ids)==1:accepted=next(iter(tab_ids))
            elif len(candidates)==1 and len(votes)>=2:accepted=next(iter(candidates))
        if accepted is None:return session
        return replace(session,map_id=accepted,map_sequence=max(v.frame.sequence for v in votes.values() if v.map_id==accepted))
    def _verified_intro(self,session,o):
        """Bind a retained intro just before the first HUD, never cross a lobby/epoch."""
        f=o.frame;idle=self._last_idle_frame
        return (session is not None and session.partial and session.ended_at is None
                and o.source=="map_watch" and (o.verified or o.map_exact)
                and f.window_epoch==session.window_epoch
                and f.sequence<session.start_sequence
                and 0<=session.started_at-f.captured_at<=8
                and (idle is None or (idle.window_epoch==f.window_epoch and idle.sequence<f.sequence)))

    def _intro_pair(self,o,now):
        """Confirm a distinct, agreeing intro pair without waiting for phase OCR."""
        b=self._snapshot;f=o.frame
        if (o.source!="map_watch" or not (o.verified or o.map_exact) or not o.map_id
                or b.phase not in (P.UNKNOWN,*IDLE,P.RESULTS) or b.capture!=C.RUNNING
                or f.window_epoch!=b.window_epoch or not 0<=now-f.captured_at<=8):
            return False
        idle=self._last_idle_frame
        floor=idle.sequence if idle and idle.window_epoch==f.window_epoch else 0
        if b.session and b.session.ended_sequence is not None:floor=max(floor,b.session.ended_sequence)
        if f.sequence<=floor:return False
        candidates=[v for v in self._map_orphans if v.source=="map_watch" and (v.verified or v.map_exact)
                    and v.frame.window_epoch==f.window_epoch and v.frame.sequence>floor
                    and abs(v.frame.captured_at-f.captured_at)<=4 and 0<=now-v.frame.captured_at<=8]
        self._map_orphans.append(o)
        if not candidates or any(v.map_id!=o.map_id for v in candidates):return False
        prior=min(candidates,key=lambda v:v.frame.sequence)
        first=min((prior,o),key=lambda v:v.frame.sequence)
        if prior.frame.sequence==f.sequence:return False
        s=new_session(first.frame,partial=False)
        s=replace(s,map_id=o.map_id,map_sequence=max(v.frame.sequence for v in (prior,o)))
        if b.session:
            self._store(replace(b.session,closed_at=first.frame.captured_at,closed_sequence=first.frame.sequence))
        self._store(s);self._map_orphans.clear()
        self._phase_seq=max(self._phase_seq,prior.frame.sequence,f.sequence)
        self._pending=None;self._hits=0
        items=[(E.MatchStarted,s.match_id),(E.MapConfirmed,s.match_id)]
        if b.phase==P.LOBBY:items.insert(0,(E.LobbyExited,b.match_id))
        self._publish(b,replace(b,phase=P.LOADING,session=s,phase_at=first.frame.captured_at,pending=P.UNKNOWN),
                      "confirmed intro map",f.captured_at,items)
        return True

    def observe(self,o):
        self._writer()
        if o is None:return False
        now=self.clock();error=validate(o,now)
        if error:self._note(error,o);return False
        # A detector that found no positive phase is not the owner of the
        # frame. Independent lobby evidence on the same capture may succeed.
        if o.kind==Kind.PHASE and o.phase==P.UNKNOWN:
            self._note("no positive evidence",o);return False
        # Calibrated floating nicknames are evidence of a lobby only when
        # establishing one, not proof of a match ending. TAB can show names
        # for many seconds with no HUD. Do not consume the frame so an
        # independent HUD observation of the same capture may still succeed.
        if o.kind==Kind.PHASE and o.source=="lobby_roster" and o.phase==P.LOBBY and self._snapshot.phase in (P.LOADING,P.MATCH_START,P.MATCH):
            self._note("roster alone cannot close active match",o);return False
        key=(o.kind,o.frame_id)
        if key in self._seen:return False
        self._seen.append(key)
        b=self._snapshot;f=o.frame;session=self.session_for(f)
        if o.match_id and (not session or session.match_id!=o.match_id):
            self._note("session mismatch",o);return False
        # Historical map evidence may enrich the exact archived session but
        # can never change phase, current map or an unrelated match.
        if o.kind==Kind.MAP:
            # A TAB menu is positive map evidence only for the already known
            # match at capture time, never evidence of a new match boundary.
            if o.source=="map_tab" and session is None:return False
            if self._intro_pair(o,now):return True
            if session is None and b.capture==C.RUNNING and f.window_epoch==b.window_epoch and self._verified_intro(b.session,o):
                session=b.session
            if session is None:
                # The intro reader can finish before the second phase frame.
                # Retain evidence only until an exact session boundary exists.
                if b.capture==C.RUNNING and f.window_epoch==b.window_epoch and not o.match_id:
                    if not any(v.frame.frame_id==o.frame.frame_id for v in self._map_orphans):self._map_orphans.append(o)
                return False
            if session.match_id==b.match_id and (f.window_epoch!=b.window_epoch or b.capture!=C.RUNNING):
                self._note("map has no live or archived session",o);return False
            updated=self._map_vote(session,o)
            if updated!=session:
                self._replace_session(updated,"confirmed map",f.captured_at,E.MapConfirmed)
                return True
            return False
        if f.window_epoch!=b.window_epoch or b.capture!=C.RUNNING:
            self._note("old epoch or unavailable capture",o);return False
        if o.kind==Kind.ROLE:
            if session and session.match_id==b.match_id and o.role!=PlayerRole.UNKNOWN and session.role==PlayerRole.UNKNOWN:
                self.update_session(session.match_id,role=o.role);return True
            return False
        if f.sequence<self._phase_seq or (f.sequence==self._phase_seq and o.kind!=Kind.SCOREBOARD):
            self._note("old phase observation",o);return False
        observed=P.RESULTS if o.kind==Kind.SCOREBOARD else o.phase
        target,reason=decision(b.phase,observed,exact_scoreboard=o.kind==Kind.SCOREBOARD and o.verified)
        if target is None:
            self._note(reason,o);return False
        self._phase_seq=f.sequence
        if observed in IDLE:self._last_idle_frame=f
        if target==b.phase:
            # Positive evidence for the current phase cancels a tentative exit.
            self._pending=None;self._hits=0
            if b.pending!=P.UNKNOWN:self._snapshot=replace(b,pending=P.UNKNOWN)
            return False
        if observed==self._pending and f.captured_at-self._pending_frame.captured_at<=8:self._hits+=1
        else:self._pending=observed;self._pending_frame=f;self._hits=1
        if not (self._hits>=2 or o.kind==Kind.SCOREBOARD and o.verified):
            self._snapshot=replace(b,pending=observed);return False
        boundary=self._pending_frame
        if target==b.phase:
            return False
        s=b.session;items=[]
        if b.phase==P.LOBBY and target!=P.LOBBY:items.append((E.LobbyExited,b.match_id))
        if target==P.LOBBY and b.phase!=P.LOBBY:items.append((E.LobbyEntered,None))
        if s and target in IDLE:
            if s.ended_at is None:
                s=replace(s,ended_at=boundary.captured_at,ended_sequence=boundary.sequence)
                items.append((E.MatchEnded,s.match_id))
            s=replace(s,closed_at=boundary.captured_at,closed_sequence=boundary.sequence);self._store(s);s=None
        if s and b.phase==P.RESULTS and target==P.LOADING:
            self._store(replace(s,closed_at=boundary.captured_at,closed_sequence=boundary.sequence));s=None
        if target in ACTIVE and s is None:
            s=new_session(boundary,partial=target!=P.LOADING);self._store(s)
            items.append((E.MatchStarted,s.match_id))
            retained=sorted((v for v in self._map_orphans if v.frame.window_epoch==s.window_epoch
                       and (contains(s,v.frame) or self._verified_intro(s,v)) and 0<=now-v.frame.captured_at<=20),key=lambda v:v.frame.sequence)
            self._map_orphans.clear()
            if len({v.map_id for v in retained})<=1:
                for v in retained:s=self._map_vote(s,v)
            if s.map_id:
                self._store(s);items.append((E.MapConfirmed,s.match_id))
        if target==P.RESULTS and s:
            if s.ended_at is None:
                s=replace(s,ended_at=boundary.captured_at,ended_sequence=boundary.sequence);self._store(s)
                items.append((E.MatchEnded,s.match_id))
            items.append((E.ScoreboardDetected,s.match_id))
        self._note(reason,o)
        self._publish(b,replace(b,phase=target,session=s,phase_at=boundary.captured_at,
                                pending=P.UNKNOWN,lobby_epoch=b.lobby_epoch+(target==P.LOBBY)),reason,boundary.captured_at,items)
        self._hits=0;self._pending=None
        return True

    def resolve_scoreboard(self,at):
        self._writer();f=getattr(at,"stamp",None)
        if f is None:return None
        known=self.session_for(f)
        b=self._snapshot
        if (f.window_epoch==b.window_epoch and b.capture==C.RUNNING and
                f.sequence>=self._phase_seq and 0<=self.clock()-f.captured_at<=20):
            from dbd_tracker.game_state.observations import Observation
            self.observe(Observation(Kind.SCOREBOARD,f,"verified_f9",self.clock(),1.,verified=True))
            known=self.session_for(f)
        if known:return known
        s=replace(new_session(f,partial=True),ended_at=f.captured_at,ended_sequence=f.sequence,
                  closed_at=f.captured_at,closed_sequence=f.sequence+1)
        self._store(s);self._note("retained scoreboard without live boundary")
        return s

    def timer_release(self,at,payload):
        self._writer();s=self._snapshot
        if not s.match_id or not self.allows("timers"):return
        self._dispatch=True
        try:self.bus.publish(E.TimerReleased(s,s,at,s.match_id,"HUD release",tuple(payload)))
        finally:self._dispatch=False

    def observe_portraits(self,frame,layout,readings,*,match_id=None):
        """Only the core can confirm gameplay portrait changes."""
        self._writer();s=self._snapshot
        stats=self._portrait_stats
        def reject(reason):
            stats["rejected"]+=1;stats["last_reason"]=reason;return False
        if frame is None or not frame.frame_id or frame.sequence<=0:return reject("missing_frame")
        if frame.window_epoch!=s.window_epoch or s.capture!=C.RUNNING:return reject("capture_epoch_or_health")
        if not self.allows("timers") or not s.session or s.session.ended_at is not None:return reject("not_gameplay")
        if not math.isfinite(frame.captured_at) or not 0<=self.clock()-frame.captured_at<=2.5:return reject("stale_frame")
        owner=self.session_for(frame)
        if not owner or owner.match_id!=s.match_id or (match_id is not None and match_id!=s.match_id):
            return reject("wrong_match")
        raw=tuple(readings)
        result=self._portraits.observe(s.match_id,frame,layout,raw)
        if result is None:return reject("duplicate_or_invalid_layout")
        stats["accepted"]+=1;stats["coherent"]+=int(result.coherent)
        stats["unreadable"]+=sum(r.state is None for r in result.readings)
        stats["transitions"]+=len(result.transitions)
        stats["last_reason"]="coherent" if result.coherent else "unreadable_hud"
        stats["last_readings"]=tuple((getattr(r,"state",None),round(r.strength,2) if isinstance(getattr(r,"strength",None),(int,float)) and math.isfinite(r.strength) else 0.) for r in raw)
        self._dispatch=True
        try:self.bus.publish(E.PortraitsConfirmed(s,s,frame.captured_at,s.match_id,"confirmed portrait frame",result))
        finally:self._dispatch=False
        return True
