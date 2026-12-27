"""Foreground-only, bounded region sampling for timeline observations."""
import queue
import re
import sys
import threading
import time
from PIL import ImageOps

from hook_timers import core_box, suggested_profile
from timeline_hud import classify_state, deep_wound, chase_marker, collapse_bar, activity, hook_ticks, objective, hud_objectives
from map_overlay import Ocr, detect_end, detect_map, region
from timeline import Observation, Recorder, TimelineStore, parse_scores

def digit_count(lines):
    digits={int(text) for text,confidence in lines if confidence>=.85 and re.fullmatch("[0-5]",text.strip())}
    return next(iter(digits)) if len(digits)==1 else None

def bounded(rect,box):
    l,t,r,b=rect
    return max(l,round(box[0])),max(t,round(box[1])),min(r,round(box[2])),min(b,round(box[3]))

def read_observation(now,rect,capture,ocr,profiles,recording=False,read_names=False,read_end=True,read_banner=True,read_scores=True,read_counter=True,chase_history=None):
    """Shared screen-region recognition; capture() can read a saved frame."""
    l,t,r,b=rect;w=r-l;h=b-t
    choices=[]
    for p in profiles:
        centers=p.centres(rect)
        x,y,d=centers[-1]
        group=bounded(rect,(x-d*.68,centers[0][1]-d*.52,x+d*2.35,y+d*1.7))
        shot=capture(group)
        def local(box):
            a,b,c,e=box;return shot.crop(tuple(round(v) for v in (a-group[0],b-group[1],c-group[0],e-group[1])))
        states=[classify_state(local(core_box(c))) for c in centers]
        choices.append((sum(s is not None for s,c in states),sum(c for s,c in states if s is not None),centers,states,p,shot,group))
    _,_,centers,states,profile,shot,group=max(choices,key=lambda c:c[:2])
    def local(box):
        a,b,c,e=box;return shot.crop(tuple(round(v) for v in (a-group[0],b-group[1],c-group[0],e-group[1])))
    count=sum(s is not None for s,c in states)
    x,y,d=centers[-1]
    gen=None;intro=None;end=False;names=(None,)*4;scores=None;bot_slots=None
    deep=(None,)*4;chase=(None,)*4;ready=None;collapse=None;hatch=None;activities=(None,)*4;ticks=(None,)*4
    diagnostic={"generator_ocr":None,"score_ocr":None,"recognized_slots":count}
    if count>=3 or (recording and count>=2):
        obj,fast_digit,role=hud_objectives(local,x,y,d,with_role=True)
        if chase_history is not None:
            if role:chase_history[("role",profile)]=role
            else:role=chase_history.get(("role",profile))
        if obj is None:obj=objective(local((x-d*.53,y+d*.70,x+d*1.55,y+d*1.65)))
        hatch=True if obj=="hatch" else False if obj in ("exit","generator") else None
        ready=True if obj in ("exit","hatch") else False if obj=="generator" else None
        if ready is not True:
            gen=fast_digit
            if read_counter and gen is None:
                # Isolate the numeral itself so the icon and scenery do not compete.
                digits=set()
                for offset in ((.82,) if role=="killer" else (-.20,) if role=="survivor" else (.82,-.20)):
                    digit=local((x+d*(offset-.27),y+d*.83,x+d*(offset+.27),y+d*1.57))
                    enhanced=ImageOps.autocontrast(digit.convert("L"),cutoff=2).resize((100,120))
                    lines=ocr.read(enhanced)
                    diagnostic["generator_ocr"]=lines;value=digit_count(lines)
                    if value is not None:digits.add(value)
                gen=next(iter(digits)) if len(digits)==1 else None
        if obj is None and gen is not None:ready=False
        deep=tuple(deep_wound(local((x+d*.76,y+d*.22,x+d*1.95,y+d*.47))) if state=="injured"
                   else False if state is not None else None for (x,y,d),(state,_) in zip(centers,states))
        chase=tuple(chase_marker(local((x-d*.66,y-d*.47,x+d*.66,y+d*.525)),chase_history.setdefault((profile,i),{}) if chase_history is not None else None) if state in ("free","injured")
                    else False if state is not None else None for i,((x,y,d),(state,_)) in enumerate(zip(centers,states)))
        if recording or ready is True:
            collapse=collapse_bar(capture(bounded(rect,(l+w*.2266,t+h*.0104,l+w*.7695,t+h*.0694))))
        # Activity HUD is visible to survivors only. A killer's adjacent
        # power/intent/badge is never interpreted as a teammate action.
        if role=="survivor":
            activities=tuple(activity(local((x+d*.78,y-d*.46,x+d*1.19,y-d*.04))) if state in ("free","injured","downed") else "idle" if state is not None else None for (x,y,d),(state,_) in zip(centers,states))
            activities=tuple("mend_self" if a=="self_heal" and deep[i] is True else
                             None if (a=="recover_dying" and states[i][0]!="downed") or (states[i][0]=="downed" and a not in ("recover_dying","idle",None)) else a
                             for i,a in enumerate(activities))
        diagnostic["hud_role"]=role
        ticks=tuple(hook_ticks(local((x+d*1.20,y-d*.34,x+d*1.53,y-d*.01))) if state is not None else None for (x,y,d),(state,_) in zip(centers,states))
        diagnostic.update(deep_wound=deep,chase=chase,exit_ready=ready,collapse=collapse,hatch_open=hatch,activities=activities,hook_counts=ticks)
    if read_banner and not recording:
        intro=detect_map(ocr.read(capture(region(rect,"map"))))
    if read_end and (count<3 or all(s in ("escaped","sacrificed","dead") for s,_ in states)):
        end=detect_end(ocr.read(capture(region(rect,"end"))))
    # Require both independent HUD and generator evidence before joining.
    # While recording, gate/hatch states may replace the numeric counter.
    valid=((count>=3 and (gen is not None or ready is True or recording or intro is not None)) or (recording and count>=2 and gen is not None)) and not end
    if valid and read_names:
        result=[];bots=[]
        for index,(x,y,d) in enumerate(centers):
            lines=ocr.read(capture((x+d*.6,y-d*.12,x+d*3.8,y+d*.43)))
            candidates=[text for text,c in lines if c>=.88 and len(text.strip())>=2 and text.upper()!="BOT"]
            result.append(candidates[0] if len(candidates)==1 else None)
            if candidates and any(text.strip().upper()=="BOT" and c>=.88 for text,c in lines):bots.append(index)
        names=tuple(result);bot_slots=tuple(bots)
    if valid and recording and read_scores:
        lines=ocr.read(capture((l+w*.72,t+h*.02,l+w*.995,t+h*.36)))
        diagnostic["score_ocr"]=lines;scores=parse_scores(lines)
    return Observation(now,valid,tuple(s for s,c in states),gen,intro,end,names,scores,tuple(c for s,c in states),bot_slots,deep,chase,ready,collapse,activities,ticks,hatch),profile,diagnostic

class TimelineController:
    def __init__(self,root,path,models,find_window,blocked,enabled,profiles,language):
        self.root=root;self.store=TimelineStore(path);self.store.recover()
        self.models=models;self.find_window=find_window;self.blocked=blocked
        self.enabled=enabled;self.profiles=profiles;self.language=language
        self.recorder=Recorder();self.results=queue.Queue();self.worker=None
        self.timer=None;self.closed=False;self.paused=False;self.generation=0;self.last_scan=0.;self.last_flush=0.
        self.ocr=None;self.ocr_key=None;self.error="";self.last_names=0.;self.cooldown=0.
        self.last_observation=None;self.last_observation_at=0.;self.latest_session_id=None;self.diagnostic={};self.scan_count=0;self.revision=0
        self.last_game=None;self.last_end_scan=0.;self.last_banner=0.;self.reserved=None;self.reserved_at=0.;self.active_profile=None;self.chase_history={};self.last_score_scan=0.;self.last_counter_scan=0.

    def flush(self,recorder):
        self.store.flush(recorder)
        if recorder.id:
            self.latest_session_id=recorder.id
            self.revision+=1

    def live_status(self,now=None):
        now=time.monotonic() if now is None else now
        obs=self.last_observation
        r=self.recorder
        if not self.enabled():status="disabled"
        elif self.blocked():status="busy"
        elif self.last_game is None:status="unfocused"
        elif self.error:status="error"
        elif r.status in ("finished","interrupted"):status=r.status
        elif now<self.cooldown:status="finished"
        elif obs is None or now-self.last_observation_at>8:status="scanning"
        elif not obs.valid:status="hud_missing"
        elif r.status=="recording":status="recording"
        else:status="confirming"
        return dict(status=status,session_id=r.id or self.latest_session_id,revision=self.revision,
                    observation=obs,age=max(0,now-self.last_observation_at) if obs else None,
                    states=tuple(r.stable),pending=tuple(r.pending),names=dict(r.names),generators=r.gen,
                    error=self.error,scan_count=self.scan_count,diagnostic=dict(self.diagnostic),
                    duration_ms=r.ms(r.last) if r.id else None, elapsed_ms=r.ms(now if r.status=="recording" else r.last) if r.id else None)

    def start(self):
        if not self.closed and self.enabled() and self.timer is None:
            self.paused=False;self.timer=self.root.after(150,self.tick)

    def sync_enabled(self):
        """Apply the opt-in switch without restarting the application."""
        if self.closed:return
        if self.enabled():self.start()
        else:self.pause()

    def pause(self):
        # Invalidate work before discarding results. A running native OCR
        # call can finish, but it cannot do another capture or publish results.
        if self.paused:return
        self.paused=True;self.generation+=1
        if self.timer is not None:self.root.after_cancel(self.timer);self.timer=None
        if self.recorder.status=="recording":
            self.recorder.finish(time.monotonic())
            try:self.flush(self.recorder)
            except Exception as exc:self.error=str(exc)[:160]
        self.recorder=Recorder();self.reserved=None;self.reserved_at=0.
        self.last_game=None;self.last_observation=None;self.last_observation_at=0.
        self.active_profile=None;self.chase_history={};self.diagnostic={}
        self.ocr=None;self.ocr_key=None;self.cooldown=0.;self.last_scan=0.
        while True:
            try:self.results.get_nowait()
            except queue.Empty:break

    def close(self):
        self.closed=True;self.pause()

    def freeze(self):
        """Reserve only a recent observed session for a successfully read scoreboard."""
        if self.closed or not self.enabled():return None
        now=time.monotonic();self.generation+=1
        r=self.recorder;self.cooldown=now+8
        if not r.id:return self.reserved if now-self.reserved_at<=120 else None
        if now-r.last>120:return None
        if r.status=="recording":r.finish(now,confirmed=True)
        self.flush(r);self.recorder=Recorder()
        self.reserved=r.id;self.reserved_at=now;self.active_profile=None;self.chase_history={}
        return r.id

    def scan(self,generation,game,profiles,language,recording,read_names,read_end,read_banner,read_scores=True,read_counter=True):
        from PIL import ImageGrab
        now=time.monotonic()
        try:
            if self.closed or generation!=self.generation or not self.enabled() or self.blocked() or self.find_window()!=game:return
            rect=game.bbox;l,t,r,b=rect;w=r-l;h=b-t
            def active():
                return not self.closed and generation==self.generation and self.enabled() and not self.blocked()
            def check():
                if not active() or self.find_window()!=game:raise RuntimeError("Capture cancelled")
            engine=self.ocr
            if engine is None or self.ocr_key!=language:
                engine=Ocr(self.models,language)
                check()
                self.ocr=engine;self.ocr_key=language
            def capture(box):
                check()
                return ImageGrab.grab(bbox=bounded(rect,box),all_screens=True)
            class CheckedOCR:
                def read(_,image):
                    check()
                    return engine.read(image)
            observation,profile,diagnostic=read_observation(now,rect,capture,CheckedOCR(),profiles,recording,read_names,read_end,read_banner,read_scores,read_counter,self.chase_history)
            if active() and self.find_window()==game:
                self.results.put((generation,observation,"",profile,diagnostic))
        except Exception as exc:
            if not self.closed and generation==self.generation and self.enabled():
                self.results.put((generation,Observation(now),str(exc)[:160],None,{}))
        finally:
            if self.closed or not self.enabled():self.ocr=None;self.ocr_key=None

    def tick(self):
        self.timer=None
        if self.closed:return
        if not self.enabled():
            self.pause();return
        now=time.monotonic()
        try:
            while True:
                try:g,o,error,profile,diagnostic=self.results.get_nowait()
                except queue.Empty:break
                if g!=self.generation:continue
                self.error=error
                self.last_observation=o;self.last_observation_at=now;self.scan_count+=1;self.diagnostic=diagnostic
                if self.recorder.status in ("finished","interrupted"):
                    # A new confirmed map intro or new gameplay after the end
                    # can start its own draft, never overwrite the previous one.
                    if o.valid and any(s in ("free","injured","hooked","downed","carried") for s in o.states) and (o.intro or now-self.recorder.last>15):
                        self.recorder=Recorder();self.active_profile=None;self.chase_history={}
                    else:continue
                if self.recorder.status=="recording" and o.now-self.recorder.last>120:
                    self.recorder.finish(o.now);self.flush(self.recorder);self.recorder=Recorder();self.active_profile=None;self.chase_history={}
                self.recorder.observe(o)
                if self.recorder.id:
                    self.reserved=None
                    if self.active_profile is None and o.valid:self.active_profile=profile
                if self.recorder.events:self.flush(self.recorder)
            game=self.find_window() if sys.platform=="win32" and not self.blocked() else None
            if game is None or (self.last_game is not None and game!=self.last_game):
                self.recorder.observe(Observation(now))
                if self.recorder.status=="recording" and now-self.recorder.last>120:self.recorder.finish(now)
                if self.recorder.events:self.flush(self.recorder)
            self.last_game=game
            if not game or now<self.cooldown or (self.worker and self.worker.is_alive()):return
            recording=self.recorder.status=="recording"
            if now-self.last_scan < (.30 if recording else 1.0):return
            self.last_scan=now
            profiles=[self.active_profile] if recording and self.active_profile else list(dict.fromkeys(self.profiles())) or [suggested_profile()]
            read_names=recording and now-self.last_names>=12 and sum(bool(v) for v in self.recorder.names.values())<4
            if read_names:self.last_names=now
            read_end=now-self.last_end_scan>=2
            if read_end:self.last_end_scan=now
            read_banner=now-self.last_banner>=3
            if read_banner:self.last_banner=now
            read_scores=recording and now-self.last_score_scan>=1.0
            if read_scores:self.last_score_scan=now
            read_counter=now-self.last_counter_scan>=.80
            if read_counter:self.last_counter_scan=now
            self.worker=threading.Thread(target=self.scan,args=(self.generation,game,profiles,self.language(),recording,read_names,read_end,read_banner,read_scores,read_counter),daemon=True)
            self.worker.start()
            if recording and now-self.last_flush>=5:
                self.flush(self.recorder);self.last_flush=now
        except Exception as exc:
            self.error=str(exc)[:160]
        finally:
            if not self.closed and self.enabled():self.timer=self.root.after(150,self.tick)
