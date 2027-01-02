"""Recognition infrastructure. It neither captures the game nor owns game state."""
from collections import OrderedDict
from dataclasses import dataclass
import threading
import time

from dbd_tracker.capture_broker import CaptureCancelled
from dbd_tracker.game_state.observations import FrameStamp
from dbd_tracker.recognition.ocr import OCRPool
from dbd_tracker.recognition.detectors.portraits import PortraitDetector
from dbd_tracker.recognition.detectors.maps import MapBannerDetector
from dbd_tracker.recognition.detectors.scoreboard import ScoreboardDetector
from dbd_tracker.recognition.preprocessing import FrameProcessor
from dbd_tracker.recognition.scheduler import Priority, PriorityScheduler
from dbd_tracker.recognition.validation import fresh


@dataclass(frozen=True, slots=True)
class DetectorResult:
    detector: str
    frame: FrameStamp
    value: object
    processed_at: float


class RecognitionPipeline:
    def __init__(self, *, clock=time.monotonic):
        self.clock=clock
        self.frames=FrameProcessor()
        self.portraits=PortraitDetector()
        self.maps=MapBannerDetector()
        self.scoreboard=ScoreboardDetector()
        self._visual_lock=threading.Lock()
        self._visual_epoch=0
        self._visual_latest=OrderedDict()
        # Title detection, retained scoreboard processing and live OCR must
        # not wait on one another. Visual jobs have their own admission lane.
        self.live_scheduler=PriorityScheduler(max_pending=6)
        self.lobby_scheduler=PriorityScheduler(max_pending=2)
        self.phase_scheduler=PriorityScheduler(max_pending=2)
        self.title_scheduler=PriorityScheduler(max_pending=2)
        self.banner_scheduler=PriorityScheduler(max_pending=2)
        self.retained_scheduler=PriorityScheduler(max_pending=3)
        self.visual_scheduler=PriorityScheduler(max_pending=6,parallelism=2)
        self.live_ocr=OCRPool(self.live_scheduler)
        self.lobby_ocr=OCRPool(self.lobby_scheduler)
        self.phase_ocr=OCRPool(self.phase_scheduler)
        self.title_ocr=OCRPool(self.title_scheduler)
        self.banner_ocr=OCRPool(self.banner_scheduler)

    def analyze_live(self,frame,detector,operation,*,priority=Priority.HIGH,max_age=.5,valid=lambda:True):
        stamp=FrameStamp.from_frame(frame)
        if not isinstance(detector,str) or not detector or len(detector)>128:
            raise ValueError("Expected a stable detector stream name")
        def not_expired():
            return valid() and fresh(stamp.captured_at,max_age,now=self.clock())
        if not not_expired():
            raise CaptureCancelled("Expired live frame")
        with self._visual_lock:
            if stamp.window_epoch<self._visual_epoch:
                raise CaptureCancelled("Older capture generation")
            if stamp.window_epoch>self._visual_epoch:
                self._visual_epoch=stamp.window_epoch
                self._visual_latest.clear()
            previous=self._visual_latest.get(detector)
            if previous is not None and stamp.sequence<=previous.sequence:
                raise CaptureCancelled("Duplicate or older detector frame")
            self._visual_latest[detector]=stamp
            self._visual_latest.move_to_end(detector)
            # Stable detector/slot keys only; do not retain unlimited history.
            while len(self._visual_latest)>64:
                self._visual_latest.popitem(last=False)
        def current():
            if not not_expired():
                return False
            with self._visual_lock:
                return self._visual_epoch==stamp.window_epoch and self._visual_latest.get(detector)==stamp
        value=self.visual_scheduler.run(lambda:operation(self.frames.prepare(frame)),
            priority=priority,key=detector,revision=(stamp.window_epoch,stamp.sequence),
            valid=current,max_wait=max_age)
        if not current():
            raise CaptureCancelled("Superseded live detector result")
        # The owning game-state thread must still validate the stamp when the
        # result is delivered; a newer frame may be scheduled after this return.
        return DetectorResult(detector,stamp,value,self.clock())

    def run_retained(self,operation):
        # The upstream ScoreboardInbox already bounds and pins snapshots.
        # No freshness rule, replacement key or expiry of accepted F9 work.
        return self.retained_scheduler.run(operation,priority=Priority.CRITICAL,
                                           retained=True,max_wait=None)

    def stats(self):
        return {"frames": self.frames.stats(), "portraits":self.portraits.stats(), "maps":self.maps.stats(), "scoreboard":self.scoreboard.stats(),"live_ocr":self.live_scheduler.stats(),
                "lobby_ocr":self.lobby_scheduler.stats(),"phase_controls":self.phase_scheduler.stats(), "scoreboard_watch":self.title_scheduler.stats(),"map_watch":self.banner_scheduler.stats(),
                "retained":self.retained_scheduler.stats(),"visual":self.visual_scheduler.stats()}

    def close(self):
        for scheduler in (self.live_scheduler,self.lobby_scheduler,self.phase_scheduler,self.title_scheduler,self.banner_scheduler,self.retained_scheduler,self.visual_scheduler):
            scheduler.close()
        self.frames.prune(None)
        with self._visual_lock:
            self._visual_latest.clear()
