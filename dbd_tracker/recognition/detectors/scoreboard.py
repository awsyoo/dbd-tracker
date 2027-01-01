"""Visual evidence of five regularly spaced name/score rows, independent of OCR."""
from collections import OrderedDict
from concurrent.futures import Future
from dataclasses import dataclass
from threading import Lock

import numpy as np
from PIL import Image, ImageFilter

from dbd_tracker.scoreboard_layout import ScoreboardLayout, height_normalized, locate, standard_row_structure


@dataclass(frozen=True,slots=True)
class ScoreboardEvidence:
    layout: ScoreboardLayout=ScoreboardLayout()
    names: int=0
    scores: int=0
    pairs: int=0
    dividers: bool=False
    calibrated: bool=False

    @property
    def candidate(self):
        if self.calibrated:return self.pairs>=2
        return (self.names>=4 and self.scores>=4 and self.pairs>=3) or (self.dividers and self.pairs>=2)

    @property
    def strong(self):
        return self.layout.verified and self.names>=4 and self.scores>=4 and self.pairs>=3

    def accepts(self,heading):
        # Explicit counter-evidence vetoes even a convincing grid.
        if self.calibrated:return heading is True and self.candidate
        return heading is not False and (self.strong or (self.candidate and heading is True))


@dataclass(frozen=True,slots=True)
class CalibratedRow:
    identity: tuple
    score: tuple
    outcome: tuple|None
    perks: tuple
    fragment: tuple


@dataclass(frozen=True,slots=True)
class CalibratedScoreboard:
    """Exact user-approved screenshot coordinates. No search or extrapolation."""
    title: tuple|None
    rows: tuple[CalibratedRow,...]

    @classmethod
    def from_store(cls,calibration,size):
        template_mode=getattr(calibration,"svg_templates",False)
        keys=[] if template_mode else ["scoreboard.title"]
        for i in range(1,6):
            keys.extend((f"scoreboard.identity.{i}",f"scoreboard.score.{i}"))
            if i<5:keys.append(f"scoreboard.outcome.{i}")
            keys.extend(f"scoreboard.perk.{i}.{j}" for j in range(1,5))
        boxes=calibration.boxes(keys,size)
        if boxes is None or len(boxes)!=len(keys):return None
        def valid(box):
            try:l,t,r,b=box
            except (TypeError,ValueError):return False
            return all(type(v) is int for v in (l,t,r,b)) and 0<=l<r<=size[0] and 0<=t<b<=size[1] and min(r-l,b-t)>=3
        if not all(valid(box) for box in boxes):return None
        values=dict(zip(keys,boxes));rows=[]
        for i in range(1,6):
            identity=tuple(values[f"scoreboard.identity.{i}"])
            score=tuple(values[f"scoreboard.score.{i}"])
            outcome=tuple(values[f"scoreboard.outcome.{i}"]) if i<5 else None
            perks=tuple(tuple(values[f"scoreboard.perk.{i}.{j}"]) for j in range(1,5))
            fragment=calibration.box(f"scoreboard.row.{i}",size)
            rows.append(CalibratedRow(identity,score,outcome,perks,tuple(fragment) if valid(fragment) else identity))
        return cls(tuple(values["scoreboard.title"]) if not template_mode else None,tuple(rows))


def calibrated_text_ink(image):
    """Cheap local evidence to reject empty regions. Not an OCR or geometry search."""
    gray=image.convert("L")
    gray.thumbnail((224,42),Image.Resampling.BOX)
    a=np.asarray(gray,dtype=np.float32)
    if not a.size or np.percentile(a,99)-np.percentile(a,15)<5:return False
    blurred=np.asarray(gray.filter(ImageFilter.GaussianBlur(1.2)),dtype=np.float32)
    ink=(a-blurred>=max(2.,float(np.percentile(a,99))*.025))
    return int(ink.sum())>=max(4,int(a.size*.007))


def inspect_calibrated(image,regions):
    """Examine only field rectangles, after the calibrated title is confirmed."""
    if regions is None:return ScoreboardEvidence(calibrated=True)
    names=scores=pairs=0
    for row in regions.rows:
        n=calibrated_text_ink(image.crop(row.identity))
        s=calibrated_text_ink(image.crop(row.score))
        names+=n;scores+=s;pairs+=n and s
    return ScoreboardEvidence(ScoreboardLayout(verified=True),names,scores,pairs,calibrated=True)


def score_line_candidate(image):
    """Cheap guard for an isolated one-line score, not textured scenery.
    Never reads pixels outside the supplied score rectangle."""
    gray=image.convert("L")
    gray.thumbnail((180,64))
    a=np.asarray(gray,dtype=np.float32)
    if min(a.shape)<5:return False
    peak=float(np.percentile(a,99))
    if peak-float(np.percentile(a,40))<15:return False
    bg=np.asarray(gray.filter(ImageFilter.GaussianBlur(1.8)),dtype=np.float32)
    ink=(a-bg>max(5.,peak*.06))&(a>max(24,peak*.60))
    y,x=np.nonzero(ink)
    if len(x)<max(5,a.size*.003):return False
    low,high=np.percentile(y,[2,98])
    return high-low<=a.shape[0]*.78 and np.max(ink.sum(1))>=max(3,a.shape[1]*.04)


def template_scoreboard_confirmed(image, regions, read, *, fast_read=None):
    """The approved SVG has no title. Require row structure and four distinct
    numeric score cells, not additional heading pixels or a geometry search."""
    import re
    evidence=inspect_calibrated(image,regions)
    if evidence.pairs<4:return False
    confirmed=0
    def numerical(lines):
        return any(conf>=.80 and re.fullmatch(r"[0-9]{1,6}",re.sub(r"[\s,.]","",str(text))) for text,conf in lines)
    deferred=[]
    for row in regions.rows:
        crop=image.crop(row.score)
        if fast_read is not None:
            from PIL import ImageOps
            prepared=ImageOps.autocontrast(crop.convert("L"),cutoff=1)
            if prepared.height<48:prepared=prepared.resize((max(1,round(prepared.width*48/prepared.height)),48),Image.Resampling.BICUBIC)
            if numerical(fast_read(prepared)):
                confirmed+=1;continue
        deferred.append(crop)
    # The normal detector is only used on cells which could not be read
    # directly. Reject as soon as four numeric scores become impossible.
    for i,crop in enumerate(deferred):
        if confirmed>=4 and fast_read is not None:break
        if confirmed+len(deferred)-i<4:break
        if numerical(read(crop)):confirmed+=1
        elif fast_read is not None:
            from dbd_tracker.ocr_filters import local_text_contrast
            if numerical(read(local_text_contrast(crop))):confirmed+=1
    return confirmed>=4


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


def reader_layout(source,layout):
    """If a colour-only transform disagrees with the text rows, prefer a
    standard-aligned review over confidently cutting arbitrary banner art.
    A fallback chosen without structural proof is never auto-committed.
    """
    if not layout.verified or abs(source.width-2048)>45:return layout
    if abs(layout.scale-1)<=.022 and abs(layout.x)<=12 and abs(layout.y)<=14:return layout
    integral=_integral(source)
    n,s,p,_=_bands(integral,np.int32(134),np.int32(149),1.)
    if n<4 or s<4 or p<3:return layout
    x=np.int32(round((layout.x+268*layout.scale)/2))
    y=np.int32(round((layout.y+298*layout.scale)/2))
    an,ass,ap,_=_bands(integral,x,y,layout.scale)
    if an<4 or ass<4 or ap<3:return ScoreboardLayout()
    return layout


def inspect_scoreboard(image,*,source=None,layout=None):
    """A heading is never sufficient. Colour grid + text rows can stand alone."""
    try:source=height_normalized(image) if source is None else source
    except (ValueError,TypeError):return ScoreboardEvidence()
    integral=_integral(source)
    # A manual reader may already have the exact perk-grid transform.
    if layout is None or not layout.verified:
        candidate=_search_rows(integral)
        if candidate is None:
            # Dim/hidden opponent rows may defeat the text density test;
            # divisions and at least two rows allow heading OCR to decide.
            if standard_row_structure(source):
                n,s,p,_=_bands(integral,np.int32(134),np.int32(149),1.)
                return ScoreboardEvidence(ScoreboardLayout(verified=True),int(n),int(s),int(p),True)
            return ScoreboardEvidence()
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
    def __init__(self,calibration=None):
        self._cache=OrderedDict();self._pending={};self._lock=Lock();self._hits=0;self._calls=0
        self.calibration=calibration

    def inspect(self,image,at=None):
        stamp=getattr(at,"stamp",None)
        regions=CalibratedScoreboard.from_store(self.calibration,image.size) if self.calibration is not None else None
        if self.calibration is not None and regions is None:return ScoreboardEvidence(calibrated=True)
        key=(stamp.window_epoch,stamp.frame_id,image.size,regions) if stamp is not None else None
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
            result=inspect_calibrated(image,regions) if self.calibration is not None else inspect_scoreboard(image)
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
