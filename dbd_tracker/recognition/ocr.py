"""One bounded OCR admission interface, compatible with stage-2 consumers."""
from contextlib import contextmanager
import threading
import weakref

from dbd_tracker.capture_broker import CaptureCancelled
from dbd_tracker.recognition.scheduler import Priority


class LockedEngine:
    def __init__(self, engine, local, scheduler=None):
        self.engine=engine
        self.local=local
        self.scheduler=scheduler
        self.lock=threading.Lock()

    def __call__(self,*args,**kwargs):
        return self._invoke(lambda:self.engine(*args,**kwargs))

    def recognize_packed(self,image,boxes):
        from dbd_tracker.recognition.lobby_lines import recognize_packed
        return self._invoke(lambda:self.engine.recognize_packed(image,boxes) if hasattr(self.engine,"recognize_packed") else recognize_packed(self.engine,image,boxes))

    def _invoke(self,operation):
        valid=getattr(self.local,"valid",None) or (lambda:True)
        def invoke():
            # Preserve serialization for standalone callers as well; RapidOCR
            # may mutate internal buffers and the native worker owns one pipe.
            if not self.lock.acquire(timeout=10):
                raise CaptureCancelled("OCR queue busy")
            try:
                if not valid():
                    raise CaptureCancelled("OCR cancelled")
                return operation()
            finally:
                self.lock.release()
        if self.scheduler is None:
            return invoke()
        return self.scheduler.run(invoke,valid=valid,
            priority=getattr(self.local,"priority",Priority.NORMAL),
            key=getattr(self.local,"key",None),
            max_wait=getattr(self.local,"max_wait",3.))


class OCRPool:
    """One weakly held model per model path/language within an isolation lane."""
    def __init__(self,scheduler=None):
        self.lock=threading.Lock()
        self.engines=weakref.WeakValueDictionary()
        self.local=threading.local()
        self.scheduler=scheduler

    def get(self,key,factory):
        with self.lock:
            engine=self.engines.get(key)
            if engine is None:
                engine=LockedEngine(factory(),self.local,self.scheduler)
                self.engines[key]=engine
            return engine

    @contextmanager
    def guard(self,valid,*,priority=Priority.NORMAL,key=None,max_wait=3.):
        missing=object()
        previous={name:getattr(self.local,name,missing) for name in ("valid","priority","key","max_wait")}
        self.local.valid=valid
        self.local.priority=priority
        self.local.key=key
        self.local.max_wait=max_wait
        try:
            yield
        finally:
            for name,value in previous.items():
                if value is missing:
                    if hasattr(self.local,name):
                        delattr(self.local,name)
                else:
                    setattr(self.local,name,value)
