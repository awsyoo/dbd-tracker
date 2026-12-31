"""Optional local clock-map module. No game memory, input hooks or game files."""
from dbd_tracker.recognition.scheduler import Priority
from dbd_tracker.recognition.validation import fresh
from dbd_tracker.capture_broker import CaptureCancelled
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from pathlib import Path
from dbd_tracker.performance_monitor import measured_scan
import json
import os
import tempfile
import threading
import queue
import time
import sys
from dbd_tracker.capture_rates import poll_delay
from PIL import Image
from dbd_tracker.map_catalog import BY_ID, MAPS, match_map, match_filename, normalize

@dataclass
class OverlaySettings:
    enabled: bool = False
    automatic: bool = True
    opacity: int = 80
    size: int = 23
    x: float = .98
    y: float = .05
    monitor: str = "game"
    selected: str = "coaltower"
    game_language: str = "en"

    @classmethod
    def load(cls, path):
        try: raw=json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError): return cls()
        if not isinstance(raw,dict):return cls()
        out=cls()
        for name in ("enabled","automatic"):
            if type(raw.get(name)) is bool:setattr(out,name,raw[name])
        for name,lo,hi in (("opacity",15,100),("size",10,65),("x",0,1),("y",0,1)):
            value=raw.get(name)
            if isinstance(value,(float,int)) and not isinstance(value,bool) and lo<=value<=hi:
                setattr(out,name,int(value) if name in ("opacity","size") else float(value))
        if isinstance(raw.get("selected"),str) and raw["selected"] in BY_ID:out.selected=raw["selected"]
        if raw.get("monitor") in ("game","other"):out.monitor=raw["monitor"]
        if raw.get("game_language") in ("en","ru"):out.game_language=raw["game_language"]
        return out

    def save(self,path):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        atomic_bytes(path,json.dumps(asdict(self),ensure_ascii=False,indent=2).encode())

def atomic_bytes(path, content):
    fd,name=tempfile.mkstemp(dir=path.parent,suffix=".tmp")
    try:
        with os.fdopen(fd,"wb") as output:output.write(content)
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

class MapLibrary:
    def __init__(self,path):
        self.path=Path(path)
    def image_path(self, map_id):
        if map_id not in BY_ID:raise ValueError("Unknown map")
        return self.path/(map_id+".png")
    def available(self,map_id):
        return self.image_path(map_id).is_file()
    def count(self):
        return sum(self.available(m.id) for m in MAPS)
    def import_image(self,map_id,source):
        """Import an explicit local file; validate and store a private copy."""
        source=Path(source)
        if source.stat().st_size>25*1024*1024:raise ValueError("Image exceeds 25 MB")
        self.import_bytes(map_id,source.read_bytes())
    def import_bytes(self,map_id,data):
        from io import BytesIO
        if len(data)>25*1024*1024:raise ValueError("Image exceeds 25 MB")
        with Image.open(BytesIO(data)) as original:
            if original.format not in ("PNG","JPEG","WEBP"):raise ValueError("Use PNG, JPEG or WebP")
            if original.width*original.height>16_000_000 or min(original.size)<32:raise ValueError("Invalid image size")
            image=original.convert("RGBA")
        self.path.mkdir(parents=True,exist_ok=True)
        output=BytesIO();image.save(output,format="PNG")
        atomic_bytes(self.image_path(map_id),output.getvalue())
    def import_folder(self,folder):
        added=[];skipped=[];seen=set()
        for file in sorted(Path(folder).iterdir()):
            if not file.is_file() or file.suffix.lower() not in (".png",".jpg",".jpeg",".webp"):continue
            m=match_filename(file.stem)
            if not m or m.id in seen:
                skipped.append(file.name);continue
            try:self.import_image(m.id,file)
            except (OSError,ValueError,Image.DecompressionBombError):
                skipped.append(file.name);continue
            seen.add(m.id);added.append(m.id)
        return added,skipped

def fit_rect(rect, image_size, size, x, y):
    """Position in fractions of available space; works for negative monitor coordinates."""
    left,top,right,bottom=rect; w,h=right-left,bottom-top
    iw,ih=image_size
    scale=min(w*size/100/iw,h*.85/ih)
    width=max(1,round(iw*scale));height=max(1,round(ih*scale))
    return (left+round((w-width)*x),top+round((h-height)*y),width,height)

def region(rect, zone):
    x,y,r,b=rect;w,h=r-x,b-y
    bounds=(.015,.76,.68,.97) if zone=="map" else (.76,.85,.99,.99)
    return tuple(round(v) for v in (x+w*bounds[0],y+h*bounds[1],x+w*bounds[2],y+h*bounds[3]))

def _ocr_map(text, *, fuzzy=True):
    m=match_map(text,fuzzy=fuzzy)
    if m:return m
    # The RPD banner fades at the right edge, and WING may be read as
    # WIN or WLNG. Require the full station name and the whole direction;
    # never infer a wing from an incomplete direction or just the realm.
    key=normalize(text)
    for direction in ("east","west"):
        if key in {"raccooncitypolicestation"+direction+suffix
                   for suffix in ("","win","wln","wlng")}:
            return BY_ID["rpd"+direction+"wing"]
    return None

_MAP_WITH_REALM={}
for _map in MAPS:
    _realm=normalize(_map.realm)
    for _name in (_map.en,_map.ru,*_map.aliases):
        _label=normalize(_name)
        _MAP_WITH_REALM[_label+_realm]=_map
        _MAP_WITH_REALM[_realm+_label]=_map

def _map_text(text,*,fuzzy=True):
    """OCR sometimes joins the complete map and its region on one text line."""
    return _ocr_map(text,fuzzy=False) or _MAP_WITH_REALM.get(normalize(text)) or (_ocr_map(text) if fuzzy else None)

def map_candidates(lines,threshold=.80,*,fuzzy=True):
    # Join up to three adjacent fragments, but require an exact full map name.
    matches={m.id for text,confidence in lines
             if confidence>=threshold and (m:=_map_text(text,fuzzy=fuzzy)) is not None}
    for i in range(len(lines)):
        for width in (2,3):
            parts=lines[i:i+width]
            if len(parts)==width and min(c for _,c in parts)>=threshold and (m:=_map_text(" ".join(t for t,_ in parts),fuzzy=False)):
                matches.add(m.id)
    return matches

def detect_map(lines):
    matches=map_candidates(lines)
    return next(iter(matches)) if len(matches)==1 else None

def read_map_banner(read,image):
    from dbd_tracker.ocr_filters import local_text_contrast
    lines=read(image)
    matches=map_candidates(lines)
    # Only retry a visible text candidate, not every blank/gameplay frame.
    if not matches and lines:
        matches=map_candidates([(t,c) for t,c in read(local_text_contrast(image)) if c>=.88])
    return next(iter(matches)) if len(matches)==1 else None

def read_map_banner_evidence(read,image):
    """Recover fading text; confirm exact names with independent contrast or realm."""
    from dbd_tracker.ocr_filters import local_text_contrast
    raw=read(image)
    first=map_candidates(raw)
    if len(first)>1:return None,False
    enhanced=read(local_text_contrast(image))
    second=map_candidates(enhanced,threshold=.82)
    matches=first|second
    if len(matches)!=1:return None,False
    map_id=next(iter(matches))
    exact_raw=map_candidates(raw,threshold=.90,fuzzy=False)
    exact_enhanced=map_candidates(enhanced,threshold=.88,fuzzy=False)
    realm=normalize(BY_ID[map_id].realm)
    # Complete exact map plus its visible realm is evidence even on one
    # fading frame. Never promote low-confidence fuzzy/realm-only matches.
    realm_seen=any(c>=.83 and (normalize(t)==realm or
        (_map_text(t,fuzzy=False)==BY_ID[map_id] and realm in normalize(t))) for t,c in raw+enhanced)
    verified=(exact_raw=={map_id} and exact_enhanced=={map_id}) or (realm_seen and (exact_raw=={map_id} or exact_enhanced=={map_id}))
    return map_id,verified

def read_end_label(read,image):
    from dbd_tracker.ocr_filters import local_text_contrast
    lines=read(image)
    if detect_end(lines):return True
    if not lines:return False
    return detect_end([(t,c) for t,c in read(local_text_contrast(image)) if c>=.90])

def detect_end(lines):
    return any(conf>=.82 and normalize(text) in ("continue","продолжить") for text,conf in lines)

class DetectionState:
    """Two successive agreeing reads; no guessed map when OCR is ambiguous."""
    def __init__(self):
        self.current=None;self.pending=None;self.hits=0;self.end_hits=0;self.cooldown=0
    def reset(self,now=0):
        self.current=None;self.pending=None;self.hits=0;self.end_hits=0
        self.cooldown=now+5
    def observe(self, map_id, end, now):
        if end:
            self.end_hits+=1;self.pending=None;self.hits=0
            if self.end_hits>=2:self.reset(now)
            return self.current
        if end is False:self.end_hits=0
        if now<self.cooldown:return self.current
        if not map_id:
            self.pending=None;self.hits=0;return self.current
        if map_id==self.pending:self.hits+=1
        else:self.pending=map_id;self.hits=1
        if self.hits>=2:self.current=map_id
        return self.current

class Ocr:
    def __init__(self, model_folder, language, pool=None):
        from dbd_tracker.performance_monitor import configure_opencv
        configure_opencv()
        from dbd_tracker.runtime_worker import make_ocr
        kwargs={"intra_op_num_threads":1,"inter_op_num_threads":1}
        if language=="ru":
            model=Path(model_folder)/"cyrillic.onnx";keys=Path(model_folder)/"cyrillic.txt"
            if not model.is_file():raise RuntimeError("Russian OCR requires a local Cyrillic model")
            kwargs.update(rec_model_path=str(model))
            if keys.is_file():kwargs.update(rec_keys_path=str(keys))
        self.engine=(pool.get((str(Path(model_folder).resolve()),language),lambda:make_ocr(**kwargs))
                     if pool is not None else make_ocr(**kwargs))
    def read(self,image):
        import cv2
        import numpy as np
        array=cv2.cvtColor(np.asarray(image.convert("RGB")),cv2.COLOR_RGB2BGR)
        if array.shape[1]<900:array=cv2.resize(array,None,fx=1.5,fy=1.5,interpolation=cv2.INTER_CUBIC)
        result,_=self.engine(array,use_cls=False,text_score=.65)
        return [(str(text).strip(),float(conf)) for _,text,conf in result or []]

    def read_control(self,image):
        """Single visible button label, without general text detection."""
        import cv2
        import numpy as np
        array=cv2.cvtColor(np.asarray(image.convert("RGB")),cv2.COLOR_RGB2BGR)
        result,_=self.engine(array,use_det=False,use_cls=False)
        return [(str(text).strip(),float(conf)) for text,conf in result or []]


class OverlayController:
    """Tk owns the state/UI; only one worker reads small crops at a time."""
    def __init__(self,root,home,find_window,blocked=lambda:False, capture_broker=None,ocr_pool=None):
        self.root=root; self.home=Path(home)/"overlays";self.path=self.home/"settings.json"
        self.settings=OverlaySettings.load(self.path);self.library=MapLibrary(self.home/"maps")
        self.find_window=find_window;self.blocked=blocked;self.state=DetectionState();self.capture_broker=capture_broker;self.ocr_pool=ocr_pool
        self.phase=lambda:"unknown";self.capture_interval=lambda:.8;self.last_phase="unknown";self.map_hint=lambda:None;self.on_map_detected=lambda map_id,now:None
        self.generation=0;self.results=queue.Queue();self.worker=None;self.timer=None;self.ocr=None;self.ocr_language=None
        self.last_scan=0.;self.last_end_scan=0.;self.retry_at=0.;self.error="";self.game=None;self.automatic_map=None;self.last_verified_map=None;self.window=None;self.preview_until=0.;self.manual=None
        self.listeners=[];self.closed=False;self.suspended=False
    def save(self):
        self.settings.save(self.path)
    def changed(self,reset=False):
        if reset:
            self.generation+=1;self.state=DetectionState();self.manual=None;self.automatic_map=None;self.error="";self.retry_at=0.;self.suspended=False
        self.save()
        self.notify()
    def notify(self):
        for callback in list(self.listeners):
            try:callback()
            except Exception:self.listeners.remove(callback)
    def set_manual(self,map_id):
        if map_id not in BY_ID:return
        self.settings.selected=map_id;self.manual=map_id;self.state.current=map_id
        self.state.pending=None;self.state.hits=0;self.state.end_hits=0;self.state.cooldown=0
        self.last_scan=0.;self.generation+=1;self.save();self.notify()
    def finish_match(self):
        self.generation+=1;self.state.reset(time.monotonic());self.manual=None;self.automatic_map=None;self.preview_until=0;self.retry_at=0.;self.error=""
        if self.window:self.window.hide()
        self.notify()
    def toggle_visibility(self):
        self.suspended=not self.suspended;self.generation+=1;self.preview_until=0
        if self.suspended and self.window:self.window.hide()
        self.notify()
    def start(self):
        if self.timer is None and not self.closed:self.timer=self.root.after(200,self.tick)
    def close(self):
        self.closed=True;self.generation+=1
        if self.timer is not None:
            try:self.root.after_cancel(self.timer)
            except Exception:pass
            self.timer=None
        if self.window:self.window.destroy();self.window=None
        if self.worker is None or not self.worker.is_alive():self.ocr=None;self.ocr_language=None
        self.listeners.clear()
    def preview(self):
        self.preview_until=time.monotonic()+8
        self.notify()
    @measured_scan("maps","capture_broker")
    def _scan(self,generation,rect,language,check_end):
        try:
            # Revalidate foreground and exact rectangle before reading any pixels.
            if generation!=self.generation or self.blocked():return
            game=self.find_window()
            if game is None or game.bbox!=rect:return
            def active():return not self.closed and generation==self.generation and not self.blocked() and self.find_window()==game and self.phase() in ("unknown","loading","match") and (self.capture_broker is None or (self.settings.enabled and self.settings.automatic and not self.suspended))
            if not active():return
            if self.ocr is None or self.ocr_language!=language:
                self.ocr=Ocr(self.home/"models",language,self.ocr_pool) if self.ocr_pool is not None else Ocr(self.home/"models",language);self.ocr_language=language
            map_box=region(rect,"map")
            end_box=region(rect,"end") if check_end else None
            bounds=tuple((min if i<2 else max)(map_box[i],end_box[i]) for i in range(4)) if end_box else map_box
            if not active():return
            if self.capture_broker is None:raise CaptureCancelled("Shared capture unavailable")
            shot,_,captured_at=self.capture_broker.capture(game,"maps",bounds,active,include_timestamp=True)
            def crop(box):return shot.crop(tuple(v-bounds[i%2] for i,v in enumerate(box)))
            if not active():return
            with (self.ocr_pool.guard(lambda:active() and fresh(captured_at,20),priority=Priority.MEDIUM,key="maps") if self.ocr_pool is not None else nullcontext()):
                map_id=read_map_banner(self.ocr.read,crop(map_box))
            # None means not sampled, not a negative end-screen observation.
            end=None
            if end_box:
                if not active():return
                with (self.ocr_pool.guard(lambda:active() and fresh(captured_at,20),priority=Priority.MEDIUM,key="maps") if self.ocr_pool is not None else nullcontext()):
                    end=read_end_label(self.ocr.read,crop(end_box))
            if not active():return
            self.results.put((generation,map_id,end,"",captured_at))
        except CaptureCancelled:return
        except Exception as exc:self.results.put((generation,None,False,str(exc)[:180]))
        finally:
            if self.closed:self.ocr=None;self.ocr_language=None
    def scan_interval(self,seeking):
        return self.capture_interval() if seeking else max(1.25,self.capture_interval())

    def tick(self):
        self.timer=None
        interval=None
        if self.closed:return
        now=time.monotonic()
        try:
            while True:
                try:generation,map_id,end,error,*stamp=self.results.get_nowait()
                except queue.Empty:break
                if generation!=self.generation:continue
                self.error=error;self.retry_at=now+3 if error else 0.
                if not error and getattr(self,"state_bridge",None):
                    if map_id and stamp:
                        self.state_bridge.map_observation(map_id,stamp[0],False,"maps")
                elif not error:
                    old=self.state.current
                    self.state.observe(map_id,end,now)
                    confirmed=(map_id is not None and self.state.current==map_id and
                               self.state.pending==map_id and self.state.hits>=2)
                    if confirmed and (self.state.hits==2 or self.state.current!=old):
                        captured_at=stamp[0] if stamp else now
                        self.automatic_map=(map_id,captured_at)
                        self.last_verified_map=self.automatic_map
                        self.on_map_detected(map_id,captured_at)
                    if self.state.current!=old or confirmed:self.manual=None
                self.notify()
            phase=self.phase()
            if phase in ("menu","search","lobby","results") and self.last_phase in ("match","loading"):
                self.finish_match()
            # A confirmed intro is already two OCR observations. No need to read it twice again.
            hint=self.map_hint()
            if (phase in ("loading","match") or phase=="unknown" and not getattr(self,"state_bridge",None)) and self.settings.automatic and hint and self.state.current!=hint:
                self.state.current=hint;self.state.pending=hint;self.state.hits=2;self.manual=None;self.notify()
                self.automatic_map=(hint,now)
            if phase!="unknown":self.last_phase=phase
            if self.settings.enabled and not self.suspended and not self.blocked() and sys.platform=="win32" and (phase in ("loading","match") or phase=="unknown" and not getattr(self,"state_bridge",None)):
                self.game=self.find_window()
            else:self.game=None
            if (not self.settings.enabled or not self.settings.automatic) and (self.worker is None or not self.worker.is_alive()):
                self.ocr=None;self.ocr_language=None
            if self.game and self.settings.automatic and now>=self.retry_at and (phase!="match" or not self.state.current or self.manual is not None):
                # Manual selection is a fallback, not a lock. Look for the next
                # banner even when an earlier map is still visible.
                seeking=(not self.state.current or self.manual is not None or
                         (self.state.pending is not None and self.state.pending!=self.state.current))
                interval=self.scan_interval(seeking)
                if now-self.last_scan>=interval and (self.worker is None or not self.worker.is_alive()):
                    self.last_scan=now
                    check_end=not getattr(self,"state_bridge",None) and bool(self.state.current) and now-self.last_end_scan>=2.5
                    if check_end:self.last_end_scan=now
                    self.worker=threading.Thread(target=self._scan,args=(self.generation,self.game.bbox,self.settings.game_language,check_end),daemon=True)
                    self.worker.start()
            current=self.state.current
            if now<self.preview_until:
                rect=(0,0,self.root.winfo_screenwidth(),self.root.winfo_screenheight());current=self.settings.selected
            elif self.game:
                from dbd_tracker.overlay_window import output_rect
                rect=output_rect(self.game.bbox,self.settings.monitor)
            else:rect=None
            if rect and current and self.library.available(current):
                from dbd_tracker.overlay_window import OverlayWindow
                if self.window is None:self.window=OverlayWindow(self.root)
                self.window.show(self.library.image_path(current),rect,self.settings)
            elif self.window:self.window.hide()
        except Exception as exc:
            self.error=str(exc)[:180];self.retry_at=now+3
            if self.window:self.window.hide()
            self.notify()
        finally:
            if not self.closed:
                delay=poll_delay(100,self.last_scan,interval,time.monotonic()) if interval is not None else 250
                self.timer=self.root.after(delay,self.tick)
