"""Recognition of visible HUD features, using local numerical descriptors only."""
from functools import lru_cache
import json
from pathlib import Path
import numpy as np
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

def chase_marker(image):
    a=np.asarray(image.convert('RGB').resize((126,95)),dtype=np.int16)
    low=a.min(2);sat=a.max(2)-low
    mask=(low>75)&(sat<28)&(low>np.median(low)+25)
    left=int(mask[50:90,3:37].sum());right=int(mask[50:90,90:123].sum())
    bright=(low>140)&(sat<35)
    bl=int(bright[30:88,5:35].sum());br=int(bright[30:88,91:121].sum())
    # Large idle obsession markers are grey and have long upper arms.
    obsession=mask[5:48,3:37].sum()>65 and mask[5:48,90:123].sum()>65
    # A closed bright chain/ring from a killer power is not a chase.
    if bright[0:32,25:101].sum()>55 and bright[65:95,25:101].sum()>55:return None
    if obsession:return None if bl>=125 and br>=25 else False
    return bool(left>=40 and right>=19)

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

def activity(image):
    return match_feature(image,"activity_",("repair","heal_other","self_heal","idle"),.76,.035)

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
