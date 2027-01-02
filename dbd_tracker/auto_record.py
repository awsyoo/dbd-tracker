"""One automatic attempt per visible scoreboard visit, independent of focus gaps."""
from dataclasses import dataclass


@dataclass
class AutoRecordGate:
    handled: bool = False
    attempts: int = 0
    retry_at: float = 0.

    def observe(self, phase):
        # Unknown (including Alt+Tab, other results tabs, busy OCR) is not
        # evidence that a new match started. Gameplay after results may be
        # spectating the same trial, so require a genuine new lobby/loading.
        if phase in ("menu", "lobby", "loading"):
            self.handled=False;self.attempts=0;self.retry_at=0.

    def claim(self, now, *, enabled, scoreboard, busy):
        if not enabled or not scoreboard or busy or self.handled or now<self.retry_at:
            return False
        self.attempts+=1
        self.retry_at=now+(3. if self.attempts<2 else 12.)
        return True

    def recognized(self):
        # Includes a manual F9 capture and a review that the user cancels.
        self.handled=True


@dataclass(frozen=True)
class ScoreboardSnapshot:
    image: object
    at: float
    map_id: str = ""
    match_id: str = ""


def scoreboard_signature(image):
    """Text strokes in the five rows, rather than the animated scene or title."""
    import numpy as np
    from PIL import Image, ImageFilter
    w,h=image.size
    # The left-hand scoreboard spans the same relative height on supported UI
    # scales. Keep separate information from all rows, including their scores.
    crop=image.crop((round(w*.10),round(h*.20),round(w*.48),round(h*.78))).convert("L")
    a=np.asarray(crop,dtype=np.float32)
    background=np.asarray(crop.filter(ImageFilter.GaussianBlur(max(2,h/350))),dtype=np.float32)
    strokes=Image.fromarray(np.clip((a-background)*3,0,255).astype("uint8"))
    return np.asarray(strokes.resize((384,224),Image.Resampling.BOX),dtype=np.float32)


def same_scoreboard(a,b):
    import numpy as np
    # Relative stroke difference tolerates small changes in brightness and
    # backgrounds, while changed nicknames/scores change the row signature.
    denominator=float(np.maximum(a,b).sum())
    if denominator<=0:return True
    if float(np.abs(a-b).sum())/denominator>=.22:return False
    # Scores occupy the right part of this crop; a new match with the
    # same participants should still be treated as a different scoreboard.
    x=round(a.shape[1]*.66)
    aa,bb=a[:,x:],b[:,x:]
    score=float(np.maximum(aa,bb).sum())
    return score<=0 or float(np.abs(aa-bb).sum())/score<.30


class ScoreboardInbox:
    """Bounded local snapshot queue, independent of foreground/UI busy state."""
    def __init__(self, max_bytes=192*1024*1024):
        import threading
        if max_bytes < 1:raise ValueError("Invalid important snapshot budget")
        self.max_bytes=max_bytes
        self.lock=threading.Lock()
        self.pending=[]
        self.manual=[]
        self.seen=[]
        self.retry_at=0.;self.retry_signature=None
        self.active=None
        self.misses=0
        self.rejected_manual=0
        self.rejected_automatic=0

    @staticmethod
    def _estimated_bytes(snapshot):
        # Pillow RGB typically retains four bytes per pixel internally.
        return snapshot.image.width*snapshot.image.height*4 if hasattr(snapshot.image,"width") else 0

    def _bytes(self, pending, manual):
        return sum(self._estimated_bytes(s) for s,_ in (*pending,*manual))

    def stats(self):
        with self.lock:
            return {"pending_automatic":len(self.pending),"pending_manual":len(self.manual),
                    "important_bytes":self._bytes(self.pending,self.manual),
                    "rejected_automatic":self.rejected_automatic,"rejected_manual":self.rejected_manual}

    def absent(self):
        with self.lock:
            self.misses+=1
            if self.misses>=2:self.active=None

    @staticmethod
    def _same(a,b):
        if a[0] and b[0]:return a[0]==b[0]
        return same_scoreboard(a[1],b[1])

    @staticmethod
    def _same_image(a,b):
        # An F9 snapshot can be an arbitrary in-game frame. It must not
        # suppress a later scoreboard just because the match UUID is equal.
        return (not a[0] or not b[0] or a[0]==b[0]) and same_scoreboard(a[1],b[1])

    def offer(self,snapshot):
        sig=(snapshot.match_id,scoreboard_signature(snapshot.image))
        with self.lock:
            self.misses=0
            if snapshot.at<self.retry_at and self.retry_signature is not None and self._same(sig,self.retry_signature):return False
            if self.active is not None:
                if not sig[0] or not self.active[0] or sig[0]==self.active[0]:
                    # Promote the initial unbound frame once the core accepts it.
                    if sig[0] and not self.active[0] and self._same(sig,self.active):
                        self.seen=[sig if v is self.active else v for v in self.seen]
                        self.active=sig
                    return False
            if any(self._same(sig,old) for old in self.seen) or any(self._same_image(sig,v) for _,v in self.manual):
                self.active=sig;return False
            if len(self.pending)>=3 or self._bytes(self.pending,self.manual)+self._estimated_bytes(snapshot)>self.max_bytes:
                self.rejected_automatic+=1;return False
            self.active=sig
            self.pending.append((snapshot,sig))
            self.seen.append(sig)
            self.seen=self.seen[-12:]
            return True

    def claim(self):
        with self.lock:
            return self.pending.pop(0)[0] if self.pending else None

    def offer_manual(self,snapshot):
        sig=(snapshot.match_id,scoreboard_signature(snapshot.image))
        with self.lock:
            manual=[(s,v) for s,v in self.manual if not self._same_image(sig,v)]
            pending=[(s,v) for s,v in self.pending if not self._same_image(sig,v)]
            if len(manual)>=3 or self._bytes(pending,manual)+self._estimated_bytes(snapshot)>self.max_bytes:
                self.rejected_manual+=1
                return False
            self.pending=pending
            self.manual=manual+[(snapshot,sig)]
            return True

    def claim_request(self,automatic_enabled=True):
        with self.lock:
            if self.manual:return False,self.manual.pop(0)[0]
            if automatic_enabled and self.pending:return True,self.pending.pop(0)[0]
            return None

    def remember_manual(self,image,match_id=""):
        sig=(match_id,scoreboard_signature(image))
        with self.lock:
            self.pending=[(s,v) for s,v in self.pending if not self._same(sig,v)]
            if not any(self._same(sig,v) for v in self.seen):self.seen.append(sig)
            self.seen=self.seen[-12:]

    def retry(self,snapshot,now):
        sig=(snapshot.match_id,scoreboard_signature(snapshot.image))
        with self.lock:
            self.seen=[v for v in self.seen if not self._same(sig,v)]
            self.retry_at=now+3;self.retry_signature=sig
            if self.active is not None and self._same(sig,self.active):self.active=None

    def clear(self,include_manual=True):
        with self.lock:
            self.pending.clear();self.seen.clear();self.retry_at=0;self.retry_signature=None;self.active=None;self.misses=0
            if include_manual:self.manual.clear()


def scoreboard_heading(image,read,*,wide=True,fast=False,box=None):
    """True: recognized title; False: explicit overlay; None: not readable."""
    from dbd_tracker.game_phase import exact_scoreboard_heading,in_match_overlay_heading
    from dbd_tracker.ocr_filters import local_text_contrast
    w,h=image.size
    title=image.crop(box if box is not None else (0,round(h*.045),round(w*.32),round(h*.18)))
    def verified(lines):
        if in_match_overlay_heading(lines):return False
        if exact_scoreboard_heading(lines):return True
        # OCR sometimes appends another UI token to the title. Require
        # the exact scoreboard word, not merely "match results".
        import re
        return any(conf>=.82 and re.search(r"\bMATCH\s+SCOREBOARD\b|\bТАБЛИЦА\s+(?:РЕЗУЛЬТАТОВ|МАТЧА)\b",text.upper()) for text,conf in lines)
    def check(lines):
        if in_match_overlay_heading(lines):return False
        return True if verified(lines) else None
    result=check(read(title))
    if result is not None or fast:return result
    result=check(read(local_text_contrast(title)))
    if result is not None or not wide or box is not None:return result
    broader=image.crop((0,round(h*.015),round(w*.50),round(h*.29)))
    return check(read(local_text_contrast(broader)))


def detect_scoreboard(image,read,*,wide=True,calibration=None):
    """An actual row structure, not a title by itself, identifies a scoreboard."""
    from dbd_tracker.recognition.detectors.scoreboard import inspect_scoreboard,CalibratedScoreboard,inspect_calibrated
    if calibration is not None:
        regions=CalibratedScoreboard.from_store(calibration,image.size)
        if regions is None:return False
        if regions.title is None:
            from dbd_tracker.recognition.detectors.scoreboard import template_scoreboard_confirmed
            return template_scoreboard_confirmed(image,regions,read)
        if scoreboard_heading(image,read,wide=False,box=regions.title) is not True:return False
        return inspect_calibrated(image,regions).accepts(True)
    evidence=inspect_scoreboard(image)
    if not evidence.candidate:return False
    return evidence.accepts(scoreboard_heading(image,read,wide=wide,fast=evidence.strong))


class MapFrames:
    """Retain the most readable visible banner frames while OCR is busy."""
    def __init__(self,limit=12):
        import threading
        from collections import deque
        self.lock=threading.Lock();self.items=[];self.limit=limit;self.seen=deque(maxlen=48);self.epoch=None

    @staticmethod
    def quality(image):
        import numpy as np
        from PIL import ImageFilter
        crop=image.convert("RGB")
        crop.thumbnail((640,280))
        rgb=np.asarray(crop,dtype=np.float32)
        gray=crop.convert("L")
        a=np.asarray(gray,dtype=np.float32)
        b=np.asarray(gray.filter(ImageFilter.GaussianBlur(2)),dtype=np.float32)
        # Keep fading pale letters as well as bright ones, and downweight
        # saturated scenery instead of letting it crowd the retained queue.
        peak=float(np.percentile(a,98))
        sat=rgb.max(2)-rgb.min(2)
        ink=(a-b>max(4,peak*.075))&(a>max(18,peak*.40))&(sat<np.maximum(23,rgb.max(2)*.27))
        # Text forms groups of horizontal strokes; prefer a distinct row
        # of readable glyphs over uniformly dark or bright scenery.
        if not ink.size:return 0.
        rows=ink.mean(axis=1)
        return float(np.percentile(rows,95)-ink.mean()*.45+max(0.,rows.max()-np.median(rows))*.35)

    def offer(self,image,at):
        import hashlib
        score=self.quality(image)
        # Uniform/loading-black frames cannot contain readable text. Avoid
        # filling the retained queue and occupying the OCR lane with them.
        if score<=0:
            lo,hi=image.convert("L").getextrema()
            if hi-lo<8:return
        thumb=image.convert("L").resize((128,40))
        key=hashlib.blake2b(thumb.tobytes(),digest_size=12).digest()
        stamp=getattr(at,"stamp",None)
        frame_key=(stamp.window_epoch,stamp.frame_id) if stamp is not None else float(at)
        with self.lock:
            if stamp is not None:
                if self.epoch is not None and stamp.window_epoch<self.epoch:return
                if self.epoch!=stamp.window_epoch:
                    self.items.clear();self.seen.clear();self.epoch=stamp.window_epoch
            self.items=[v for v in self.items if at-v[1]<=20]
            if frame_key in self.seen:return
            self.seen.append(frame_key)
            # Keep two independent captures even if banner pixels are static.
            if sum(v[3]==key for v in self.items)>=2:return
            self.items.append((score,at,image,key))
            self.items.sort(key=lambda v:(v[0],v[1]),reverse=True)
            del self.items[self.limit:]

    def take(self,now):
        with self.lock:
            self.items=[v for v in self.items if 0<=now-v[1]<=20]
            if not self.items:return None
            # Slightly prefer newer text-bearing frames, while retaining a
            # genuinely more readable fading intro if it is already gone.
            index=max(range(len(self.items)),key=lambda i:self.items[i][0]-.006*(now-self.items[i][1]))
            _,at,image,_=self.items.pop(index)
            return image,at


class MatchScreenMonitor:
    """Independent visual scoreboard watcher and retained intro-banner worker."""
    def __init__(self,capture,models,language,enabled,need_map,map_callback,map_snapshot,stop,monitor=None,capture_banner=None,on_scoreboard=lambda at:None,session_id=lambda at:"",always_detect=False,ocr_pool=None,title_ocr_pool=None,*,capture_tab=None,tab_active=lambda:False,tab_wide=lambda:True,tab_callback=None):
        import queue
        self.capture=capture;self.models=models;self.language=language
        self.enabled=enabled;self.need_map=need_map;self.map_callback=map_callback
        self.map_snapshot=map_snapshot;self.stop=stop;self.monitor=monitor;self.capture_banner=capture_banner;self.on_scoreboard=on_scoreboard
        self.inbox=ScoreboardInbox();self.frames=MapFrames()
        self.tab_frames=MapFrames(limit=4)
        self.capture_tab=capture_tab;self.tab_active=tab_active;self.tab_wide=tab_wide;self.tab_callback=tab_callback
        self.session_id=session_id;self.always_detect=always_detect
        self.ocr_pool=ocr_pool;self.title_ocr_pool=title_ocr_pool
        self.map_detector=None
        from dbd_tracker.recognition.detectors.scoreboard import ScoreboardDetector
        self.scoreboard_detector=ScoreboardDetector()
        self.error="";self.map_error="";self.workers=[]
        self.map_capture_error="";self.last_map_read=("","",False)
        self.last_title=None
        self.title_scoreboard=False
        self.last_heading=None
        self.engines={}

    def _reader(self,language,engines):
        from dbd_tracker.map_overlay import Ocr
        from pathlib import Path
        if language=="ru" and not (Path(self.models)/"cyrillic.onnx").is_file():
            from dbd_tracker.nickname_ocr import request_cyrillic_model
            request_cyrillic_model(self.models);language="en"
        if language not in engines:
            pool=self.title_ocr_pool if engines is self.engines else self.ocr_pool
            engines[language]=Ocr(self.models,language,pool)
        return engines[language].read if engines is self.engines else engines[language].read_banner

    def start(self):
        import threading
        for target in (self._run,self._maps,self._map_capture):
            worker=threading.Thread(target=target,daemon=True)
            self.workers.append(worker);worker.start()

    def close(self):
        self.inbox.clear()

    def _submit_map(self,image,at):
        from dbd_tracker.map_overlay import region
        box=region((0,0,*image.size),"map")
        self.frames.offer(image.crop(box),at)

    def _run(self):
        import time
        from dbd_tracker.recognition.detectors.scoreboard import CalibratedScoreboard,calibrated_text_ink,inspect_calibrated
        pass_number=0
        last_title_check=float("-inf")
        while not self.stop.is_set():
            start=time.monotonic()
            calibration=getattr(self,"calibration",None)
            try:
                enabled=self.enabled()
                if not enabled:self.inbox.absent()  # Pause delivery; never discard an already queued snapshot.
                need_map=self.need_map()
                observe=enabled or self.always_detect
                if calibration is not None:
                    phase=getattr(self,"scoreboard_phase",lambda:"unknown")()
                    observe=observe and phase in ("unknown","match","results") and getattr(self,"scoreboard_ready",lambda:True)()
                    if getattr(calibration,"svg_templates",False) and self.tab_active():observe=False
                if observe or (need_map and self.capture_banner is None):
                    result=self.capture()
                    image,at=result if isinstance(result,tuple) else (result,time.monotonic())
                    if self.monitor and not isinstance(result,tuple):self.monitor.capture("scoreboard_watch",True,(at-start)*1000)
                    if need_map and self.capture_banner is None:self._submit_map(image,at)
                    if observe and calibration is not None:
                        # The title is the authoritative marker. A calibrated profile never
                        # falls back to a layout search or to any other region of the frame.
                        revision=getattr(calibration,"revision",None)
                        regions=CalibratedScoreboard.from_store(calibration,image.size)
                        self.title_scoreboard=False
                        if regions is not None and regions.title is None:
                            from dbd_tracker.recognition.detectors.scoreboard import template_scoreboard_confirmed,score_line_candidate
                            import hashlib
                            evidence=inspect_calibrated(image,regions)
                            if evidence.pairs>=4 and sum(score_line_candidate(image.crop(row.score)) for row in regions.rows)>=4:
                                # Signature of the exact score fields; no OCR on
                                # unrelated frames or unchanged results.
                                token=(revision,self.language(),tuple(hashlib.blake2b(image.crop(row.score).tobytes(),digest_size=12).digest() for row in regions.rows))
                                if (token!=self.last_title or self.last_heading is not True) and at-last_title_check>=.4:
                                    from contextlib import nullcontext
                                    from dbd_tracker.recognition.scheduler import Priority
                                    language=self.language()
                                    read=self._reader(language,self.engines)
                                    # Score cells are a single text line. Avoid
                                    # full text detection for each tiny crop.
                                    engine=self.engines.get(language) or self.engines.get("en")
                                    fast_read=getattr(engine,"read_control",None)
                                    with (self.title_ocr_pool.guard(lambda:not self.stop.is_set(),priority=Priority.CRITICAL,key="scoreboard_watch") if self.title_ocr_pool is not None else nullcontext()):
                                        self.last_heading=template_scoreboard_confirmed(image,regions,read,fast_read=fast_read)
                                    self.last_title=token;last_title_check=at
                                self.title_scoreboard=self.last_title==token and self.last_heading is True
                            else:self.last_title=None;self.last_heading=None
                        elif regions is not None:
                            title=image.crop(regions.title)
                            if calibrated_text_ink(title):
                                import hashlib
                                language=self.language()
                                token=(language,regions.title,hashlib.blake2b(title.tobytes(),digest_size=16).digest())
                                if token!=self.last_title or (self.last_heading is None and at-last_title_check>=.6):
                                    from contextlib import nullcontext
                                    from dbd_tracker.recognition.scheduler import Priority
                                    try:
                                        read=self._reader(language,self.engines)
                                        with (self.title_ocr_pool.guard(lambda:not self.stop.is_set(),priority=Priority.CRITICAL,key="scoreboard_watch") if self.title_ocr_pool is not None else nullcontext()):
                                            self.last_heading=scoreboard_heading(image,read,wide=False,box=regions.title)
                                    except Exception:
                                        self.last_heading=None;self.engines.clear()
                                    self.last_title=token;last_title_check=at
                                if self.last_heading is True:
                                    self.title_scoreboard=inspect_calibrated(image,regions).accepts(True)
                            else:self.last_title=None;self.last_heading=None
                        else:self.last_title=None;self.last_heading=None
                        if self.monitor:self.monitor.scan("scoreboard_watch",(time.monotonic()-at)*1000)
                        if self.title_scoreboard and not self.stop.is_set() and revision==getattr(calibration,"revision",None):
                            if self.always_detect:self.on_scoreboard(at)
                            if self.enabled() and self.inbox.offer(ScoreboardSnapshot(image,at,self.map_snapshot(at),self.session_id(at))):
                                if not self.always_detect:self.on_scoreboard(at)
                        else:self.inbox.absent()
                    elif observe:
                        pass_number+=1
                        evidence=self.scoreboard_detector.inspect(image,at)
                        # Never start OCR on gameplay merely to look for a title.
                        # Reuse static heading text, but verify row shape every frame.
                        self.title_scoreboard=False
                        if evidence.candidate:
                            w,h=image.size;language=self.language()
                            title=image.crop((0,round(h*.015),round(w*.50),round(h*.29)))
                            import hashlib
                            token=(language,hashlib.blake2b(title.tobytes(),digest_size=16).digest())
                            if token!=self.last_title or (self.last_heading is None and at-last_title_check>=.6):
                                from contextlib import nullcontext
                                from dbd_tracker.recognition.scheduler import Priority
                                try:
                                    read=self._reader(language,self.engines)
                                    with (self.title_ocr_pool.guard(lambda:not self.stop.is_set(),priority=Priority.CRITICAL,key="scoreboard_watch") if self.title_ocr_pool is not None else nullcontext()):
                                        self.last_heading=scoreboard_heading(image,read,wide=pass_number%3!=2,fast=evidence.strong)
                                except Exception:
                                    self.last_heading=None;self.engines.clear()
                                self.last_title=token;last_title_check=at
                            self.title_scoreboard=evidence.accepts(self.last_heading)
                        if self.monitor:self.monitor.scan("scoreboard_watch",(time.monotonic()-at)*1000)
                        if self.title_scoreboard and not self.stop.is_set():
                            if self.always_detect:self.on_scoreboard(at)
                            if self.enabled() and self.inbox.offer(ScoreboardSnapshot(image,at,self.map_snapshot(at),self.session_id(at))):
                                if not self.always_detect:self.on_scoreboard(at)
                        elif not self.title_scoreboard:self.inbox.absent()
                    self.error=""
                elif calibration is not None:
                    self.last_title=None;self.last_heading=None;self.title_scoreboard=False;self.inbox.absent()
            except Exception as exc:
                self.error=str(exc)[:160]
                self.inbox.absent()
            self.stop.wait(max(.05,(.25 if getattr(calibration,"svg_templates",False) else .5 if calibration is not None else .25)-(time.monotonic()-start)))

    def _map_capture(self):
        import time
        if self.capture_banner is None:return
        next_at=0.;prior_tab=False
        while not self.stop.is_set():
            start=time.monotonic()
            tab=self.capture_tab is not None and self.tab_active()
            interval=getattr(self,"map_interval",lambda:.10)()
            # Explicit TAB retry is a short, user-triggered two-frame burst.
            # Poll the key cheaply, not the OCR, to avoid missing brief presses.
            due=start>=next_at or tab and not prior_tab
            if due and self.need_map():
                try:
                    revision=getattr(getattr(self,"calibration",None),"revision",None)
                    result=(self.capture_tab if tab else self.capture_banner)()
                    image,at=result if isinstance(result,tuple) else (result,time.monotonic())
                    if self.monitor and not isinstance(result,tuple):self.monitor.capture("map_watch",True,(at-start)*1000)
                    if revision==getattr(getattr(self,"calibration",None),"revision",None):
                        (self.tab_frames if tab else self.frames).offer(image,at)
                    self.map_capture_error=""
                except Exception as exc:
                    from dbd_tracker.capture_broker import CaptureCancelled
                    if not isinstance(exc,CaptureCancelled):self.map_capture_error=str(exc)[:160]
                next_at=start+(min(interval,.25) if tab else interval)
            prior_tab=tab
            self.stop.wait(.05 if self.capture_tab is not None else max(.025,min(.10,next_at-time.monotonic())))

    def _maps(self):
        import time
        from dbd_tracker.recognition.detectors.maps import read_live_banner,read_tab_banner
        engines={}
        while not self.stop.is_set():
            try:
                revision=getattr(getattr(self,"calibration",None),"revision",None)
                frame=self.tab_frames.take(time.monotonic())
                tab=frame is not None
                if frame is None:frame=self.frames.take(time.monotonic())
                if frame is None:self.stop.wait(.12);continue
                image,at=frame
                if not tab and getattr(self,"map_already_known",self.map_snapshot)(at):continue
                # Avoid repeated OCR on nearly blank strips. The retained
                # queue still keeps independent readable captures.
                started=time.monotonic()
                language=self.language()
                from pathlib import Path
                if language=="ru" and not (Path(self.models)/"cyrillic.onnx").is_file():
                    from dbd_tracker.nickname_ocr import request_cyrillic_model
                    request_cyrillic_model(self.models);language="en"
                read=self._reader(language,engines)
                from contextlib import nullcontext
                from dbd_tracker.recognition.scheduler import Priority
                from dbd_tracker.recognition.validation import fresh
                with (self.ocr_pool.guard(lambda:not self.stop.is_set() and fresh(at,20),priority=Priority.MEDIUM,key="map_watch") if self.ocr_pool is not None else nullcontext()):
                    if tab:map_id,verified,exact=read_tab_banner(read,image,wide=self.tab_wide())
                    else:map_id,verified,exact=self.map_detector.read_live(read,image,language) if self.map_detector is not None else read_live_banner(read,image)
                if self.monitor:self.monitor.scan("map_watch",(time.monotonic()-started)*1000)
                self.last_map_read=("tab" if tab else "intro",map_id or "",bool(verified))
                if map_id and not self.stop.is_set() and revision==getattr(getattr(self,"calibration",None),"revision",None):
                    callback=self.tab_callback if tab else self.map_callback
                    if callback:callback(map_id,at,verified,exact)
                self.map_error=""
            except Exception as exc:
                from dbd_tracker.capture_broker import CaptureCancelled
                if not isinstance(exc,CaptureCancelled):
                    import logging
                    error=str(exc)[:160]
                    if error!=self.map_error:logging.getLogger("dbd_tracker.runtime").warning("Map OCR: %s",error)
                    self.map_error=error;engines.clear()
                self.stop.wait(.2)
