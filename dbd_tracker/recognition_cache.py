"""Bounded exact-pixel reuse and process-local, serialized OCR model sharing."""
from collections import OrderedDict
from contextlib import contextmanager
from dbd_tracker.capture_broker import CaptureCancelled
import hashlib
import threading
import weakref


class ExactFeatures:
    """Only deterministic functions; animation/transition detection stays live."""
    def __init__(self,limit=64):
        self.limit=limit
        self.cache=OrderedDict()
        self.hits=0
        self.calls=0

    def read(self,fn,image):
        # Hashing a large moving region can cost more than its detector.
        if image.width*image.height>16384:
            self.calls+=1;return fn(image)
        key=(fn,image.mode,image.size,hashlib.blake2b(image.tobytes(),digest_size=16).digest())
        if key in self.cache:
            self.hits+=1;self.cache.move_to_end(key)
            return self.cache[key]
        self.calls+=1
        result=fn(image)
        self.cache[key]=result
        if len(self.cache)>self.limit:self.cache.popitem(last=False)
        return result


class LockedEngine:
    def __init__(self,engine,local):
        self.engine=engine;self.local=local
        self.lock=threading.Lock()

    def __call__(self,*args,**kwargs):
        # RapidOCR may mutate internal buffers; do not use one instance
        # simultaneously from different overlay workers.
        if not self.lock.acquire(timeout=10):raise CaptureCancelled("OCR queue busy")
        try:
            valid=getattr(self.local,"valid",None)
            if valid is not None and not valid():raise CaptureCancelled("OCR cancelled")
            return self.engine(*args,**kwargs)
        finally:self.lock.release()


class OCRPool:
    """One model per path/language while a controller owns it; no global pin."""
    def __init__(self):
        self.lock=threading.Lock()
        self.engines=weakref.WeakValueDictionary();self.local=threading.local()

    def get(self,key,factory):
        with self.lock:
            engine=self.engines.get(key)
            if engine is None:
                engine=LockedEngine(factory(),self.local)
                self.engines[key]=engine
            return engine

    @contextmanager
    def guard(self,valid):
        """Revalidate queued inference after waiting for the shared model."""
        old=getattr(self.local,"valid",None)
        self.local.valid=valid
        try:yield
        finally:self.local.valid=old
