"""Bounded exact-pixel reuse and process-local, serialized OCR model sharing."""
from collections import OrderedDict
import hashlib
from dbd_tracker.recognition.ocr import LockedEngine, OCRPool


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

