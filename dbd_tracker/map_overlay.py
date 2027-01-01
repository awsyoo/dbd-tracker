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
from dbd_tracker.recognition.detectors.maps import detect_map, map_candidates, read_map_banner, read_map_banner_evidence

DEFAULT_INTRO_REGION=(.015,.72,.52,.99)
# The exact TAB layout depends on the game HUD scale. The default covers the
# menu, and the editor can narrow it to just the visible title.
DEFAULT_TAB_REGION=(.01,.035,.99,.97)

def valid_map_region(value):
    if not isinstance(value,(tuple,list)) or len(value)!=4:return False
    if not all(type(v) in (float,int) and 0<=v<=1 for v in value):return False
    x,y,r,b=value
    return r-x>=.025 and b-y>=.015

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
    intro_region: tuple = DEFAULT_INTRO_REGION
    tab_region: tuple = DEFAULT_TAB_REGION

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
        for name in ("intro_region","tab_region"):
            if valid_map_region(raw.get(name)):setattr(out,name,tuple(raw[name]))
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


def map_hint_width(hint,font):
    return round(len(hint)*font*.67)+18

def map_window_layout(rect, image_size, settings, hint=""):
    """Reserve a caption above the map, preserving its anchor where possible.

    Coordinates are physical screen pixels; the entire surface stays within
    the target monitor, including negative desktop origins.
    """
    x,y,w,h=fit_rect(rect,image_size,settings.size,settings.x,settings.y)
    left,top,right,bottom=rect
    if not hint or bottom-top<100:
        return (x,y,w,h), (0,0,w,h), 0, 0
    font=max(10,min(18,round((right-left)/175)))
    band=font+7
    gap=3
    max_height=bottom-top-band-gap
    if h>max_height:
        w=max(1,round(w*max_height/h))
        h=max_height
        x=left+round((right-left-w)*settings.x)
        y=top+round((bottom-top-h)*settings.y)
    surface_width=max(w,min(right-left,map_hint_width(hint,font)))
    surface_height=h+band+gap
    sx=max(left,min(x+(w-surface_width)//2,right-surface_width))
    sy=max(top,min(y-band-gap,bottom-surface_height))
    return (sx,sy,surface_width,surface_height), (x-sx,band+gap,w,h), band, font

def region(rect, zone, settings=None):
    x,y,r,b=rect;w,h=r-x,b-y
    if zone=="map":bounds=settings.intro_region if settings else DEFAULT_INTRO_REGION
    elif zone=="tab":bounds=settings.tab_region if settings else DEFAULT_TAB_REGION
    else:bounds=(.76,.85,.99,.99)
    return tuple(round(v) for v in (x+w*bounds[0],y+h*bounds[1],x+w*bounds[2],y+h*bounds[3]))

class TabRetry:
    """Observe only the TAB key, without interception or synthetic input."""
    def __init__(self,pressed=None):
        self.pressed=pressed or self._pressed
        self.until=0.

    @staticmethod
    def _pressed():
        if sys.platform!="win32":return False
        import ctypes
        state=ctypes.windll.user32.GetAsyncKeyState
        return bool(state(0x09)&0x8000) and not (state(0x12)&0x8000 or state(0x11)&0x8000)

    def active(self,now,eligible):
        if not eligible:
            self.until=0.;return False
        if self.pressed():self.until=now+1.5
        return now<self.until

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

    def read_banner(self,image):
        """Bound the map-strip detector cost, without enlarging HD scenery."""
        import cv2
        import numpy as np
        array=cv2.cvtColor(np.asarray(image.convert("RGB")),cv2.COLOR_RGB2BGR)
        width=array.shape[1]
        # Preserve the whole strip (including long localized titles). On
        # 1440p/4K the general OCR path was scanning oversized background.
        target=min(1050,max(700,width))
        if target!=width:
            array=cv2.resize(array,(target,max(1,round(array.shape[0]*target/width))),
                             interpolation=cv2.INTER_AREA if target<width else cv2.INTER_CUBIC)
        result,_=self.engine(array,use_cls=False,text_score=.65)
        return [(str(text).strip(),float(conf)) for _,text,conf in result or []]

    def read_control(self,image):
        """Single visible button label, without general text detection."""
        import cv2
        import numpy as np
        array=cv2.cvtColor(np.asarray(image.convert("RGB")),cv2.COLOR_RGB2BGR)
        result,_=self.engine(array,use_det=False,use_cls=False)
        return [(str(text).strip(),float(conf)) for text,conf in result or []]


def preview_map_ocr(image,bounds,source,language,models,display_language):
    """Run the actual title OCR on a calibration image, without voting."""
    from dbd_tracker.recognition.detectors.maps import read_live_banner,read_tab_banner
    if not valid_map_region(bounds) or source not in ("intro_region","tab_region") or language not in ("en","ru"):
        raise ValueError("Invalid map recognition settings")
    crop=image.crop(region((0,0,*image.size),"map",OverlaySettings(intro_region=tuple(bounds))))
    ocr=Ocr(models,language)
    lines=[]
    def read(sample):
        result=ocr.read_banner(sample)
        lines.extend(text for text,confidence in result if confidence>=.65 and text not in lines)
        return result
    try:
        if source=="tab_region":map_id,_,_=read_tab_banner(read,crop,wide=tuple(bounds)==DEFAULT_TAB_REGION)
        else:map_id,_,_=read_live_banner(read,crop)
        return BY_ID[map_id].label(display_language) if map_id else "", " | ".join(lines)[:240]
    finally:
        worker=getattr(ocr.engine,"worker",None)
        if worker is not None:worker.close()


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
            map_box=region(rect,"map",self.settings)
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
            if self.game and self.settings.automatic and not getattr(self,"state_bridge",None) and now>=self.retry_at and (phase!="match" or not self.state.current or self.manual is not None):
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
