"""Private, opt-in HUD timers driven exclusively by visible screen pixels."""
from dataclasses import dataclass, asdict, field
from pathlib import Path
from functools import lru_cache
from dbd_tracker.performance_monitor import measured_scan
import json
import math
import queue
import sys
import threading
import time
from dbd_tracker.capture_rates import poll_delay
import numpy as np
from PIL import Image
from dbd_tracker.map_overlay import atomic_bytes
from dbd_tracker.capture_broker import CaptureCancelled
from dbd_tracker.recognition_cache import ExactFeatures
from dbd_tracker.recognition.detectors.portraits import PortraitReading,wound_box
from dbd_tracker.hook_stage import HookStageTracker, HookFace, bar_box, read_hook_bar

ROLES=("killer","survivor")
STATES=("free","hooked","downed","carried","dead","injured","escaped","sacrificed")
from dbd_tracker.game_mechanics import EFFECT_SECONDS
DS_SECONDS=EFFECT_SECONDS["potential_will_to_live"]
ENDURANCE_SECONDS=EFFECT_SECONDS["unhook_endurance"]
SAMPLE_INTERVAL=.15
FADE_SECONDS=.20

@dataclass(frozen=True)
class TimerFace:
    remaining:float
    opacity:float=1.

def timer_face(remaining):
    """Visual-only expiry; cancellations must pass None, not zero."""
    if remaining>0:return TimerFace(remaining)
    if -FADE_SECONDS<remaining<=0:
        return TimerFace(0.,max(0.,1.+remaining/FADE_SECONDS))
    return None

PRESET_PATH=Path(__file__).resolve().parents[1]/"assets"/"hud-state-signatures.json"

@dataclass(frozen=True)
class HudProfile:
    # The first portrait's centre, icon diameter (relative to height), and row pitch.
    x:float
    y:float
    diameter:float
    pitch:float

    @classmethod
    def from_box(cls,box,width,height):
        x0,y0,x1,y1=box
        diameter=x1-x0
        pitch=(y1-y0-diameter)/3
        if not (width>0 and height>0 and diameter>=16 and pitch>=diameter*.75
                and 0<=x0<x1<=width and 0<=y0<y1<=height):
            raise ValueError("Select all four portraits, excluding player names.")
        return cls((x0+diameter/2)/width,(y0+diameter/2)/height,diameter/height,pitch/height)

    def centres(self,rect):
        l,t,r,b=rect; w=r-l; h=b-t
        d=self.diameter*h
        return [(l+self.x*w,t+(self.y+i*self.pitch)*h,d) for i in range(4)]

    def box(self,rect):
        c=self.centres(rect)
        x,y,d=c[0];_,last,_=c[-1]
        return (round(x-d/2),round(y-d/2),round(x+d/2),round(last+d/2))

    @classmethod
    def load(cls,raw):
        try:
            p=cls(**{k:float(raw[k]) for k in ("x","y","diameter","pitch")})
            if not all(math.isfinite(v) for v in asdict(p).values()):return None
            if not (.005<=p.diameter<=.2 and p.diameter*.75<=p.pitch<=.25 and
                    0<p.x<1 and p.y>=p.diameter/2 and p.y+3*p.pitch+p.diameter/2<=1):return None
            return p
        except (TypeError,ValueError,KeyError):return None

def suggested_profile():
    # Normalized placement from a standard 16:9 killer HUD; adjust once per role.
    return HudProfile(.05859375,.48090278,.06597222,.07291667)

def suggested_profiles(rect):
    """Uncalibrated left/bottom anchored HUD hypotheses; pixels remain square."""
    l,t,r,b=rect
    w,h=r-l,b-t
    if min(w,h)<=0:return [suggested_profile()]
    base=suggested_profile()
    x=base.x*(16/9)*h/w
    # Anchor around the objective area near the bottom of the HUD.
    anchor=.84
    return [HudProfile(x*f,anchor+(base.y-anchor)*f,base.diameter*f,base.pitch*f)
            for f in (1.,.85,1.15,.7,1.3)
            if 0<x*f<1 and anchor+(base.y-anchor)*f>0]


def adjust_box(box,handle,dx,dy,width,height):
    """Move the existing frame or resize any of its eight handles."""
    x0,y0,x1,y1=box
    if handle=="move":
        dx=max(-x0,min(dx,width-x1));dy=max(-y0,min(dy,height-y1))
        return x0+dx,y0+dy,x1+dx,y1+dy
    if not handle:return tuple(box)
    if "w" in handle:x0=max(0,min(x1-16,x0+dx))
    if "e" in handle:x1=min(width,max(x0+16,x1+dx))
    if "n" in handle:y0=max(0,min(y1-52,y0+dy))
    if "s" in handle:y1=min(height,max(y0+52,y1+dy))
    # Portrait circles cannot exceed four evenly spaced rows.
    if y1-y0<(x1-x0)*3.25:
        if "n" in handle or "s" in handle:
            if "n" in handle:y0=max(0,y1-(x1-x0)*3.25)
            else:y1=min(height,y0+(x1-x0)*3.25)
        else:
            if "w" in handle:x0=x1-(y1-y0)/3.25
            else:x1=x0+(y1-y0)/3.25
    try:HudProfile.from_box((x0,y0,x1,y1),width,height)
    except ValueError:return tuple(box)
    return x0,y0,x1,y1

def core_box(centre):
    x,y,d=centre
    # Keep our ring, bottom badge and left endurance indicator out of detection.
    half=d*.31
    return round(x-half),round(y-half),round(x+half),round(y+half)

# Reuse geometry and accumulate all 16 histograms in one NumPy operation.
_YY,_XX=np.ogrid[:36,:36]
_HUD_CIRCLE=(_XX-17.5)**2+(_YY-17.5)**2<=16**2
_HIST_OFFSETS=((_YY//9)*4+(_XX//9))*8

def descriptor(image):
    """Coarse gradient histogram. Same 128-dimensional feature as before."""
    gray=np.asarray(image.convert("L").resize((36,36),Image.Resampling.BILINEAR),dtype=np.float32)
    if gray.std()<8:return None
    gy,gx=np.gradient(gray);magnitude=np.hypot(gx,gy)
    magnitude[~_HUD_CIRCLE]=0
    angle=(np.arctan2(gy,gx)+np.pi)%np.pi
    bins=np.minimum(7,(angle*8/np.pi).astype(int))
    hist=np.bincount((bins+_HIST_OFFSETS).ravel(),weights=magnitude.ravel(),minlength=128).reshape(16,8)
    hist/=np.sqrt(np.sum(hist*hist,axis=1,keepdims=True))+1e-6
    vec=hist.ravel().astype(np.float32)
    norm=np.linalg.norm(vec)
    return vec/norm if norm>.01 else None

def similarity(a,b):
    return float(np.dot(a,b)) if a is not None and b is not None else -1.

@lru_cache(maxsize=1)
def builtin_references():
    """Coarse numerical features derived from the user's provided HUD example."""
    try:
        data=json.loads(PRESET_PATH.read_text(encoding="utf-8"))
        if data.get("version")!=1:return {}
        result={}
        for state,rows in data.get("references",{}).items():
            if state not in STATES:continue
            values=np.asarray(rows,dtype=np.float32)
            if values.ndim==2 and values.shape[1]==128 and len(values) and np.isfinite(values).all():
                result[state]=values/np.maximum(np.linalg.norm(values,axis=1,keepdims=True),1e-6)
        return result
    except (OSError,ValueError,TypeError):return {}

@dataclass(frozen=True)
class HudObservation:
    vector:object
    portrait:bool=False
    symbol:bool=False
    state_hint:tuple|None=None

def observe_icon(image):
    vec=descriptor(image)
    if vec is None:return HudObservation(None)
    rgb=np.asarray(image.convert("RGB").resize((36,36),Image.Resampling.BILINEAR),dtype=np.float32)
    rgb=rgb[_HUD_CIRCLE]
    r,g,b=rgb.T;light=rgb.mean(1);sat=rgb.max(1)-rgb.min(1)
    white=float(((light>max(110,float(np.median(light))+38))&(sat<35)).mean())
    warm=float(((r>g*1.10)&(g>b*1.025)&(g>50)&(r<g*2.4)&(sat>13)&(sat<120)).mean())
    # A portrait is usually textured and chromatic. A bright, pale status
    # glyph is not a positive portrait observation, even when the hook vanished.
    portrait=white<.045 and warm>.09 and light.std()>12
    return HudObservation(vec,bool(portrait),bool(white>=.055))

def timer_icon(image):
    # The timeline has a second reference bank and checks the hook/skull
    # silhouette. Reuse that evidence instead of running a weaker classifier.
    from dbd_tracker.timeline_hud import classify_state
    obs=observe_icon(image)
    return HudObservation(obs.vector,obs.portrait,obs.symbol,classify_state(image,obs))


def score_bank(vec,rows):
    if vec is None or len(rows)==0:return -1.
    return float(np.max(np.einsum("ij,j->i",np.asarray(rows,dtype=np.float32),vec,optimize=False)))

def classify_observation(observation,refs,baseline=()):
    if not isinstance(observation,HudObservation):
        return classify(observation,refs,baseline)
    vec=observation.vector
    if vec is None:return None,0.
    scores={name:score_bank(vec,refs.get(name,())) for name in STATES}
    scores["free"]=max(scores["free"],score_bank(vec,baseline))
    # Hook identification is explicit and wins over the generic portrait heuristic.
    h=scores["hooked"]
    if h>=.75 and h-max(v for k,v in scores.items() if k!="hooked")>=.045:
        return "hooked",h
    ranked=sorted(scores,key=scores.get,reverse=True)
    best,runner=ranked[:2]
    if best!="hooked" and scores[best]>=.81 and scores[best]-scores[runner]>=.045:
        # An unfamiliar status glyph must not masquerade as a portrait.
        if best!="free" or not observation.symbol or scores[best]>=.90:
            return best,scores[best]
    if observation.portrait and not observation.symbol and h<.72:
        return "free",max(.72,scores["free"])
    return None,max(scores.values())

def merged_hud_references(local=None):
    from dbd_tracker.timeline_hud import references
    stock=builtin_references();extra=references();local=local or {}
    return {name:np.asarray([*local.get(name,()),*stock.get(name,()),*extra.get(name,())],dtype=np.float32) for name in STATES}

def classify_live_icon(observation,refs,baseline=()):
    name,confidence=classify_observation(observation,refs,baseline)
    if isinstance(observation,HudObservation) and observation.state_hint:
        hint,certainty=observation.state_hint
        if hint is not None and ((name is None and certainty>=.77) or
                (name in ("free","injured") and hint=="injured" and certainty>=.82) or
                (hint in ("hooked","sacrificed") and name in ("hooked","sacrificed") and certainty>=.77) or
                (hint=="hooked" and observation.symbol and not observation.portrait and certainty>=.84) or
                (hint=="dead" and certainty>=.90)):
            return hint,certainty
    return name,confidence


@dataclass
class TimerSettings:
    ds:bool=False
    endurance:bool=False
    revive_endurance:bool=True
    hook_stage:bool=False
    delay:float=0.
    timing_version:int=2
    scale:int=100
    opacity:int=90
    profile_mode:str="auto"
    profiles:dict=field(default_factory=dict)
    references:dict=field(default_factory=lambda:{name:[] for name in STATES})

    @classmethod
    def load(cls,path):
        cfg=cls()
        try:
            raw=json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(raw,dict):return cfg
        except (OSError,ValueError):return cfg
        for key in ("ds","endurance","revive_endurance","hook_stage"):
            if type(raw.get(key)) is bool:setattr(cfg,key,raw[key])
        for key,lo,hi in (("delay",-2,4),("scale",70,130),("opacity",30,100)):
            v=raw.get(key)
            if type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi:setattr(cfg,key,v)
        # Legacy default was an unconditional 2s wait. Preserve custom
        # corrections, but migrate that old default to zero.
        if raw.get("timing_version")!=2 and cfg.delay==2:cfg.delay=0.
        if raw.get("profile_mode") in ("auto",*ROLES):cfg.profile_mode=raw["profile_mode"]
        profiles=raw.get("profiles",{})
        if isinstance(profiles,dict):
            for role in ROLES:
                if p:=HudProfile.load(profiles.get(role)):cfg.profiles[role]=p
        refs=raw.get("references",{})
        if isinstance(refs,dict):
            for name in STATES:
                rows=refs.get(name,[])
                if not isinstance(rows,list):continue
                for v in rows[:32]:
                    try:
                        a=np.asarray(v,dtype=np.float32)
                        if a.shape==(128,) and np.isfinite(a).all() and np.linalg.norm(a)>.01:
                            cfg.references[name].append((a/np.linalg.norm(a)).tolist())
                    except (ValueError,TypeError,OverflowError):pass
        return cfg

    def save(self,path):
        p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
        atomic_bytes(p,json.dumps(asdict(self),ensure_ascii=False,separators=(",",":")).encode())

    @property
    def enabled(self):return self.ds or self.endurance or self.hook_stage

    def add_sample(self,state,image):
        if state not in STATES:raise ValueError("Unknown state")
        d=descriptor(image)
        if d is None:raise ValueError("No visible icon")
        refs=self.references[state]
        if not any(similarity(d,np.asarray(v))>.995 for v in refs):
            refs.append(d.tolist());del refs[:-32]

def classify(vec,refs,baseline=()):
    if vec is None:return None,0.
    scores={name:score_bank(vec,refs.get(name,())) for name in STATES}
    scores["free"]=max(scores["free"],score_bank(vec,baseline))
    ranked=sorted(scores,key=scores.get,reverse=True)
    best,runner=ranked[:2];score=scores[best]
    if score>=.84 and score-scores[runner]>=.045:return best,score
    return None,score

@dataclass
class Slot:
    stable:str|None=None
    pending:str|None=None
    hits:int=0
    armed:bool=False
    last_hook:float=0.
    revive_armed:bool=False
    last_downed:float=0.
    end_source:str|None=None
    hook_clock:HookStageTracker=field(default_factory=HookStageTracker)
    ds_start:float=0.
    end_start:float=0.
    # Avoid using an unknown icon as a new reference immediately before hooking.
    baseline:list=field(default_factory=list)
    pending_since:float=0.
    last_sample:float|None=None
    transition_uncertain:bool=False
    strong_pending:bool=False

    def reset(self):
        self.stable=self.pending=None;self.hits=0;self.armed=False;self.last_hook=0
        self.revive_armed=False;self.last_downed=0.;self.end_source=None;self.hook_clock.reset()
        self.ds_start=self.end_start=0;self.baseline.clear();self.pending_since=0.;self.last_sample=None;self.transition_uncertain=False;self.strong_pending=False

    def observe(self,name,now,delay,vec=None,*,revive_endurance=False,strong=False):
        if self.last_sample is not None and now<=self.last_sample:return False
        self.last_sample=now
        if name=="hooked":self.last_hook=now;self.transition_uncertain=False
        elif self.armed and now-self.last_hook>4 and not (name in ("free","injured") and self.pending in ("free","injured") and self.pending_since-self.last_hook<=4):self.armed=False
        if name=="downed":
            self.last_downed=now;self.transition_uncertain=False
        elif (name in ("hooked","carried","dead","escaped","sacrificed")
              or now-self.last_downed>4):
            self.revive_armed=False
        if not revive_endurance:self.revive_armed=False
        if name is None:
            self.pending=None;self.hits=0;self.pending_since=0.;self.transition_uncertain=True;self.strong_pending=False
            if self.armed and now-self.last_hook>4:self.armed=False
            return False
        # Injury/healthy portraits can alternate around the animation;
        # both indicate a release from the same confirmed hook.
        compatible=self.armed and name in ("free","injured") and self.pending in ("free","injured")
        if name!=self.pending and not compatible:
            self.pending=name;self.hits=1;self.pending_since=now;self.strong_pending=strong
        else:
            self.pending=name;self.hits=min(3,self.hits+1);self.strong_pending=self.strong_pending and strong
        fast_release=(self.strong_pending and not self.transition_uncertain and
                      (self.armed and name in ("free","injured") or self.revive_armed and name=="injured"))
        if self.hits<(2 if fast_release or (name=="hooked" and strong) else 3):return False
        if name=="free" and vec is not None and len(self.baseline)<3 and not any(similarity(vec,b)>.98 for b in self.baseline):
            self.baseline.append(vec)
        if name==self.stable and not (name=="hooked" and not self.armed) and not (
                name=="downed" and revive_endurance and not self.revive_armed):return False
        previous=self.stable
        self.stable=name
        if name=="hooked":
            self.armed=True;self.ds_start=self.end_start=0.;self.end_source=None
        elif name in ("free","injured") and self.armed and self.pending_since-self.last_hook<=4:
            # Estimate the transition between the last hook and first
            # matching portrait, never from the third confirming frame.
            # Across a long/ambiguous gap keep the first observed frame.
            first=self.pending_since
            span=first-self.last_hook
            onset=first-span/2 if not self.transition_uncertain and 0<=span<=1.25 else first
            self.armed=False;self.revive_armed=False
            self.ds_start=self.end_start=onset+delay;self.end_source="unhook";return True
        elif name=="injured" and previous=="downed" and self.revive_armed:
            first=self.pending_since
            span=first-self.last_downed
            onset=first-span/2 if not self.transition_uncertain and 0<=span<=1.25 else first
            self.revive_armed=False;self.end_start=onset+delay;self.end_source="revive"
            return True
        elif name in ("carried","dead","escaped","sacrificed"):
            self.armed=False;self.ds_start=self.end_start=0.;self.end_source=None
        elif name=="downed":
            self.armed=False;self.end_start=0.;self.end_source=None
            self.revive_armed=revive_endurance
        else:self.revive_armed=False
        return False

    def values(self,now,cfg):
        def remaining(start,duration,enabled):
            if not enabled or start<=0 or now<start:return 0.
            return max(0.,duration-(now-start))
        return remaining(self.ds_start,DS_SECONDS,cfg.ds),remaining(self.end_start,ENDURANCE_SECONDS,cfg.endurance and (self.end_source!="revive" or cfg.revive_endurance))

    def apply_confirmed(self,transition,delay,*,revive_endurance=False):
        """Consume a core transition, never infer a release from local pixels."""
        name=transition.state;old=self.stable;self.stable=name
        self.armed=name=="hooked";self.revive_armed=name=="downed" and revive_endurance
        if transition.kind=="unhook":
            self.ds_start=self.end_start=transition.at+delay;self.end_source="unhook"
        elif transition.kind=="recovered" and revive_endurance and name=="injured":
            self.end_start=transition.at+delay;self.end_source="revive"
        elif name in ("hooked","carried","dead","escaped","sacrificed","disconnected"):
            self.ds_start=self.end_start=0.;self.end_source=None
        elif name=="downed":
            self.end_start=0.;self.end_source=None
        elif transition.kind=="observed" and old!=name:
            self.ds_start=self.end_start=0.;self.end_source=None
        if name!="hooked":self.hook_clock.reset()

    def visual_values(self,now,cfg):
        # A normal expiry fades for 200 ms. Disabled, pending and cancelled
        # timers disappear immediately and never fabricate a new countdown.
        def face(start,duration,enabled):
            if not enabled or start<=0 or now<start:return None
            return timer_face(duration-(now-start))
        return face(self.ds_start,DS_SECONDS,cfg.ds),face(self.end_start,ENDURANCE_SECONDS,cfg.endurance and (self.end_source!="revive" or cfg.revive_endurance))


class TimerController:
    def __init__(self,root,home,find_window,blocked=lambda:False,capture_broker=None):
        self.root=root;self.path=Path(home)/"overlays"/"hook-timers.json"
        self.settings=TimerSettings.load(self.path)
        self.find_window=find_window;self.blocked=blocked;self.capture_broker=capture_broker;self.phase=lambda:"unknown";self.capture_interval=lambda:SAMPLE_INTERVAL
        self.slots={role:[Slot() for _ in range(4)] for role in ROLES}
        self.active=None;self.match_id=None;self.generation=0;self.suspended=False;self.error=""
        self.worker=None;self.last_scan=0.;self.last_render=-1e9;self.timer=None;self.closed=False
        self.results=queue.Queue();self.window=None;self.last_game=None;self.last_seen=0.
        self.preview_slot=None;self.preview_until=0.;self.preview_hook=False;self.calibrating=False
        self.status="waiting" if self.settings.enabled else "disabled"
        self.last_states={role:[None]*4 for role in ROLES}
        self.on_release=lambda *args:None
        self.portrait_detector=None
        self.portrait_tracking=lambda: self.settings.enabled
        self._reference_cache=None;self.hud_misses=0;self.hud_last_seen=None;self.last_sample_at=None;self.features=ExactFeatures();self.auto_profile=None

    def save(self,reset=False):
        self.settings.save(self.path)
        self._reference_cache=None
        if self.portrait_detector is not None:self.portrait_detector.set_references(self.settings.references)
        if reset:self.finish_match()
        self.error=""

    def finish_match(self):
        self.generation+=1;self.active=None;self.match_id=None;self.preview_until=0.;self.last_game=None;self.hud_misses=0;self.hud_last_seen=None;self.last_sample_at=None;self.features=ExactFeatures()
        self.last_states={role:[None]*4 for role in ROLES};self.auto_profile=None
        for slots in self.slots.values():
            for slot in slots:slot.reset()
        if self.window:self.window.hide()

    def toggle_visibility(self):
        self.suspended=not self.suspended;self.generation+=1;self.preview_until=0.
        if self.suspended and self.window:self.window.hide()

    def start(self):
        if self.timer is None and not self.closed:self.timer=self.root.after(50,self.tick)

    def close(self):
        self.closed=True;self.generation+=1
        if self.timer is not None:
            try:self.root.after_cancel(self.timer)
            except Exception:pass
            self.timer=None
        if self.window:self.window.destroy();self.window=None

    def preview(self,slot,role,hook=False):
        self.preview_slot=(slot,role);self.preview_hook=hook;self.preview_until=time.monotonic()+8

    def _has_active_timer(self,now):
        if self.active not in self.slots:return False
        return any(slot.armed or (self.settings.endurance and self.settings.revive_endurance and slot.revive_armed)
                   or (self.settings.ds and slot.ds_start>0 and now<slot.ds_start+DS_SECONDS)
                   or (self.settings.endurance and slot.end_start>0 and now<slot.end_start+ENDURANCE_SECONDS)
                   for slot in self.slots[self.active])

    def _profiles(self,now=None):
        p=dict(self.settings.profiles)
        if self.auto_profile:
            role,profile=self.auto_profile;p[role]=profile
            if self.settings.profile_mode=="auto" or role==self.settings.profile_mode:return {role:profile}
        if self.settings.profile_mode!="auto":
            role=self.settings.profile_mode;return {role:p[role]} if role in p else {}
        if now is None:now=time.monotonic()
        return {self.active:p[self.active]} if self.active in p and self._has_active_timer(now) else dict(p)

    def _discover_profile(self,shot,region,rect,profiles):
        from dbd_tracker.timeline_hud import hud_objectives,fractional_crop
        refs=self._reference_cache or merged_hud_references(self.settings.references)
        def crop(box):return shot.crop(tuple(round(v-region[i%2]) for i,v in enumerate(box)))
        candidates=list(dict.fromkeys([*profiles.values(),*suggested_profiles(rect)]))
        choices=[]
        for p in candidates:
            centres=p.centres(rect)
            if self.portrait_detector is not None:
                icons=list(self.portrait_detector.read_slots(crop,centres,with_wounds=True))
                states=[(o.state,o.strength) for o in icons]
            else:
                icons=[self.features.read(timer_icon,crop(core_box(c))) for c in centres]
                states=[classify_live_icon(o,refs) for o in icons]
            count=sum(name is not None for name,_ in states)
            if count<3:continue
            x,y,d=centres[-1]
            obj,_,role=hud_objectives(crop,x,y,d,with_role=True,features=self.features,read_digit=False,
                alternate_crop=lambda box:fractional_crop(shot,tuple(v-region[i%2] for i,v in enumerate(box))))
            if not obj:continue
            selected=self.settings.profile_mode if self.settings.profile_mode in ROLES else role if role in ROLES else next((r for r,p0 in profiles.items() if p0==p),"survivor")
            score=(count,sum(c for name,c in states if name is not None),p in profiles.values())
            choices.append((score,selected,p,icons))
        if not choices:return None
        _,role,profile,icons=max(choices,key=lambda row:row[0])
        return role,profile,icons

    @measured_scan("timers","capture_broker")
    def _scan(self,generation,game,profiles):
        try:
            if generation!=self.generation or self.blocked() or self.find_window()!=game:return
            managed=bool(getattr(self,"state_bridge",None))
            discover=not profiles or (managed and self.auto_profile is None and self.active is None) or (self.hud_misses>=3 and (managed or not self._has_active_timer(time.monotonic())))
            centres={role:p.centres(game.bbox) for role,p in profiles.items()}
            boxes={role:[core_box(c) for c in cs] for role,cs in centres.items()}
            bar_boxes={role:[bar_box(c) for c in cs] for role,cs in centres.items()} if self.settings.hook_stage else {}
            l,t,r,b=game.bbox
            flat=[box for group in boxes.values() for box in group]
            flat.extend(box for group in bar_boxes.values() for box in group)
            if self.portrait_detector is not None:
                flat.extend(wound_box(c) for cs in centres.values() for c in cs)
            if discover:
                for profile in dict.fromkeys([*profiles.values(),*suggested_profiles(game.bbox)]):
                    cs=profile.centres(game.bbox);x,y,d=cs[-1]
                    flat.append((round(x-d*.75),round(cs[0][1]-d*.6),round(x+d*2.45),round(y+d*1.8)))
            region=(max(l,min(v[0] for v in flat)),max(t,min(v[1] for v in flat)),
                    min(r,max(v[2] for v in flat)),min(b,max(v[3] for v in flat)))
            if region[0]>=region[2] or region[1]>=region[3]:return
            def active():return not self.closed and (self.portrait_tracking() if managed else self.settings.enabled) and (self.phase()=="match" if managed else self.phase()!="results") and generation==self.generation and not self.blocked() and self.find_window()==game
            if self.capture_broker is None:raise CaptureCancelled("Shared capture unavailable")
            shot,_,captured_at=self.capture_broker.capture(game,"timers",region,active,include_timestamp=True)
            if generation!=self.generation or self.blocked() or self.find_window()!=game:return
            # Identical calibrated layouts share features, but slots retain their own state.
            features=self.features
            def cropped(box):return shot.crop((box[0]-region[0],box[1]-region[1],box[2]-region[0],box[3]-region[1]))
            if discover:
                detected=self._discover_profile(shot,region,game.bbox,profiles)
                if detected:
                    role,profile,icons=detected
                    if self.settings.hook_stage:
                        icons=[(icon,features.read(read_hook_bar,cropped(bar_box(c)))) for icon,c in zip(icons,profile.centres(game.bbox))]
                    self.results.put((generation,{role:icons},"",captured_at,(role,profile)));return
                if not profiles:
                    self.results.put((generation,{},"",captured_at));return
            if self.portrait_detector is not None:
                unique={c:self.portrait_detector.read_slot(cropped,c,with_wounds=True)
                        for c in dict.fromkeys(c for cs in centres.values() for c in cs)}
                result={role:[unique[c] for c in cs] for role,cs in centres.items()}
            else:
                unique={bbox:features.read(timer_icon,cropped(bbox))
                        for bbox in dict.fromkeys(box for group in boxes.values() for box in group)}
                result={role:[unique[bbox] for bbox in group] for role,group in boxes.items()}
            if bar_boxes:
                readings={bbox:features.read(read_hook_bar,cropped(bbox))
                          for bbox in dict.fromkeys(box for group in bar_boxes.values() for box in group)}
                result={role:[(icon,readings[bbox]) for icon,bbox in zip(icons,bar_boxes[role])]
                        for role,icons in result.items()}
            self.results.put((generation,result,"",captured_at))
        except CaptureCancelled:return
        except Exception as exc:self.results.put((generation,{},str(exc)[:150],time.monotonic()))

    def _observe(self,result,now):
        if self._reference_cache is None:
            self._reference_cache=merged_hud_references(self.settings.references)
        refs=self._reference_cache
        choices=[];releases=[]
        for role,vecs in result.items():
            slots=self.slots[role];score=0.
            bars=[v[1] if isinstance(v,tuple) and len(v)==2 else None for v in vecs]
            vecs=[v[0] if isinstance(v,tuple) and len(v)==2 else v for v in vecs]
            classified=[]
            for slot,observation in zip(slots,vecs):
                name,confidence=(observation.state,observation.strength) if isinstance(observation,PortraitReading) else classify_live_icon(observation,refs,slot.baseline)
                classified.append((name,confidence))
            coherent=sum(name is not None for name,_ in classified)>=2
            for i,(slot,observation,(name,confidence)) in enumerate(zip(slots,vecs,classified)):
                self.last_states[role][i]=name
                vec=observation.vector if isinstance(observation,HudObservation) else None if isinstance(observation,PortraitReading) else observation
                released=slot.observe(name if coherent else None,now,self.settings.delay,vec,
                             revive_endurance=self.settings.endurance and self.settings.revive_endurance,
                             strong=(isinstance(observation,PortraitReading) and name is not None and confidence>=.90) or
                              (isinstance(observation,HudObservation) and observation.state_hint is not None and confidence>=.90 and observation.state_hint[0]==name) or (name=="hooked" and bars[i] is not None and confidence>=.75))
                if released:
                    releases.append((role,i,slot.end_source,slot.pending_since,name,confidence))
                if self.settings.hook_stage and coherent and slot.stable=="hooked" and (name=="hooked" or bars[i] is not None):
                    slot.hook_clock.observe(bars[i],now)
                elif self.settings.hook_stage and slot.stable=="hooked" and (not coherent or name is None or name=="hooked"):
                    slot.hook_clock.observe(None,now)
                else:slot.hook_clock.reset()
                if coherent and ((name=="hooked" and slot.stable=="hooked") or
                                 (name=="downed" and slot.stable=="downed" and slot.revive_armed)):
                    score=max(score,confidence)
            if score:choices.append((score,role))
        if (self.active is None or not self._has_active_timer(now)) and choices:
            choices.sort(reverse=True)
            if len(choices)==1 or choices[0][0]-choices[1][0]>=.035:
                self.active=choices[0][1]
            else:
                # Identical role layouts are equivalent; do not guess between distinct ones.
                geometry={**self.settings.profiles,**({self.auto_profile[0]:self.auto_profile[1]} if self.auto_profile else {})}
                a,b=(geometry[r] for _,r in choices[:2])
                if abs(a.x-b.x)<.005 and abs(a.y-b.y)<.005 and abs(a.diameter-b.diameter)<.005 and abs(a.pitch-b.pitch)<.005:
                    self.active=choices[0][1]
        if self.active is None and self.settings.profile_mode in result:
            self.active=self.settings.profile_mode
        geometry={**self.settings.profiles,**({self.auto_profile[0]:self.auto_profile[1]} if self.auto_profile else {})}
        for role,i,kind,at,name,confidence in releases:
            if role==self.active and self.last_game is not None and role in geometry:
                try:self.on_release(self.last_game,geometry[role],i,kind,at,now,name,confidence)
                except Exception:pass # optional timeline cannot suppress a live countdown
        # A stray portrait-like patch on a menu is not evidence of a HUD.
        # Only a coherent layout renews the lease; one missing frame is harmless.
        roles=(self.active,) if self.active in result else result
        visible=any(sum(s is not None for s in self.last_states[role])>=2 for role in roles)
        if visible:self.hud_last_seen=now;self.hud_misses=0
        else:self.hud_misses=min(3,self.hud_misses+1)

    def expire_missing_hud(self,now):
        if self.hud_last_seen is None:return
        # Respect the configured rate on slower machines, including OCR/capture stalls.
        if now-self.hud_last_seen>=max(2.5,3*self.capture_interval()):
            if getattr(self,"state_bridge",None):
                # HUD absence is not a match boundary. Preserve confirmed
                # countdowns and reacquire geometry when observations resume.
                self.hud_misses=max(3,self.hud_misses)
            else:self.finish_match()

    def _observe_managed(self,result,now):
        """Submit one fixed, trusted HUD layout to the state owner."""
        profiles=self._profiles(now)
        role=self.active
        if role not in result:
            # Profile discovery may fail when the objective counter is
            # obscured, even though the calibrated four-slot HUD is coherent.
            def coherent(items):
                readings=[v[0] if isinstance(v,tuple) else v for v in items]
                return len(readings)==4 and sum(isinstance(v,PortraitReading) and v.state is not None
                    and v.strength>=(.72 if v.state=="free" else .80) for v in readings)>=3
            candidates=[r for r,items in result.items() if r in profiles and coherent(items)]
            session=self.state_bridge.engine.snapshot().session
            preferred=self.settings.profile_mode if self.settings.profile_mode in ROLES else session.role.value if session else ""
            if preferred in candidates:role=self.active=preferred
            elif len(candidates)==1:role=self.active=candidates[0]
            elif candidates and len({profiles[r] for r in candidates})==1:
                role=self.active=candidates[0]
        if role not in profiles:
            self.hud_misses=min(3,self.hud_misses+1);return
        items=result.get(role,(PortraitReading(None,0.),)*4)
        if len(items)!=4:return
        readings=tuple(v[0] if isinstance(v,tuple) and len(v)==2 else v for v in items)
        bars=tuple(v[1] if isinstance(v,tuple) and len(v)==2 else None for v in items)
        if not all(isinstance(v,PortraitReading) for v in readings):return
        self._portrait_bars=bars
        # Geometry (not role guesses or pixel data) binds consecutive frames.
        layout=profiles[role]
        self.state_bridge.engine.observe_portraits(getattr(now,"stamp",None),layout,readings)

    def apply_portraits(self,event):
        """Owner-thread subscriber; only presentation/countdown state lives here."""
        result=event.result;role=self.active
        if role not in self.slots:return
        if self.match_id!=event.match_id:
            for slots in self.slots.values():
                for slot in slots:slot.reset()
            self.match_id=event.match_id
        slots=self.slots[role];bars=getattr(self,"_portrait_bars",(None,)*4)
        for t in result.transitions:
            slots[t.slot].apply_confirmed(t,self.settings.delay,
                revive_endurance=self.settings.endurance and self.settings.revive_endurance)
        for i,(slot,r,stable) in enumerate(zip(slots,result.readings,result.states)):
            self.last_states[role][i]=r.state
            if stable!=slot.stable:
                # Reacquired presentation state: no event or countdown replay.
                slot.stable=stable;slot.armed=stable=="hooked"
                slot.ds_start=slot.end_start=0.;slot.end_source=None
            if self.settings.hook_stage and stable=="hooked":
                slot.hook_clock.observe(bars[i] if result.coherent and r.state=="hooked" else None,event.at)
            else:slot.hook_clock.reset()
        if result.coherent:self.hud_last_seen=event.at;self.hud_misses=0
        else:self.hud_misses=min(3,self.hud_misses+1)


    def scan_interval(self,now):
        if self.error:return max(1.,self.capture_interval())
        if self.hud_misses>=3 and not self._has_active_timer(now):return max(.60,self.capture_interval())
        return self.capture_interval()

    def tick(self):
        self.timer=None
        if self.closed:return
        now=time.monotonic();game=None;render=None;profiles={};ready=False
        try:
            phase=self.phase()
            hud_recent=self.hud_last_seen is not None and now-self.hud_last_seen<max(1.5,3*self.capture_interval())
            if phase=="results" and (self.last_game is not None or self.active is not None):self.finish_match()
            while True:
                try:generation,result,error,captured_at,*discovered=self.results.get_nowait()
                except queue.Empty:break
                if generation!=self.generation or phase=="results":continue
                if error:
                    # Errors may precede capture and therefore have no stamp.
                    # Keep confirmed states, but retry profile acquisition.
                    self.error=error;self.hud_misses=min(3,self.hud_misses+1)
                    continue
                if getattr(self,"state_bridge",None) and (phase!="match" or not self.state_bridge.valid_live(captured_at)):continue
                if phase not in ("unknown","match") and not hud_recent and not discovered:
                    self.hud_misses=max(3,self.hud_misses);continue
                if not 0<=time.monotonic()-captured_at<=max(2.5,3*self.capture_interval()):continue
                if self.last_sample_at is not None and captured_at<=self.last_sample_at:continue
                self.last_sample_at=captured_at;self.error=error
                if discovered:
                    role,profile=discovered[0]
                    old=self._profiles(now).get(role)
                    if old!=profile or self.active not in (None,role):
                        for slots in self.slots.values():
                            for slot in slots:slot.reset()
                    self.auto_profile=(role,profile);self.active=role
                    if getattr(self,"state_bridge",None):self.state_bridge.role(role,captured_at)
                if not error:
                    if getattr(self,"state_bridge",None):self._observe_managed(result,captured_at)
                    else:self._observe(result,captured_at)
            self.expire_missing_hud(now)
            game=None
            if ((phase=="match" if getattr(self,"state_bridge",None) else phase!="results") and sys.platform=="win32" and (self.portrait_tracking() if getattr(self,"state_bridge",None) else self.settings.enabled)
                    and not self.calibrating and not self.blocked()):
                game=self.find_window()
            if game:
                if self.last_game is not None and self.last_game!=game and not getattr(self,"state_bridge",None):self.finish_match()
                self.last_game=game;self.last_seen=now
            elif self.last_game is not None and now-self.last_seen>2 and not getattr(self,"state_bridge",None):
                self.finish_match()
            profiles=self._profiles(now)
            ready="hooked" in builtin_references() or bool(self.settings.references["hooked"])
            if not self.settings.enabled:self.status="disabled"
            elif self.suspended:self.status="suspended"
            elif not ready:self.status="missing_signatures"
            elif game and (not profiles or self.hud_misses>=3):self.status="discovering"
            elif game:self.status="tracking"
            else:self.status="waiting"
            interval=self.scan_interval(now)
            if (game and ready and now-self.last_scan>=interval
                    and (self.worker is None or not self.worker.is_alive())):
                self.last_scan=now
                self.worker=threading.Thread(target=self._scan,args=(self.generation,game,profiles),daemon=True)
                self.worker.start()
            if not getattr(self,"overlay_managed",False):
                render=None
                if now<self.preview_until+FADE_SECONDS and self.preview_slot and self.preview_until>0:
                    index,role=self.preview_slot
                    profile=self._profiles(now).get(role) or self.settings.profiles.get(role) or suggested_profile()
                    if profile:
                        rect=(0,0,self.root.winfo_screenwidth(),self.root.winfo_screenheight())
                        elapsed=8-(self.preview_until-now)
                        vals=[(None,None)]*4;vals[index]=(timer_face(48-elapsed) if elapsed<8 else TimerFace(40.,max(0.,1+(8-elapsed)/FADE_SECONDS)),timer_face(8-elapsed))
                        if self.preview_hook:
                            vals=[(None,None,None)]*4
                            vals[index]=(None,None,HookFace(1,36-min(elapsed,4),elapsed>=4,elapsed<4,(36-min(elapsed,4))/70)) if elapsed<8 else (None,None,None)
                        render=(profile.centres(rect),vals,rect)
                elif game and self.settings.enabled and not self.suspended and self.active in profiles and self.hud_last_seen is not None and now-self.hud_last_seen<max(2.5,3*self.capture_interval()):
                    vals=[(*s.visual_values(now,self.settings),
                           (s.hook_clock.face(now,max(1.5,2*self.capture_interval())) or HookFace(0,None)) if self.settings.hook_stage and s.stable=="hooked" else None)
                          for s in self.slots[self.active]]
                    if any(any(value is not None for value in row) for row in vals):
                        render=(profiles[self.active].centres(game.bbox),vals,game.bbox)
                if render:
                    from dbd_tracker.hook_timer_window import TimerWindow
                    if self.window is None:self.window=TimerWindow(self.root)
                    if not self.window.visible or now-self.last_render>=.08:
                        self.window.show(render[0],render[1],self.settings.scale,self.settings.opacity,render[2])
                        self.last_render=now
                elif self.window:self.window.hide()
        except Exception as exc:
            self.error=str(exc)[:150]
            if self.window:self.window.hide()
        finally:
            if not self.closed:
                delay=poll_delay(80,self.last_scan,self.scan_interval(now),time.monotonic()) if game and ready else 80 if render or game else 250
                self.timer=self.root.after(delay,self.tick)
