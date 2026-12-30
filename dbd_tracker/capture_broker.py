"""Share fresh visible game frames across background consumers, never F9."""
import threading
import time
from dbd_tracker.performance_monitor import PerformanceMonitor


class CaptureCancelled(RuntimeError):
    pass


class CaptureBroker:
    def __init__(self, grab=None, clock=time.monotonic, max_age=.13, can_share=lambda:True, close_grab=None):
        self._grab=grab
        self._close_grab=close_grab
        self._clock=clock
        self.max_age=max_age
        self.can_share=can_share
        self._lock=threading.Lock()
        self._frame=None
        self._counts=(0,0)  # native, shared
        self._closed=False
        self.monitor=PerformanceMonitor(clock)

    def capture(self, game, consumer, box, valid, *, include_timestamp=False, borrow_full=False):
        """Return an independent crop and whether a native grab was necessary.

        With include_timestamp, also return the original monotonic capture time,
        even for frames shared by another module.
        Internal crop-only scanners may borrow a full frame; they must never
        mutate it or expose it to callers. Default crops remain independent.

        A consumer never receives the same snapshot twice; independent
        confirmations still require independent frames. Validate focus/cancel
        inside the lock, since a worker may have waited for another capture.
        """
        started=time.perf_counter()
        if not self._lock.acquire(timeout=.5):
            raise CaptureCancelled("Capture queue busy")
        try:
            def check():
                if self._closed or not valid():
                    self._frame=None
                    raise CaptureCancelled("Capture cancelled")
            check()
            a,b,c,d=game.bbox
            x,y,r,t=box
            if not (a<=x<r<=c and b<=y<t<=d):raise ValueError("Invalid shared capture bounds")
            if self._grab is None:
                from PIL import ImageGrab
                grab=ImageGrab.grab
            else:grab=self._grab
            # Single active module: avoid allocating the full game image just
            # to consume a tiny crop, and retain nothing for hypothetical peers.
            if not self.can_share():
                self._frame=None
                before=self._clock()
                image=grab(bbox=box,all_screens=True)
                captured_at=(before+self._clock())/2
                check()
                native,shared=self._counts;self._counts=(native+1,shared)
                self.monitor.capture(consumer,True,(time.perf_counter()-started)*1000)
                return (image,True,captured_at) if include_timestamp else (image,True)
            now=self._clock()
            frame=self._frame
            if frame is not None and frame[0]==game and now-frame[1]<=self.max_age and consumer not in frame[3]:
                _,captured_at,image,used=frame
                native=False
            else:
                self._frame=None
                image=grab(bbox=game.bbox,all_screens=True)
                used=set()
                captured_at=(now+self._clock())/2
                self._frame=(game,captured_at,image,used)
                native=True
            check()
            used.add(consumer)
            native_count,shared_count=self._counts
            self._counts=(native_count+int(native),shared_count+int(not native))
            result=image if borrow_full and box==game.bbox else image.crop((x-a,y-b,r-a,t-b))
            self.monitor.capture(consumer,native,(time.perf_counter()-started)*1000)
            return (result,native,captured_at) if include_timestamp else (result,native)

        finally:
            self._lock.release()

    def prune(self, blocked=False):
        """Release the one cached image promptly without blocking the UI."""
        if not self._lock.acquire(blocking=False):return
        try:
            if self._frame is not None and (blocked or self._clock()-self._frame[1]>self.max_age):
                self._frame=None
        finally:self._lock.release()

    def close(self):
        self._closed=True
        self.prune(True)
        if self._close_grab is not None:self._close_grab()

    def stats(self):
        native,shared=self._counts
        return {"native_grabs":native,"shared_grabs":shared,"requests":native+shared}
