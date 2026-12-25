"""Recognition of visible HUD features, using local numerical descriptors only."""
from functools import lru_cache
import json
from pathlib import Path
import numpy as np
from PIL import Image
from hook_timers import descriptor, core_box, observe_icon, classify_observation, builtin_references, score_bank

@lru_cache(maxsize=1)
def references():
    try:
        data=json.loads((Path(__file__).parent/'assets/timeline-hud-features.json').read_text(encoding='utf-8'))
        return {k:np.asarray(v,dtype=np.float32) for k,v in data['references'].items()} if data['version']==1 else {}
    except (OSError,ValueError,KeyError,TypeError):return {}

def classify_state(image):
    obs=observe_icon(image);refs=references()
    scores={k:score_bank(obs.vector,refs.get(k,())) for k in ('free','injured','downed','carried','hooked','sacrificed','dead','escaped')}
    base,confidence=classify_observation(obs,builtin_references())
    ranked=sorted(scores,key=scores.get,reverse=True)
    best,runner=ranked[:2];s=scores[best]
    if s>=.77 and s-scores[runner]>=.025:
        if best!='free' or base not in ('hooked','downed','carried','dead','escaped','sacrificed'):
            return best,s
    if base=='free' and scores['injured']>=.73 and scores['injured']>=scores['free']-.025:
        # Avoid calling unresolved slashed portraits healthy.
        return None,max(scores.values())
    return base,confidence

def crop(capture,box):return capture(tuple(round(v) for v in box))

def deep_wound(image):
    a=np.asarray(image.convert('RGB').resize((112,18)),dtype=np.int16)
    r,g,b=a.transpose(2,0,1)
    mask=(r>=55)&(g>=45)&(r>=g*.95)&(r<g*1.70)&(g>b*1.5)&(r-b>24)
    # Horizontal bars need repeated adjacent rows, not scattered yellow pixels.
    coverage=mask.mean(1)
    row=coverage>.60
    # The yellow strip is thin and bounded above/below, unlike yellow scenery.
    return any(row[i] and row[i+1] and min(coverage[:i])<.32 and min(coverage[i+2:])<.32
               for i in range(1,len(row)-2))

def chase_marker(image,history=None):
    """Side tendrils only; the permanent obsession outline is not chase evidence.
    For obsession, require motion of the long side arms, not brightness alone.
    """
    a=np.asarray(image.convert('RGB').resize((126,95)),dtype=np.int16)
    low=a.min(2);sat=a.max(2)-low
    mask=(low>60)&(sat<29)&(low>np.median(low)+22)
    bright=(low>140)&(sat<35)
    # Reject the circular killer-specific chains independently of the side arms.
    if bright[:32,25:101].sum()>55 and bright[65:,25:101].sum()>55:return None
    upper_left=mask[5:48,3:42].sum();upper_right=mask[5:48,84:123].sum()
    lower_left=mask[50:90,3:42].sum();lower_right=mask[50:90,84:123].sum()
    # Long brackets extend along both sides. Once detected, retain the classification
    # through dim or animated frames; only reset on entering a new match/profile.
    long_arms=upper_left>=35 and upper_right>=35
    if history is not None:
        history["obsession"]=history.get("obsession",False) or long_arms
    obsession=long_arms or (history is not None and history.get("obsession",False))
    if obsession:
        sides=np.concatenate((mask[5:90,3:42],mask[5:90,84:123]),axis=1)
        old=history.get("sides") if history is not None else None
        if history is not None:history["sides"]=sides
        if old is None:return False
        # Movement must change both sides substantially; static obsession brackets
        # or minor background/brightness variation do not count.
        diff=np.logical_xor(sides,old)
        union=np.logical_or(sides,old)
        motion=[diff[:,i:j].sum()/max(1,union[:,i:j].sum()) for i,j in ((0,39),(39,78))]
        bilateral=all(q>=.45 for q in motion)
        return bool(bilateral and upper_left>=35 and upper_right>=35 and lower_left>=40 and lower_right>=35)
    return bool(lower_left>=40 and lower_right>=30)


def gate_ready(image):
    v=descriptor(image);refs=references()
    yes=score_bank(v,refs.get('exit_ready',()));no=score_bank(v,refs.get('generator_hud',()))
    if yes>=.77 and yes-no>=.055:return True
    if no>=.76 and no-yes>=.045:return False
    return None

def collapse_bar(image):
    a=np.asarray(image.convert('RGB').resize((300,85)),dtype=np.float32)
    lum=a.mean(2)
    diff=lum[3:-3]-np.maximum(lum[:-6],lum[6:])
    # Grey bar and red/orange bar both have a strong horizontal brightness ridge.
    red=a[:,:,0];rdiff=red[3:-3]-np.maximum(red[:-6],red[6:])
    gold=(a[:,:,0]>a[:,:,2]*1.55)&(a[:,:,0]>a[:,:,1]*1.03)&(a[:,:,0]>100)
    ridge=(gold[3:-3]&((red[3:-3]-np.minimum(red[:-6],red[6:]))>20))
    return bool(np.max(ridge.mean(1))>=.58 or np.max((diff>22).mean(1))>=.58 or np.max(((rdiff>38)&(red[3:-3]>a[3:-3,:,1]*1.4)).mean(1))>=.58)

def match_feature(image,prefix,labels,threshold=.77,margin=.035):
    v=descriptor(image);refs=references()
    values=sorted(((score_bank(v,refs.get(prefix+k,())),k) for k in labels),reverse=True)
    return values[0][1] if values[0][0]>=threshold and values[0][0]-values[1][0]>=margin else None

ACTIVITY_TYPES=("repair","heal_other","self_heal","bless_totem","cleanse_totem","killer_interaction","open_exit","recover_dying","invocation","open_chest")

def activity_shape(image):
    """Normalized contrast silhouette. The brightness ring is not the symbol."""
    a=np.asarray(image.convert("L"),dtype=np.float32)
    if min(a.shape)<8:return None
    lo,hi=np.percentile(a,[25,98])
    if hi-lo<24:return None
    mask=(a>lo+.57*(hi-lo))
    yy,xx=np.nonzero(mask)
    if len(xx)<max(8,a.size*.045) or len(xx)>a.size*.70:return None
    x0,x1=xx.min(),xx.max()+1;y0,y1=yy.min(),yy.max()+1
    if min(x1-x0,y1-y0)<4:return None
    # Squared bounding box retains the original proportions, plus a dark margin.
    symbol=Image.fromarray((mask[y0:y1,x0:x1]*255).astype(np.uint8))
    side=max(symbol.size)+max(4,round(max(symbol.size)*.18))
    square=Image.new("L",(side,side));square.paste(symbol,((side-symbol.width)//2,(side-symbol.height)//2))
    return descriptor(square)

def activity(image):
    # First try the ten different HUD glyphs independently of the progress ring.
    w,h=image.size
    inner=image.crop((round(w*.12),round(h*.12),round(w*.88),round(h*.88)))
    v=activity_shape(inner);refs=references()
    ranks=sorted(((score_bank(v,refs.get("activity_symbol_"+k,())),k) for k in ACTIVITY_TYPES),reverse=True)
    if (ranks[0][0]>=.82 and ranks[0][0]-ranks[1][0]>=.06) or (ranks[0][0]>=.78 and ranks[0][0]-ranks[1][0]>=.12):return ranks[0][1]
    return match_feature(image,"activity_",("repair","heal_other","self_heal","idle"),.78,.04)

def hook_ticks(image):
    a=np.asarray(image.convert("L").resize((31,31)),dtype=np.float32)
    # At each expected tick there must be a sustained, narrow vertical ridge.
    def ridge(x):
        centre=a[5:26,x-1:x+2].mean(1)
        sides=np.maximum(a[5:26,x-5:x-2].mean(1),a[5:26,x+3:x+6].mean(1))
        return (centre-sides>23).mean()>=.65
    first,second=ridge(10),ridge(19)
    return 2 if first and second else 1 if first else None

def objective(image):
    return match_feature(image,"objective_",("generator","exit","hatch"),.77,.045)


def hud_objectives(crop,x,y,d,with_role=False):
    """Isolated door, hatch, generator glyphs for both HUD layouts."""
    def glyph(cx,half=.33):
        return crop((x+d*(cx-half),y+d*.88,x+d*(cx+half),y+d*1.57))
    def score(im,label):
        return score_bank(descriptor(im),references().get(label,()))
    candidates=[]
    for role,exit_x,gen_x,digit_x,hatch_x in (("killer",.95,1.43,.82,1.80),("survivor",0,.52,-.20,1.08)):
        ex=score(glyph(exit_x),"objective_icon_exit")
        ge=score(glyph(gen_x,.40),"objective_icon_generator")
        ha=score(glyph(hatch_x),"objective_icon_hatch")
        candidates.append((max(ex,ge),ex,ge,ha,digit_x,role))
    _,ex,ge,ha,digit_x,role=max(candidates,key=lambda q:q[0])
    def result(obj,digit):return (obj,digit,role if obj else None) if with_role else (obj,digit)
    if ex>=.78 and ex-ge>=.035:
        # Hatch may independently remain available alongside exits.
        return result("hatch" if ha>=.78 else "exit",None)
    if ge>=.77 and ge-ex>=.025:
        im=glyph(digit_x,.24)
        digit=match_feature(im,"counter_",tuple(str(i) for i in range(1,6)),.94,.09)
        return result("generator",int(digit) if digit is not None else None)
    return result(None,None)
