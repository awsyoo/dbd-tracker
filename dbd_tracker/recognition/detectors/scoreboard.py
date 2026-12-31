"""Visual evidence of five regularly spaced name/score rows, independent of OCR."""
from collections import OrderedDict
from concurrent.futures import Future
from dataclasses import dataclass
from threading import Lock

import numpy as np
from PIL import Image, ImageFilter

from dbd_tracker.scoreboard_layout import ScoreboardLayout, height_normalized, locate


@dataclass(frozen=True,slots=True)
class ScoreboardEvidence:
    layout: ScoreboardLayout=ScoreboardLayout()
    names: int=0
    scores: int=0
    pairs: int=0

    @property
    def candidate(self):
        return self.names>=4 and self.scores>=4 and self.pairs>=3

    @property
    def strong(self):
        return self.layout.verified and self.candidate

    def accepts(self,heading):
        # Explicit counter-evidence vetoes even a convincing grid.
        return heading is not False and (self.strong or (self.candidate and heading is True))


def _integral(source):
    gray=source.resize((max(1,source.width//2),574),Image.Resampling.BOX).convert("L")
    a=np.asarray(gray,dtype=np.float32)
    baseline=np.asarray(gray.filter(ImageFilter.GaussianBlur(1.3)),dtype=np.float32)
    peak=float(np.percentile(a,99.5))
    ink=(a-baseline>=max(3.,peak*.035))&(a>=max(9.,peak*.30))
    return np.pad(ink.astype(np.int32).cumsum(0).cumsum(1),((1,0),(1,0)))


def _bands(integral,x,y,scale):
    """Text strokes must concentrate in two differently positioned row bands."""
    h,w=integral.shape[0]-1,integral.shape[1]-1
    def rect(left,top,right,bottom):
        l=np.clip(left,0,w);r=np.clip(right,0,w)
        t=np.clip(top,0,h);b=np.clip(bottom,0,h)
        return integral[b,r]-integral[t,r]-integral[b,l]+integral[t,l]
    def band(left,right,centre,radius,minimum):
        inner=rect(left,centre-radius,right,centre+radius+1)
        outside_radius=max(radius+3,round(radius*2.3))
        surround=rect(left,centre-outside_radius,right,centre+outside_radius+1)-inner
        # Adjacent equally textured scenery is not row text.
        good=(inner>=minimum)&(inner*(2*(outside_radius-radius))>=surround*(2*radius+1)*1.18)
        return good,inner
    names=0;scores=0;pairs=0;strength=0.
    for i in range(5):
        centre=y+round(i*58*scale)
        r=max(5,round(9*scale))
        n,ni=band(x-round(5*scale),x+round(242*scale),centre,r,max(8,round(14*scale)))
        s,si=band(x+round(241*scale),x+round(307*scale),centre+round(28*scale),r,max(5,round(8*scale)))
        names=names+n.astype(np.int16);scores=scores+s.astype(np.int16)
        pairs=pairs+(n&s).astype(np.int16)
        strength+=np.minimum(ni,100)+np.minimum(si,40)
    return names,scores,pairs,strength


def _search_rows(integral):
    """Coarse, bounded search; expensive colour-grid alignment runs only on candidates."""
    latest=None;best=-1.
    h,w=integral.shape[0]-1,integral.shape[1]-1
    if w<300 or integral[-1,-1]<100:return None
    # The common calibrated reference canvas avoids a full transform search.
    n,s,p,_=_bands(integral,np.int32(134),np.int32(149),1.)
    if n>=4 and s>=4 and p>=3:
        return ScoreboardEvidence(ScoreboardLayout(),int(n),int(s),int(p))
    for scale in (.65,.72,.8,.87,.94,1.,1.07,1.15,1.23,1.30):
        xs=np.arange(max(18,round(50*scale)),min(round(w*.62),w-round(312*scale)),5,dtype=np.int32)[None,:]
        ys=np.arange(70,min(300,h-round(266*scale)),3,dtype=np.int32)[:,None]
        if not xs.size or not ys.size:continue
        n,s,p,strength=_bands(integral,xs,ys,scale)
        eligible=(n>=4)&(s>=4)&(p>=3)
        if not np.any(eligible):continue
        rank=np.where(eligible,p*1000+(n+s)*100+strength*.02-abs(scale-1)*10,-1.)
        i,j=np.unravel_index(int(rank.argmax()),rank.shape)
        if rank[i,j]>best:
            best=float(rank[i,j])
            latest=ScoreboardEvidence(ScoreboardLayout(scale,float(xs[0,j]*2-268*scale),
                                                        float(ys[i,0]*2-298*scale)),
                                      int(n[i,j]),int(s[i,j]),int(p[i,j]))
    return latest


def inspect_scoreboard(image,*,source=None,layout=None):
    """A heading is never sufficient. Colour grid + text rows can stand alone."""
    try:source=height_normalized(image) if source is None else source
    except (ValueError,TypeError):return ScoreboardEvidence()
    integral=_integral(source)
    # A manual reader may already have the exact perk-grid transform.
    if layout is None or not layout.verified:
        candidate=_search_rows(integral)
        if candidate is None:return ScoreboardEvidence()
        if layout is None:layout=locate(source)
    else:candidate=None
    if layout is not None and layout.verified:
        x=np.int32(round((layout.x+268*layout.scale)/2))
        y=np.int32(round((layout.y+298*layout.scale)/2))
        names,scores,pairs,_=_bands(integral,x,y,layout.scale)
        exact=ScoreboardEvidence(layout,int(names),int(scores),int(pairs))
        if exact.candidate:return exact
    return candidate or ScoreboardEvidence()


class ScoreboardDetector:
    """Share frame-specific visual evidence between phase and automatic capture."""
    def __init__(self):
        self._cache=OrderedDict();self._pending={};self._lock=Lock();self._hits=0;self._calls=0

    def inspect(self,image,at=None):
        stamp=getattr(at,"stamp",None)
        key=(stamp.window_epoch,stamp.frame_id,image.size) if stamp is not None else None
        with self._lock:
            if key in self._cache:
                self._hits+=1;self._cache.move_to_end(key);return self._cache[key]
            pending=self._pending.get(key) if key is not None else None
            if pending is None:
                pending=Future();owner=True;self._calls+=1
                if key is not None:self._pending[key]=pending
            else:
                owner=False;self._hits+=1
        if not owner:
            try:return pending.result(timeout=.75)
            except TimeoutError:return ScoreboardEvidence()
        try:
            result=inspect_scoreboard(image)
            if key is not None:
                with self._lock:
                    self._cache[key]=result;self._cache.move_to_end(key)
                    while len(self._cache)>12:self._cache.popitem(last=False)
            pending.set_result(result)
            return result
        except BaseException as exc:
            pending.set_exception(exc)
            raise
        finally:
            if key is not None:
                with self._lock:self._pending.pop(key,None)

    def stats(self):
        with self._lock:return {"inferences":self._calls,"hits":self._hits,"cached":len(self._cache)}
