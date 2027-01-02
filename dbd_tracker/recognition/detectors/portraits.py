"""Canonical, pixel-only portrait classification shared by the live consumers."""
from collections import OrderedDict
from concurrent.futures import Future
from hashlib import blake2b
from math import isfinite
import threading

import numpy as np

from dbd_tracker.capture_broker import CaptureCancelled
from dbd_tracker.recognition.observations import PortraitReading

STATES=("free","injured","downed","carried","hooked","sacrificed","dead","escaped")
MOBILE=("free","injured")


class PortraitDetector:
    """Small exact-pixel cache; never retain screenshots or infer a transition.

    All live consumers use the same immutable reference revision and reading.
    An in-flight result from an obsolete calibration cannot enter the cache.
    """
    def __init__(self,*,max_entries=192):
        if max_entries<1:raise ValueError("Invalid portrait cache size")
        self._limit=max_entries
        self._lock=threading.Lock()
        self._cache=OrderedDict()
        self._pending={}
        self._refs={}
        self._revision=0
        self._calls=0
        self._hits=0

    def set_references(self,references):
        normalized={}
        for name in STATES:
            rows=[]
            for raw in (references or {}).get(name,())[:32]:
                try:
                    vector=np.asarray(raw,dtype=np.float32)
                    norm=float(np.linalg.norm(vector))
                    if vector.shape==(128,) and np.isfinite(vector).all() and isfinite(norm) and norm>.01:
                        rows.append(tuple(float(x) for x in vector/norm))
                except (ValueError,TypeError,OverflowError):pass
            if rows:normalized[name]=tuple(rows)
        with self._lock:
            if normalized==self._refs:return
            self._refs=normalized
            self._revision+=1
            self._cache.clear()

    @staticmethod
    def _key(image):
        return (image.mode,image.size,blake2b(image.tobytes(),digest_size=16).digest())

    def _read(self,image,kind,operation):
        # Only small exact crops are cached. Retained values carry no pixels.
        fingerprint=self._key(image) if image.width*image.height<=65536 else None
        with self._lock:
            revision=self._revision;refs=self._refs
            key=(kind,revision,fingerprint) if fingerprint is not None else None
            if key is not None and key in self._cache:
                self._hits+=1;self._cache.move_to_end(key)
                return self._cache[key]
            pending=self._pending.get(key) if key is not None else None
            if pending is None:
                pending=Future()
                if key is not None:self._pending[key]=pending
                self._calls+=1;owner=True
            else:
                self._hits+=1;owner=False
        if not owner:
            # A stalled or cancelled worker cannot indefinitely block another.
            try:return pending.result(timeout=.35)
            except TimeoutError as exc:raise CaptureCancelled("Portrait inference is busy") from exc
        try:
            value=operation(refs)
            with self._lock:
                if revision!=self._revision:
                    raise CaptureCancelled("Portrait calibration changed")
                if key is not None:
                    self._cache[key]=value
                    while len(self._cache)>self._limit:self._cache.popitem(last=False)
            pending.set_result(value)
            return value
        except BaseException as exc:
            pending.set_exception(exc)
            raise
        finally:
            if key is not None:
                with self._lock:self._pending.pop(key,None)

    def read(self,image):
        from dbd_tracker.timeline_hud import classify_state
        def classify(refs):
            name,strength=classify_state(image,local_refs=refs)
            strength=float(strength)
            if not isfinite(strength):return PortraitReading(None,0.)
            strength=max(0.,min(1.,strength))
            return PortraitReading(name if name in STATES and strength>=.65 else None,strength)
        return self._read(image,"portrait",classify)

    def read_state(self,image):
        reading=self.read(image)
        return reading.state,reading.strength

    def read_slot(self,capture,centre,*,wide=False):
        from dbd_tracker.hook_timers import core_box
        result=self.read(capture(core_box(centre)))
        if wide and (result.state in (None,"free") or result.state in ("downed","carried") and result.strength<.80):
            # A face partially outside the narrow central crop can be
            # recovered from a slightly larger core, still inside its circle.
            x,y,d=centre;half=d*.41
            image=capture((round(x-half),round(y-half),round(x+half),round(y+half)))
            # Mask the corners of the wider square: the verified portrait
            # circle remains the only source of pixels.
            from PIL import Image,ImageDraw
            mask=Image.new("L",image.size);cx,cy=image.width/2,image.height/2
            ImageDraw.Draw(mask).ellipse((cx-d/2,cy-d/2,cx+d/2,cy+d/2),fill=255)
            retry=self.read(Image.composite(image,Image.new(image.mode,image.size),mask))
            # The outer portion can contain the slashes or the bottom of a
            # downed glyph omitted by the narrow core. Prefer corroborated
            # positive evidence, never a weak healthy retry over injury.
            if retry.state in ("injured","downed","carried") and retry.strength>=.90:return retry
            if result.state is None and (retry.state in MOBILE or retry.state=="hooked" and retry.strength>=.90):return retry
        return result

    def read_slots(self,capture,centres,*,wide=False):
        centres=tuple(centres)
        if len(centres)!=4:raise ValueError("Expected four portrait positions")
        return tuple(self.read_slot(capture,c,wide=True) if wide else self.read_slot(capture,c) for c in centres)

    def stats(self):
        with self._lock:
            return {"inferences":self._calls,"hits":self._hits,"cached":len(self._cache),
                    "pending":len(self._pending),"reference_revision":self._revision}
