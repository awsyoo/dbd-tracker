"""Estimate hook-stage time exclusively from the visible sacrifice bar."""
from collections import deque
from dataclasses import dataclass, field
import math
import numpy as np

STAGE_SECONDS=70.0
# Two equal red cells under the player name. Relative to the portrait.
def bar_box(centre):
    x,y,d=centre
    return tuple(round(v) for v in (x+d*.65,y+d*.22,x+d*2.12,y+d*.54))

@dataclass(frozen=True)
class BarReading:
    fraction:float
    resolution:float  # one physical pixel, as part of the current stage

@dataclass(frozen=True)
class HookFace:
    stage:int
    remaining:float|None
    paused:bool=False
    measured:bool=False
    fraction:float=1.

def read_hook_bar(image):
    """Reject scenery: require a narrow, localized red band and contiguous cell fills.

    The two cells can drain in either direction; total filled length determines
    the stage. A missing/ambiguous bar is never interpreted as an empty one.
    """
    a=np.asarray(image.convert("RGB"),dtype=np.int16)
    h,w=a.shape[:2]
    if h<7 or w<26:return None
    r,g,b=a.transpose(2,0,1)
    rg=r-g
    edge=max(1,round(h*.18))
    bg=np.median(np.concatenate((rg[:edge],rg[-edge:]),axis=0),axis=0)
    red=(r>=38)&(rg>=12)&(r-b>=16)&(rg-bg>=9)
    # Select the strongest horizontal interior ridge; tolerate a slightly
    # shifted calibration and muted HUD without accepting a red background.
    lo,hi=max(1,round(h*.30)),min(h-1,round(h*.68))
    roi=red[lo:hi]
    if not roi.size:return None
    counts=roi.sum(axis=1)
    peak=int(np.argmax(counts))
    if counts[peak]<max(2,round(w*.019)):return None
    row=lo+peak
    neighbours=red[max(lo,row-1):min(hi,row+2)]
    mask=neighbours.sum(axis=0)>=max(1,math.ceil(len(neighbours)*.66))
    # Cells occupy known spans, ignoring the separator, outlines and margins.
    fills=[]
    widths=[]
    for left,right in ((.73,1.35),(1.39,2.01)):
        x0=round((left-.65)/1.47*w);x1=round((right-.65)/1.47*w)
        cell=mask[x0:x1];n=len(cell);widths.append(n)
        if n<9:return None
        # Ignore solitary speckles and fill interior one-pixel holes.
        cell=cell.copy()
        if n>2:cell[1:-1]|=cell[:-2]&cell[2:]
        points=np.flatnonzero(cell)
        if not len(points):fills.append(0.);continue
        if len(points)<2:return None
        extent=int(points[-1]-points[0]+1)
        if len(points)<extent*.87:return None
        if min(points[0],n-1-points[-1])>max(2,n*.12):return None
        fills.append(min(1.,extent/n))
    # At most one stage cell is partially consumed. Avoid treating unrelated
    # red scenery or an outline as a plausible two-cell bar.
    low,high=sorted(fills)
    if high<.86 and low>.10:return None
    if sum(fills)<.025:return None
    if mask.sum()-sum(round(f*n) for f,n in zip(fills,widths))>max(5,w*.10):return None
    return BarReading(sum(fills)/2,1/min(widths))


@dataclass
class HookStageTracker:
    """Track only confirmed hook observations, with bounded, robust rate estimation."""
    history:deque=field(default_factory=lambda:deque(maxlen=192))
    last:float|None=None
    stage:int|None=None
    fraction:float=0.
    resolution:float=0.
    rate:float|None=None
    paused:bool=False
    pending:tuple|None=None
    hits:int=0

    def reset(self):
        self.history.clear();self.last=None;self.stage=None;self.fraction=0.
        self.resolution=0.;self.rate=None;self.paused=False;self.pending=None;self.hits=0

    def observe(self,reading,now):
        if reading is None:
            # Keep the last measured value across isolated contrast failures.
            # The overlay lease still expires; never extrapolate through a gap.
            if self.last is None or now-self.last>1.5:self.reset()
            return
        if self.last is not None and now<=self.last:return
        if self.pending is not None and now<=self.pending[2]:return
        total=reading.fraction
        if not math.isfinite(total) or not 0<total<=1 or not 0<reading.resolution<=.15:
            self.reset();return
        stage=1 if total>.5 else 2
        value=max(0.,min(1.,2*total-(1 if stage==1 else 0)))
        q=reading.resolution
        if self.last is not None and now-self.last>2.5:self.reset()
        # A visible phase change or abrupt loss (failed checks etc.) needs
        # two consistent readings and resets the velocity history.
        if self.stage is None or stage!=self.stage or abs(value-self.fraction)>max(.10,4*q):
            if self.pending is None or stage!=self.pending[0] or abs(value-self.pending[1])>max(.07,3*q):
                self.pending=(stage,value,now);self.hits=1;return
            self.hits+=1
            if self.hits<2:return
            first=self.pending[2]
            self.history.clear();self.rate=None;self.paused=False
            self.stage=stage;self.fraction=value;self.last=now;self.resolution=q
            self.history.append((first,self.pending[1]))
            self.history.append((now,value));self.pending=None;self.hits=0
            return
        self.pending=None;self.hits=0
        # Isolated upward jitter is not regained hook time.
        if value>self.fraction+max(.035,2*q):self.reset();return
        self.last=now;self.resolution=q
        self.fraction=min(self.fraction,value)
        self.history.append((now,self.fraction))
        window=min(12.,max(5.5,STAGE_SECONDS*q*2.2+1.5))
        while len(self.history)>1 and now-self.history[0][0]>window:self.history.popleft()
        if len(self.history)<3:return
        # Long enough to distinguish a stationary pixel edge from a slow bar.
        # Recent pairs exclude tiny spans, so quantization does not dominate.
        recent=list(self.history)
        if len(recent)<3:return
        elapsed=now-recent[0][0]
        loss=recent[0][1]-self.fraction
        if elapsed>=max(3.5,STAGE_SECONDS*q*2.2) and loss<=q*.55:
            self.paused=True;self.rate=None;return
        if self.paused:
            if loss<=q*.55:return
            self.paused=False;self.rate=None
            self.history.clear();self.history.append((now,self.fraction));return
        if elapsed<2.8 or loss<q*1.65:return
        slopes=[(v-self.fraction)/(now-t) for t,v in recent if now-t>=2.8 and v-self.fraction>=q*1.2]
        if not slopes:return
        speed=float(np.median(slopes))*STAGE_SECONDS
        # Extremely large rates are likely a discrete penalty, not a drain
        # speed. Fall back to the measured remaining bar, not a guess.
        if .78<=speed<=1.22:speed=1.
        self.rate=speed if .12<=speed<=2.5 else None

    def face(self,now,max_age=1.5):
        if self.stage is None or self.last is None or now-self.last>max_age or self.pending is not None:return None
        base=self.fraction*STAGE_SECONDS
        # No blind countdown during a pause, stale reading or lost HUD.
        real=base/self.rate if self.rate and not self.paused else base
        return HookFace(self.stage,max(0.,min(599.,real)),self.paused,self.rate is not None,self.fraction)
