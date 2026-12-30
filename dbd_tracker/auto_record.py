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
    def __init__(self):
        import threading
        self.lock=threading.Lock()
        self.pending=[]
        self.seen=[]
        self.retry_at=0.;self.retry_signature=None
        self.active=None
        self.misses=0

    def absent(self):
        with self.lock:
            self.misses+=1
            if self.misses>=2:self.active=None

    def offer(self,snapshot):
        sig=scoreboard_signature(snapshot.image)
        with self.lock:
            self.misses=0
            if len(self.pending)>=3:return False
            if snapshot.at<self.retry_at and self.retry_signature is not None and same_scoreboard(sig,self.retry_signature):return False
            # Nothing on a continuously visible results screen should start
            # another review just because the background or selection moves.
            if self.active is not None:return False
            if any(same_scoreboard(sig,old) for old in self.seen):
                self.active=sig;return False
            self.active=sig
            self.pending.append((snapshot,sig))
            self.seen.append(sig)
            self.seen=self.seen[-12:]
            return True

    def claim(self):
        with self.lock:
            return self.pending.pop(0)[0] if self.pending else None

    def remember_manual(self,image):
        sig=scoreboard_signature(image)
        with self.lock:
            self.pending=[(s,v) for s,v in self.pending if not same_scoreboard(sig,v)]
            if not any(same_scoreboard(sig,v) for v in self.seen):self.seen.append(sig)
            self.seen=self.seen[-12:]

    def retry(self,snapshot,now):
        sig=scoreboard_signature(snapshot.image)
        with self.lock:
            self.seen=[v for v in self.seen if not same_scoreboard(sig,v)]
            self.retry_at=now+3;self.retry_signature=sig
            if self.active is not None and same_scoreboard(sig,self.active):self.active=None

    def clear(self):
        with self.lock:self.pending.clear();self.seen.clear();self.retry_at=0;self.retry_signature=None;self.active=None;self.misses=0


def detect_scoreboard(image,read,*,wide=True):
    """Same visible title as F9, without Continue, HUD, or phase prerequisites."""
    from dbd_tracker.game_phase import exact_scoreboard_heading,in_match_overlay_heading
    from dbd_tracker.ocr_filters import local_text_contrast
    w,h=image.size
    title=image.crop((0,round(h*.045),round(w*.32),round(h*.18)))
    def verified(lines):
        if in_match_overlay_heading(lines):return False
        if exact_scoreboard_heading(lines):return True
        # OCR sometimes appends another UI token to the title. Require
        # the exact scoreboard word, not merely "match results".
        import re
        return any(conf>=.82 and re.search(r"\bMATCH\s+SCOREBOARD\b|\bТАБЛИЦА\s+(?:РЕЗУЛЬТАТОВ|МАТЧА)\b",text.upper()) for text,conf in lines)
    lines=read(title)
    if verified(lines):return True
    if verified(read(local_text_contrast(title))):return True
    if not wide:return False
    broader=image.crop((0,round(h*.015),round(w*.50),round(h*.29)))
    return verified(read(local_text_contrast(broader)))


class MatchScreenMonitor:
    """Dedicated lightweight title watcher and independent intro-banner worker."""
    def __init__(self,capture,models,language,enabled,need_map,map_callback,map_snapshot,stop,monitor=None,capture_banner=None):
        import queue
        self.capture=capture;self.models=models;self.language=language
        self.enabled=enabled;self.need_map=need_map;self.map_callback=map_callback
        self.map_snapshot=map_snapshot;self.stop=stop;self.monitor=monitor;self.capture_banner=capture_banner
        self.inbox=ScoreboardInbox();self.frames=queue.Queue(maxsize=1)
        self.error="";self.workers=[]
        self.last_title=None
        self.title_scoreboard=False
        self.engines={}

    def _reader(self,language,engines):
        from dbd_tracker.map_overlay import Ocr
        from pathlib import Path
        if language=="ru" and not (Path(self.models)/"cyrillic.onnx").is_file():language="en"
        if language not in engines:engines[language]=Ocr(self.models,language)
        return engines[language].read

    def start(self):
        import threading
        for target in (self._run,self._maps):
            worker=threading.Thread(target=target,daemon=True)
            self.workers.append(worker);worker.start()

    def close(self):
        self.inbox.clear()

    def _submit_map(self,image,at):
        import queue
        from dbd_tracker.map_overlay import region
        box=region((0,0,*image.size),"map")
        crop=image.crop(box)
        try:self.frames.get_nowait()
        except queue.Empty:pass
        try:self.frames.put_nowait((crop,at))
        except queue.Full:pass

    def _run(self):
        import time
        pass_number=0
        while not self.stop.is_set():
            start=time.monotonic()
            try:
                enabled=self.enabled()
                if not enabled:self.inbox.clear()
                need_map=self.need_map()
                if enabled or (need_map and self.capture_banner is None):
                    image=self.capture()
                    at=time.monotonic()
                    if self.monitor:self.monitor.capture("scoreboard_watch",True,(at-start)*1000)
                    if need_map and self.capture_banner is None:self._submit_map(image,at)
                    if enabled:
                        pass_number+=1
                        read=self._reader(self.language(),self.engines)
                        # The title is static; reuse only identical pixels,
                        # still compare the row contents on every positive frame.
                        w,h=image.size
                        title=image.crop((0,round(h*.015),round(w*.50),round(h*.29)))
                        import hashlib
                        token=hashlib.blake2b(title.tobytes(),digest_size=16).digest()
                        if token!=self.last_title or pass_number%3==0:
                            self.title_scoreboard=detect_scoreboard(image,read,wide=pass_number%3!=2)
                            self.last_title=token
                        if self.monitor:self.monitor.scan("scoreboard_watch",(time.monotonic()-at)*1000)
                        if self.title_scoreboard and not self.stop.is_set() and self.enabled():
                            self.inbox.offer(ScoreboardSnapshot(image,at,self.map_snapshot(at)))
                        elif not self.title_scoreboard:self.inbox.absent()
                    self.error=""
            except Exception as exc:
                self.error=str(exc)[:160]
                self.inbox.absent()
            self.stop.wait(max(.05,.75-(time.monotonic()-start)))

    def _maps(self):
        import queue
        import time
        from dbd_tracker.map_overlay import read_map_banner_evidence
        engines={}
        while not self.stop.is_set():
            start=time.monotonic()
            if not self.need_map():
                self.stop.wait(.4);continue
            try:
                if self.capture_banner is not None:
                    image=self.capture_banner();at=time.monotonic()
                    if self.monitor:self.monitor.capture("map_watch",True,(at-start)*1000)
                else:image,at=self.frames.get(timeout=.25)
                if time.monotonic()-at>5:continue
                read=self._reader(self.language(),engines)
                map_id,verified=read_map_banner_evidence(read,image)
                if self.monitor:self.monitor.scan("map_watch",(time.monotonic()-at)*1000)
                if map_id and not self.stop.is_set():self.map_callback(map_id,at,verified)
            except queue.Empty:pass
            except Exception:pass
            self.stop.wait(max(.05,.7-(time.monotonic()-start)))
