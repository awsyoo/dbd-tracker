"""Independent, foreground-only game phase detection from visible pixels."""
from dataclasses import dataclass
from dbd_tracker.recognition.scheduler import Priority
from dbd_tracker.recognition.validation import fresh
from dbd_tracker.performance_monitor import measured_scan
import queue
import sys
import threading
import time
from contextlib import nullcontext

from dbd_tracker.capture_broker import CaptureCancelled
from dbd_tracker.capture_rates import poll_delay
from dbd_tracker.hook_timers import core_box,suggested_profiles
from dbd_tracker.map_overlay import Ocr,detect_end,read_map_banner,read_map_banner_evidence,region
from dbd_tracker.timeline_hud import classify_state,hud_objectives,fractional_crop
from dbd_tracker.recognition_cache import ExactFeatures
from dbd_tracker.map_stats import MapVisit
from dbd_tracker.lobby_controls import (READY_BOX,READY_WIDE,BACK_BOX,BACK_WIDE,BACK_LEGACY,
    READY_WORDS,BACK_WORDS,MENU_WORDS,SEARCH_WORDS,LOADING_WORDS,CONTROL_WORDS)

UNKNOWN="unknown"
PHASES={"menu","search","lobby","loading","match","results"}
ALLOWED={"maps":{"loading","match"},"timers":{"match"},"streamers":{"lobby"},"timeline":{"match"}}


@dataclass(frozen=True)
class Evidence:
    phase:str=UNKNOWN
    map_id:str|None=None
    scoreboard:bool=False
    scoreboard_controls:bool=False
    map_verified:bool=False
    role:str|None=None


def keys(lines):
    return {"".join(c for c in text.casefold() if c.isalnum()) for text,confidence in lines if confidence>=.87}


def heading_keys(lines):
    # Some OCR engines split a heading across adjacent boxes.
    return keys(lines) | keys([(a+" "+b,min(c,d)) for (a,c),(b,d) in zip(lines,lines[1:])])


def exact_scoreboard_heading(lines):
    return bool(heading_keys([(text,max(confidence,.87)) for text,confidence in lines if confidence>=.74]) & {"matchscoreboard","scoreboard","таблицарезультатов","таблицаматча"})

def scoreboard_heading(lines):
    return bool(heading_keys(lines) & {"matchscoreboard","scoreboard","matchresult","matchresults","итогиматча","результатматча","результатыматча","таблицарезультатов","таблицаматча"})


def in_match_overlay_heading(lines):
    return bool(heading_keys(lines) & {"matchdetails","settings","options","pause","pausemenu","matchinformation",
        "сведенияоматче","информацияоматче","деталиматча","настройки","параметры","пауза","менюпаузы"})


def phase_from_controls(right,left=(),heading=()):
    """Independent controls, not arbitrary words elsewhere on the screen."""
    r=keys(right);l=keys(left)
    if in_match_overlay_heading(heading):return Evidence()
    if exact_scoreboard_heading(heading) or (detect_end(right) and scoreboard_heading(heading)):
        return Evidence("results",scoreboard=exact_scoreboard_heading(heading),scoreboard_controls=detect_end(right))
    if r & SEARCH_WORDS and l & BACK_WORDS:
        return Evidence("search")
    if r & MENU_WORDS and l & BACK_WORDS:
        return Evidence("menu")
    if r & READY_WORDS and l & BACK_WORDS and not r & (MENU_WORDS|SEARCH_WORDS|LOADING_WORDS):
        return Evidence("lobby")
    if r & LOADING_WORDS:
        return Evidence("loading")
    return Evidence()


def probe_hud(rect,capture,profiles,features,portrait_detector=None):
    """Fast visual gameplay observation, independent from OCR and maps."""
    l,t,r,b=rect
    # One snapshot, distinct visible portrait and objective evidence. A dark
    # loading screen or a random portrait-like background is not a phase.
    for profile in dict.fromkeys([*profiles,*suggested_profiles(rect)]):
        centres=profile.centres(rect)
        x,y,d=centres[-1]
        box=(max(l,round(x-d*.68)),max(t,round(centres[0][1]-d*.52)),
             min(r,round(x+d*2.35)),min(b,round(y+d*1.7)))
        if box[0]>=box[2] or box[1]>=box[3]:continue
        im=capture(box)
        def local(a):return im.crop(tuple(round(v-box[i%2]) for i,v in enumerate(a)))
        states=[o.state for o in portrait_detector.read_slots(local,centres)] if portrait_detector is not None else [features.read(classify_state,local(core_box(c)))[0] for c in centres]
        if sum(s is not None for s in states)>=3 and any(s in ("free","injured","hooked","downed","carried") for s in states):
            objective,_,role=hud_objectives(local,x,y,d,with_role=True,features=features,read_digit=False,
                alternate_crop=lambda a:fractional_crop(im,tuple(v-box[i%2] for i,v in enumerate(a))))
            if objective is not None:
                return Evidence("match",role=role)
    return None

def probe(rect,capture,read,profiles,features,read_map=True,read_control=None,map_during_match=False,portrait_detector=None,map_detector=None,language="en"):
    l,t,r,b=rect;w=r-l;h=b-t
    control=read_control or read
    def zone(x,y,u,v):return (round(l+w*x),round(t+h*y),round(l+w*u),round(t+h*v))
    def read_banner():
        image=capture(region(rect,"map"))
        return map_detector.read(read,image,language) if map_detector is not None else read_map_banner_evidence(read,image)
    # When available, prioritise the final screen over portrait-like pixels
    # in its background; do not run expensive HUD searches on results.
    if read_control is not None:
        ready=control(capture(zone(.75,.90,.89,.95)))
        if keys(ready)&{"ready","unready","notready","готов","готово","неготов","неготово","play","играть","поискигры","searchingformatch","найтиматч"}:
            evidence=phase_from_controls(ready,control(capture(zone(.035,.915,.14,.98))))
            if evidence.phase in ("menu","search","lobby"):return evidence
        right=control(capture(zone(.87,.88,.99,.99)))
        if detect_end(right):
            heading=read(capture(zone(.005,.025,.55,.29)))
            evidence=phase_from_controls(right,heading=heading)
            if evidence.scoreboard:return evidence
            from dbd_tracker.ocr_filters import local_text_contrast
            evidence=phase_from_controls(right,heading=read(local_text_contrast(capture(zone(.005,.025,.55,.29)))))
            if evidence.scoreboard:return evidence
    banner=None;map_verified=False
    if read_map and map_during_match:
        banner,map_verified=read_banner()
    hud=probe_hud(rect,capture,profiles,features,portrait_detector)
    if hud:return Evidence("match",banner,map_verified=map_verified,role=hud.role)
    right=control(capture(zone(.75,.90,.89,.95)))
    if detect_end(right):
        heading=read(capture(zone(.005,.045,.39,.19)))
        if in_match_overlay_heading(heading):return Evidence()
        evidence=phase_from_controls(right,heading=heading)
        if not evidence.scoreboard:
            from dbd_tracker.ocr_filters import local_text_contrast
            improved=phase_from_controls(right,heading=read(local_text_contrast(capture(zone(.005,.045,.39,.19)))))
            if improved.scoreboard:evidence=improved
    else:
        preliminary=phase_from_controls(right)
        if preliminary.phase!="unknown":return preliminary
        if keys(right)&{"ready","unready","notready","готов","готово","неготов","неготово","play","играть","поискигры","searchingformatch","найтиматч"}:
            heading=read(capture(zone(.005,.045,.39,.19)))
            if in_match_overlay_heading(heading):return Evidence()
            evidence=phase_from_controls(right,control(capture(zone(.035,.915,.14,.98))),heading)
        else:evidence=Evidence()
    if evidence.phase!=UNKNOWN:return evidence
    # The results Continue button is farther right than Ready/Play.
    if not keys(right)&{"ready","unready","готов","готово"}:
        end=control(capture(zone(.87,.90,.98,.98)))
        if detect_end(end):
            heading=read(capture(zone(.005,.045,.39,.19)))
            if in_match_overlay_heading(heading):return Evidence()
            evidence=phase_from_controls(end,heading=heading)
            if evidence.phase!=UNKNOWN:return evidence
    # The Continue button may be obscured, localized, or outside its usual
    # position; the exact final scoreboard heading is independent evidence.
    heading=read(capture(zone(.005,.025,.55,.29)))
    evidence=phase_from_controls((),heading=heading)
    if not evidence.scoreboard:
        from dbd_tracker.ocr_filters import local_text_contrast
        improved=phase_from_controls((),heading=read(local_text_contrast(capture(zone(.005,.025,.55,.29)))))
        if improved.scoreboard:evidence=improved
    if evidence.phase!=UNKNOWN:return evidence
    if read_map:
        if map_during_match:map_id=banner
        elif map_detector is not None:map_id,map_verified=read_banner()
        else:map_id=read_map_banner(read,capture(region(rect,"map")))
        if map_id:
            # A weak name match is useful map evidence, not proof of a phase.
            phase="loading" if map_detector is None or map_verified else UNKNOWN
            return Evidence(phase,map_id,map_verified=map_verified)
    return Evidence()


def probe_managed_controls(rect,capture,control,calibration=None):
    """Read the button text, not the animated button background or ESC hint."""
    l,t,r,b=rect;w=r-l;h=b-t
    if calibration is not None:
        # Exact user-approved zones; no wide/legacy fallback.
        right=calibration.absolute("lobby.ready",rect)
        left=calibration.absolute("lobby.back",rect)
        if right is None:return Evidence()
        lines=control(capture(right))
        result=phase_from_controls(lines)
        if result.phase!=UNKNOWN:return result
        if left is not None and keys(lines)&(READY_WORDS|MENU_WORDS|SEARCH_WORDS):
            return phase_from_controls(lines,control(capture(left)))
        return Evidence()
    def read(box):
        x,y,u,v=box
        return control(capture((round(l+w*x),round(t+h*y),round(l+w*u),round(t+h*v))))
    # The narrow crops eliminate Ready animation and the adjacent [ESC]
    # caption. Wider crops preserve other locales/scales and longer buttons.
    right=read(READY_BOX)
    if not keys(right)&CONTROL_WORDS:right=read(READY_WIDE)
    evidence=phase_from_controls(right)
    if evidence.phase!="unknown":return evidence
    if keys(right)&(READY_WORDS|MENU_WORDS|SEARCH_WORDS):
        for box in (BACK_BOX,BACK_WIDE,BACK_LEGACY):
            left=read(box)
            if keys(left)&BACK_WORDS:return phase_from_controls(right,left)
    return Evidence()


def probe_calibrated_hud(rect,capture,calibration,features,portrait_detector=None):
    """One approved HUD geometry and two explicitly configured objective ROIs."""
    from dbd_tracker.hook_timers import calibrated_hud_profile
    from dbd_tracker.timeline_hud import calibrated_objectives
    profile=calibrated_hud_profile(calibration,rect)
    if profile is None:return None
    boundary=calibration.absolute("hud.portraits",rect)
    if boundary is None:return None
    image=capture(boundary)
    def local(box):
        return image.crop(tuple(round(v-boundary[i%2]) for i,v in enumerate(box)))
    centres=profile.centres(rect)
    states=[o.state for o in (portrait_detector.read_slots(local,centres,wide=True) if getattr(calibration,"svg_templates",False) else portrait_detector.read_slots(local,centres))] if portrait_detector is not None else [features.read(classify_state,local(core_box(c)))[0] for c in centres]
    if sum(s is not None for s in states)<3 or not any(s in ("free","injured","hooked","downed","carried") for s in states):return None
    if getattr(calibration,"svg_templates",False):
        # Three coherent calibrated portraits are the phase evidence.
        # The digit is handled by the timeline rather than re-read here.
        return Evidence("match")
    objective,_,role=calibrated_objectives(calibration,rect,capture,profile,features=features,read_digit=False)
    # The user explicitly owns portrait positions. If objective regions were
    # not calibrated, three coherent active portraits still establish HUD.
    if objective is not None or all(calibration.absolute(f"hud.{r}.objective",rect) is None for r in ("killer","survivor")):
        return Evidence("match",role=role)
    return None


class PhaseState:
    """Confirm twice; any contradictory/missing evidence opens the fallback."""
    def __init__(self):self.reset()
    def reset(self):
        self.phase=UNKNOWN;self.pending=UNKNOWN;self.hits=0;self.at=-1e9;self.scoreboard_hits=0;self.scoreboard_controls=False
        self.map_id=None;self.map_at=-1e9;self.pending_map=None;self.map_hits=0;self.pending_map_at=-1e9
    def observe(self,evidence,now):
        if now-self.at>12:self.reset()
        elif now-self.at>3:
            self.phase=self.pending=UNKNOWN;self.hits=0
        if now<=self.at:return
        self.at=now
        self.scoreboard_hits=self.scoreboard_hits+1 if evidence.phase=="results" and evidence.scoreboard else 0
        self.scoreboard_controls=evidence.scoreboard and evidence.scoreboard_controls
        if evidence.phase not in PHASES:
            self.phase=self.pending=UNKNOWN;self.hits=0
            return
        if evidence.phase!=self.pending:
            self.phase=UNKNOWN;self.pending=evidence.phase;self.hits=1
        else:self.hits+=1
        if evidence.map_id:
            self.map_hits=self.map_hits+1 if evidence.map_id==self.pending_map and now-self.pending_map_at<=8 else 1
            self.pending_map=evidence.map_id;self.pending_map_at=now
        elif evidence.phase in ("menu","lobby","results") or now-self.pending_map_at>8:
            self.pending_map=None;self.map_hits=0
        if evidence.map_id and self.map_hits>=2 and evidence.phase in ("loading","match"):
            self.map_id=evidence.map_id;self.map_at=now
        if self.hits>=2:
            self.phase=evidence.phase
            if self.phase in ("menu","lobby","results"):self.map_id=None
    def current(self,now):
        return self.phase if 0<=now-self.at<=3 else UNKNOWN
    def scoreboard_visible(self,now):
        return 0<=now-self.at<=8 and (self.scoreboard_hits>=2 or self.scoreboard_controls)

    def streamer_phase(self,now):
        # Exiting a lobby is safe on the first independent positive sample.
        # Entering still requires the regular two-sample confirmation.
        if 0<=now-self.at<=3 and self.pending in PHASES-{"lobby"}:
            return self.pending
        return self.current(now)
    def allows(self,module,now):
        phase=self.current(now)
        return phase==UNKNOWN or phase in ALLOWED[module]


class PhaseController:
    def __init__(self,root,models,find_window,blocked,enabled,profiles,language,broker,pool=None,bridge=None):
        self.root=root;self.models=models;self.find_window=find_window;self.blocked=blocked
        self.enabled=enabled;self.profiles=profiles;self.language=language;self.broker=broker;self.pool=pool
        self.bridge=bridge;self.capture_interval=lambda:.85;self.state=PhaseState() if bridge is None else None;self.game=None;self.generation=0;self.timer=None;self.worker=None;self.closed=False
        self.results=queue.Queue();self.last_scan=-1e9;self.last_map=-1e9;self.features=ExactFeatures()
        self.visual_worker=None;self.last_visual_scan=-1e9;self.visual_features=ExactFeatures()
        self.ocr=None;self.ocr_lang=None;self.ocr_cache=None;self.control_cache=None;self.error=""
        self.map_visit=MapVisit() if bridge is None else None;self.track_maps=lambda:False;self.timeline_maps=lambda:False;self.hud_hint=lambda:None;self.portrait_detector=None;self.map_detector=None;self.scoreboard_detector=None
    def current(self):return self.bridge.current() if self.bridge else self.state.current(time.monotonic())
    def streamer_phase(self):return self.current() if self.bridge else self.state.streamer_phase(time.monotonic())
    def scoreboard_visible(self):return self.current()=="results" if self.bridge else self.state.scoreboard_visible(time.monotonic())
    def allows(self,module):return self.bridge.engine.allows(module) if self.bridge else self.state.allows(module,time.monotonic())
    def map_hint(self):
        if self.bridge:return self.bridge.map_hint()
        return self.map_visit.map_id if self.map_visit.phase in ("loading","match") and 0<=time.monotonic()-self.map_visit.confirmed_at<=30 else None
    def scan_interval(self):
        base=self.capture_interval()
        phase=self.current()
        factor=1.2/.85 if phase in ("match","lobby") else 1.5/.85 if phase=="menu" else 1
        return max(base,min(2.,base*factor))
    def start(self):
        if not self.closed and self.timer is None:
            delay=poll_delay(100,self.last_scan,self.scan_interval(),time.monotonic()) if self.game else 250
            self.timer=self.root.after(delay,self.tick)
    def close(self):
        self.closed=True;self.generation+=1
        if self.state:self.state.reset()
        if self.timer is not None:self.root.after_cancel(self.timer);self.timer=None
        self.ocr=None
    @measured_scan("phase_visual","broker")
    def scan_visual(self,generation,game,profiles):
        """OCR-free gameplay path, including the lobby-to-match transition."""
        from dbd_tracker.timeline_capture import ScanFrame
        def active():return not self.closed and generation==self.generation and self.enabled() and not self.blocked() and self.find_window()==game
        def check():
            if not active():raise CaptureCancelled("Visual phase cancelled")
        try:
            check()
            frame=ScanFrame(game.bbox,None,check,check,lambda:self.broker.capture(
                game,"phase_visual",game.bbox,active,borrow_full=True,include_timestamp=True))
            calibration=getattr(self,"calibration",None)
            evidence=(probe_calibrated_hud(game.bbox,frame.capture,calibration,self.visual_features,self.portrait_detector)
                      if calibration is not None else probe_hud(game.bbox,frame.capture,profiles,self.visual_features,self.portrait_detector))
            if evidence is None:return
            if getattr(calibration,"svg_templates",False):self.last_template_hud=frame.captured_at
            # A final scoreboard may contain portrait-like pixels. Validate
            # only actual HUD candidates rather than scanning rows on blanks.
            if calibration is None and self.scoreboard_detector is not None and self.scoreboard_detector.inspect(
                    frame.capture(game.bbox),frame.captured_at).strong:return
            check()
            self.results.put((generation,frame.captured_at,evidence,""))
        except CaptureCancelled:return
        except Exception as exc:
            if active():self.results.put((generation,time.monotonic(),Evidence(),str(exc)[:120]))

    @measured_scan("phase","broker")
    def scan(self,generation,game,profiles,lang,read_map):
        from dbd_tracker.timeline_capture import ScanFrame,ExactOCR
        from collections import OrderedDict
        now=time.monotonic()
        def active():return not self.closed and generation==self.generation and self.enabled() and not self.blocked() and self.find_window()==game
        def check():
            if not active():raise CaptureCancelled("Phase capture cancelled")
        try:
            check()
            # A missing optional Russian model must not stop visual phase
            # observations or English controls. Upgrade once it is available.
            effective_lang=lang
            if lang=="ru":
                from dbd_tracker.nickname_ocr import request_cyrillic_model
                from pathlib import Path
                if not (Path(self.models)/"cyrillic.onnx").is_file():
                    request_cyrillic_model(self.models)
                    effective_lang="en"
            if self.ocr_lang!=effective_lang:self.ocr=None;self.ocr_cache=None;self.control_cache=None;self.ocr_lang=effective_lang
            if self.ocr_cache is None:self.ocr_cache=OrderedDict();self.control_cache=OrderedDict()
            def engine():
                check()
                if self.ocr is None:self.ocr=Ocr(self.models,effective_lang,self.pool) if self.pool is not None else Ocr(self.models,effective_lang)
                return self.ocr
            if self.broker is None:raise CaptureCancelled("Shared capture unavailable")
            frame=ScanFrame(game.bbox,None,check,check,lambda:self.broker.capture(game,"phase",game.bbox,active,borrow_full=True,include_timestamp=True))
            reader=ExactOCR(engine,check,self.ocr_cache)
            from types import SimpleNamespace
            controls=ExactOCR(lambda:SimpleNamespace(read=engine().read_control),check,self.control_cache)
            evidence=None
            calibration=getattr(self,"calibration",None)
            if calibration is None and self.bridge is not None and self.scoreboard_detector is not None and self.visual_worker is None:
                # The retained scoreboard watcher and this structural check
                # share the detector. A non-candidate with a coherent HUD can
                # establish gameplay without waiting for title/banner OCR.
                structural=self.scoreboard_detector.inspect(frame.capture(game.bbox),frame.captured_at)
                if not structural.candidate:
                    evidence=probe_hud(game.bbox,frame.capture,profiles,self.features,self.portrait_detector)
            if evidence is None:
                max_age=5 if self.bridge is not None else 20
                with (self.pool.guard(lambda:active() and fresh(frame.captured_at,max_age,allow_missing=True),priority=Priority.HIGH,key="phase") if self.pool is not None else nullcontext()):
                    if self.bridge is not None:
                        evidence=probe_managed_controls(game.bbox,frame.capture,controls.read,calibration)
                    else:
                        evidence=probe(game.bbox,frame.capture,reader.read,profiles,self.features,read_map,controls.read,self.track_maps() or self.timeline_maps(),portrait_detector=self.portrait_detector,map_detector=self.map_detector,language=lang)
                if self.bridge is not None and not fresh(frame.captured_at,max_age):return
            if evidence.scoreboard and self.scoreboard_detector is not None:
                structural=self.scoreboard_detector.inspect(frame.capture(game.bbox),frame.captured_at)
                if not structural.accepts(True):evidence=Evidence()
            check();self.results.put((generation,frame.captured_at or now,evidence,""))
        except CaptureCancelled:return
        except Exception as exc:
            self.ocr=None;self.ocr_cache=None;self.control_cache=None
            if active():self.results.put((generation,now,Evidence(),str(exc)[:120]))
        finally:
            if self.closed or not self.enabled():self.ocr=None;self.ocr_cache=None;self.control_cache=None
    def apply_evidence(self,at,evidence,now,error=""):
        if self.bridge:
            self.error=error
            if not error:self.bridge.phase(evidence,at)
            return
        tracking=self.track_maps() or self.timeline_maps()
        age=now-at
        # The phase/HUD clock and banner clock are independent. In particular,
        # a slow OCR result captured during the intro can arrive after the HUD.
        if tracking and not error and evidence.map_id and evidence.phase in ("loading","match") and 0<=age<=20:
            self.map_visit.note_map(evidence.map_id,at,confirmed=evidence.map_verified)
        if not (0<=age<=(20 if evidence.scoreboard else 8 if evidence.phase=="lobby" else 3)
                and (evidence.scoreboard or at>=self.state.at)):
            return
        stamp=now if evidence.scoreboard else at
        self.state.observe(evidence,stamp);self.error=error
        if not tracking:
            self.map_visit.reset();return
        phase=evidence.phase if evidence.scoreboard else self.state.current(stamp)
        if phase=="loading" and self.map_visit.phase=="match" and evidence.map_id:
            # An intro can still be visible after initial HUD acquisition.
            # It is not by itself proof that a second match started.
            return
        if phase=="loading" and evidence.map_id and self.map_visit.phase=="results":
            # A new intro after results invalidates the old map even before
            # we have enough evidence for the replacement.
            self.map_visit.observe(phase,None,stamp)
            self.map_visit.note_map(evidence.map_id,at,confirmed=evidence.map_verified)
        elif phase!="loading" or not evidence.map_id or self.map_visit.phase=="loading":
            self.map_visit.observe(phase,None,stamp)

    def _tick_managed(self):
        self.timer=None
        if self.closed:return
        now=time.monotonic()
        try:
            self.bridge.capture_status(self.broker.service)
            game=self.find_window() if sys.platform=="win32" and self.enabled() and not self.blocked() else None
            if game!=self.game:
                self.game=game;self.generation+=1;self.features=ExactFeatures();self.visual_features=ExactFeatures()
                self.last_scan=self.last_visual_scan=-1e9
            while True:
                try:g,at,evidence,error=self.results.get_nowait()
                except queue.Empty:break
                # The bridge validates actual frame identity and ordering.
                if g==self.generation and game is not None:self.apply_evidence(at,evidence,now,error)
            if not game:return
            calibration=getattr(self,"calibration",None)
            profiles=list(self.profiles()) if calibration is None else []
            has_hud=calibration is None or calibration.absolute("hud.portraits",game.bbox) is not None
            has_controls=calibration is None or calibration.absolute("lobby.ready",game.bbox) is not None
            if has_hud and now-self.last_visual_scan>=self.capture_interval() and not (self.visual_worker and self.visual_worker.is_alive()):
                self.last_visual_scan=now
                self.visual_worker=threading.Thread(target=self.scan_visual,args=(self.generation,game,profiles),daemon=True)
                self.visual_worker.start()
            if not has_controls or self.worker and self.worker.is_alive():return
            if now-self.last_scan<self.scan_interval():return
            self.last_scan=now
            self.worker=threading.Thread(target=self.scan,args=(self.generation,game,profiles,self.language(),False),daemon=True)
            self.worker.start()
        finally:self.start()

    def tick(self):
        if self.bridge:return self._tick_managed()
        self.timer=None
        if self.closed:return
        now=time.monotonic()
        try:
            game=self.find_window() if sys.platform=="win32" and self.enabled() and not self.blocked() else None
            if game!=self.game:
                self.game=game;self.generation+=1;self.state.reset();self.features=ExactFeatures();self.last_scan=-1e9
            if game is None:
                self.state.reset()
                if not self.enabled() and (self.worker is None or not self.worker.is_alive()):self.ocr=None;self.ocr_cache=None;self.control_cache=None
            while True:
                try:g,at,evidence,error=self.results.get_nowait()
                except queue.Empty:break
                if g==self.generation and game is not None:self.apply_evidence(at,evidence,now,error)
            if not game:return
            # A fresh HUD hint accelerates phase detection, but the independent
            # screen scan must still run to discover the final scoreboard.
            hud_at=self.hud_hint()
            if hud_at is not None and 0<=now-hud_at<=1.0 and hud_at>self.state.at and not self.state.scoreboard_visible(now):
                self.state.observe(Evidence("match"),hud_at)
                if self.track_maps() or self.timeline_maps():
                    self.map_visit.observe(self.state.current(hud_at),None,hud_at)
            if self.worker and self.worker.is_alive():return
            interval=self.scan_interval()
            if hud_at is not None and 0<=now-hud_at<=1.0:interval=max(interval,3.)
            if now-self.last_scan<interval:return
            self.last_scan=now
            read_map=(self.state.pending=="loading" or self.state.pending_map is not None or now-self.last_map>=(.85 if (self.track_maps() or self.timeline_maps()) and not self.map_visit.map_id else 2.5)) and self.current()!="match"
            if (self.track_maps() or self.timeline_maps()) and self.current()=="unknown" and self.state.pending=="match":
                read_map=True
            if (self.track_maps() or self.timeline_maps()) and self.state.pending_map and not self.state.map_id:read_map=True
            # The gameplay HUD can appear before the intro text fades. Continue
            # reading the banner briefly even after match confirmation.
            if (self.track_maps() or self.timeline_maps()) and self.current()=="match" and not self.map_visit.map_id:
                entered=self.map_visit.entered_at
                if entered is None or now-entered<=15:
                    read_map=read_map or now-self.last_map>=2.5
            if read_map:self.last_map=now
            self.worker=threading.Thread(target=self.scan,args=(self.generation,game,list(self.profiles()),self.language(),read_map),daemon=True)
            self.worker.start()
        finally:self.start()
