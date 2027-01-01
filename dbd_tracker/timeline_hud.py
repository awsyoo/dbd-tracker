"""Recognition of visible HUD features, using local numerical descriptors only."""
from functools import lru_cache
import json
from pathlib import Path
import numpy as np
from PIL import Image,ImageOps,ImageFilter
from dbd_tracker.digit_counter import counter_box,recognize_counter_robust,recognize_counter_resampled
from dbd_tracker.hook_timers import descriptor, core_box, observe_icon, classify_observation, builtin_references, score_bank

@lru_cache(maxsize=1)
def references():
    try:
        data=json.loads((Path(__file__).resolve().parents[1]/'assets/timeline-hud-features.json').read_text(encoding='utf-8'))
        return {k:np.asarray(v,dtype=np.float32) for k,v in data['references'].items()} if data['version']==1 else {}
    except (OSError,ValueError,KeyError,TypeError):return {}

# Coarse occupancy descriptors measured from the user's supplied ordinary
# death scoreboard glyph, at three contrast thresholds. No artwork is stored.
_DEATH_SHAPE=np.asarray([
    [.17,.75,.42,.25,0,0,.60,.80,.93,1,.93,.60,.58,.50,.58,.75,.33,.75,.50,.75,.67,.87,.83,.50,.07,.70,.13,0,.47,0,0,0,.50,.63,.83,0],
    [.17,.87,.58,.50,.17,0,.58,.75,.92,1,1,.63,.60,.60,.60,.80,.47,.70,.33,.63,.25,.63,.58,.13,0,.75,.08,0,.42,0,0,0,.25,.38,.67,0],
    [.17,.75,.50,.50,.17,0,.50,.75,.92,.87,1,.63,.60,.50,.53,.70,.40,.60,.17,.38,.25,.38,.42,.13,0,.75,0,0,.33,0,0,0,.25,.38,.67,0]
],dtype=np.float32)

def ordinary_death_shape(image):
    """Narrow open-jaw skull, not the wider sacrifice glyph or a portrait."""
    a=np.asarray(image.convert("RGB").resize((48,48),Image.Resampling.BILINEAR),dtype=np.float32)
    low=a.min(2);lo,hi=np.percentile(low,[40,97])
    if hi-lo<45:return False
    neutral=a.max(2)-low<max(35.,(hi-lo)*.6)
    hits=0
    for f in (.42,.52,.62):
        mask=(low>=lo+f*(hi-lo))&neutral
        if not .045<=mask.mean()<=.30:continue
        y,x=np.where(mask)
        x0,x1=int(x.min()),int(x.max())+1;y0,y1=int(y.min()),int(y.max())+1
        w,h=x1-x0,y1-y0
        if not (h>=18 and .44<=w/h<=.76 and abs((x0+x1)/2-24)<=6 and abs((y0+y1)/2-24)<=6):continue
        feature=np.asarray(Image.fromarray((mask[y0:y1,x0:x1]*255).astype("uint8")).resize((6,6),Image.Resampling.BOX),dtype=np.float32).ravel()/255
        if np.min(np.mean(abs(_DEATH_SHAPE-feature),axis=1))<=.135:hits+=1
    return hits>=2

def hook_skull_shape(image):
    """Distinguish the curved hook from the wide, central skull silhouette."""
    a=np.asarray(image.convert("RGB").resize((36,36),Image.Resampling.BILINEAR),dtype=np.float32)
    low=a.min(2)
    lo,hi=np.percentile(low,[40,95])
    if hi-lo<10:return None
    mask=low>lo+.56*(hi-lo)
    n=mask.sum()
    if not .03*mask.size<=n<=.50*mask.size:return None
    left=mask[:16,:18].sum()/n
    bottomleft=mask[18:,:18].sum()/n
    right=mask[:16,18:].sum()/n
    centre=mask[6:17,6:24].sum()/n
    if left<.04 and bottomleft>.15 and right>.24 and centre<.26:return "hooked"
    if left>.12 and centre>.32:return "sacrificed"
    return None

# Non-image, coarse occupancy statistics of the central hook glyph measured
# at three contrast thresholds in the supplied HUD recording. No pixels or
# character artwork are shipped. The circular mask excludes power markers.
_HOOK_SHAPE=np.asarray([0,0,0,.14,.40,.47,0,0,0,.52,.49,.55,0,0,.09,.83,.07,0,.29,0,0,.91,.07,0,.66,0,.06,.84,.17,0,.25,.51,.79,.51,.04,0],dtype=np.float32)
_SHAPE_Y,_SHAPE_X=np.indices((48,48))
_SHAPE_CORE=(_SHAPE_X-23.5)**2+(_SHAPE_Y-23.5)**2<=20**2

def central_hook_shape(image):
    """Contrast-normalized hook geometry, independent of blood and white rings."""
    a=np.asarray(image.convert("RGB").resize((48,48),Image.Resampling.BILINEAR),dtype=np.float32)
    low=a.min(2);sat=a.max(2)-low
    lo,hi=np.percentile(low[_SHAPE_CORE],[40,98])
    if hi-lo<24:return False
    neutral=sat<max(25.,(hi-lo)*.55)
    hits=0
    for f in (.42,.52,.62):
        mask=(low>lo+f*(hi-lo))&neutral&_SHAPE_CORE
        if not .06<=mask.sum()/_SHAPE_CORE.sum()<=.37:continue
        y,x=np.where(mask);x0,x1=x.min(),x.max()+1;y0,y1=y.min(),y.max()+1
        if y1-y0<19 or not .62<=(x1-x0)/(y1-y0)<=1.15:continue
        feature=np.asarray(Image.fromarray((mask[y0:y1,x0:x1]*255).astype("uint8")).resize((6,6),Image.Resampling.BOX),dtype=np.float32).ravel()/255
        if np.mean(abs(_HOOK_SHAPE-feature))<=.105:hits+=1
    return hits>=2

def red_skull_shape(image):
    """Compact pale cranium, paired reddish eye hollows and lower jaw.

    Only relative regional statistics are used; peripheral blood or obsession
    brackets cannot satisfy the central head and paired-cavity tests.
    """
    a=np.asarray(image.convert("RGB").resize((48,48),Image.Resampling.BILINEAR),dtype=np.float32)
    low=a.min(2);sat=a.max(2)-low
    lo,hi=np.percentile(low[_SHAPE_CORE],[40,98])
    if hi-lo<26:return False
    neutral=sat<max(25.,(hi-lo)*.55)
    hits=0
    for f in (.52,.62,.72):
        mask=(low>lo+f*(hi-lo))&neutral&_SHAPE_CORE
        if not .15<=mask.sum()/_SHAPE_CORE.sum()<=.58:continue
        y,x=np.where(mask);x0,x1=x.min(),x.max()+1;y0,y1=y.min(),y.max()+1
        h=y1-y0;w=x1-x0
        if h<17 or not .54<=w/h<=1.12:continue
        if abs((x0+x1)/2-24)>7 or abs((y0+y1)/2-24)>8:continue
        sub=a[y0:y1,x0:x1];red=(sub[:,:,0]-np.maximum(sub[:,:,1],sub[:,:,2])>max(14,(hi-lo)*.30))&(sub[:,:,0]>max(22,hi*.28))
        if not .07<=red.mean()<=.40:continue
        def grid(m):
            return np.asarray(Image.fromarray((m*255).astype("uint8")).resize((6,6),Image.Resampling.BOX),dtype=np.float32)/255
        n=grid(mask[y0:y1,x0:x1]);r=grid(red)
        if (n[:2].mean()>=.63 and n[1].mean()>=.73 and
                max(n[2,1],n[2,4])<=.65 and
                (n[4:].mean()>=.14 or (n[4:].mean()>=.10 and min(r[2:4,:3].mean(),r[2:4,3:].mean())>=.30)) and
                min(r[2:4,:3].mean(),r[2:4,3:].mean())>=.14 and
                n[1].mean()-n[2].mean()>=.15):
            hits+=1
    return hits>=2


# Directional evidence of the game's red injury slashes. The projection
# needs a long, thin diagonal across the portrait, not simply red pixels.
_SLASH_Y,_SLASH_X=np.indices((42,42))
_SLASH_CORE=(_SLASH_X-20.5)**2+(_SLASH_Y-20.5)**2<=20**2
_SLASH_BINS=tuple(np.rint(_SLASH_Y+slope*_SLASH_X).astype(np.int16) for slope in (.55,.7,.85,1.))

def injury_slash(image):
    a=np.asarray(image.convert("RGB").resize((48,48),Image.Resampling.BILINEAR),dtype=np.int16)
    r,g,b=a.transpose(2,0,1)
    red=r-np.maximum(g,b)
    centre=red[3:-3,3:-3]
    contrast=centre-(red[:-6,3:-3]+red[6:,3:-3])*.5
    # Copper hair and warm clothing are not the saturated red overlay.
    # Require a narrow chromatic ridge, spanning both sides of the portrait.
    cr=r[3:-3,3:-3]
    mask=(centre>=np.maximum(12,cr*.28))&(cr>=24)&(contrast>=5)&_SLASH_CORE
    if mask.sum()<48:return False
    for bins in _SLASH_BINS:
        hist=np.bincount(bins[mask],minlength=86)
        counts=hist+np.roll(hist,1)+np.roll(hist,-1)
        peak=int(np.argmax(counts))
        if counts[peak]<48:continue
        xs=_SLASH_X[mask & (abs(bins-peak)<=1)]
        if len(np.unique(xs))>=29 and np.ptp(xs)>=30 and xs.min()<=7 and xs.max()>=34:return True
    return False


def classify_state(image,obs=None,local_refs=None,*,retry_portrait=True):
    obs=observe_icon(image) if obs is None else obs;refs=references();local_refs=local_refs or {}
    scores={k:max(score_bank(obs.vector,refs.get(k,())),score_bank(obs.vector,local_refs.get(k,())))
            for k in ('free','injured','downed','carried','hooked','sacrificed','dead','escaped')}
    stock=builtin_references()
    base_refs={k:(*stock.get(k,()),*local_refs.get(k,())) for k in scores} if local_refs else stock
    base,confidence=classify_observation(obs,base_refs)
    ranked=sorted(scores,key=scores.get,reverse=True)
    best,runner=ranked[:2];s=scores[best]
    slash=injury_slash(image)
    # A central hook glyph can be surrounded by red blood and white power
    # markers. Confirm its geometry before considering portrait injury.
    special={"hooked","downed","carried","dead","escaped","sacrificed"}
    hook_score=max(scores["hooked"],score_bank(obs.vector,base_refs.get("hooked",())))
    if hook_score>=.70 and central_hook_shape(image):
        return "hooked",max(.90,min(.96,hook_score))
    # Death has its own central glyph, independent of the outer red ring.
    if ((obs.symbol or not obs.portrait) and red_skull_shape(image)) or (obs.symbol and ordinary_death_shape(image)):
        return "dead",.94
    # A pale face can satisfy the white-pixel symbol heuristic. A distinctly
    # better portrait descriptor plus agreeing inner crops rejects such false
    # glyphs without treating an unknown skull as healthy.
    if retry_portrait and (obs.symbol or base is None) and best=="free" and s>=.74 and s-scores[runner]>=.065 and not slash:
        w,h=image.size
        checks=[]
        for margin in (.05,.10):
            inner=image.crop((round(w*margin),round(h*margin),round(w*(1-margin)),round(h*(1-margin))))
            io=observe_icon(inner)
            face=score_bank(io.vector,refs.get("free",()))
            other=max(score_bank(io.vector,refs.get(k,())) for k in special|{"injured"})
            checks.append(face>=.75 and face-other>=.065)
        if all(checks):return "free",max(.74,s)
    # Red streaks also appear behind incapacity glyphs during animations.
    # Only a real chromatic portrait may override its state with a slash.
    glyph_candidate=(best in special and s>=.77 and s-scores[runner]>=.025)
    if obs.portrait and not obs.symbol and not glyph_candidate and slash:
        return "injured",.94
    # Injury is a visible overlay, not an identity/texture class. A healthy
    # red-haired character can be closer to an injured reference than to any
    # healthy reference. Never let reference matching bypass the slash gate.
    if not slash and (best=="injured" or base=="injured"):
        if obs.portrait and not obs.symbol and not glyph_candidate:
            return "free",max(.80,scores["free"])
        if best=="injured":return None,max(s,confidence)
        base,confidence=None,confidence
    # Terminal observations cannot be undone by the recorder. Check the actual
    # silhouette when a hook or skull is the strongest reference candidate.
    if (best in ("hooked","sacrificed") and s>=.75) or base in ("hooked","sacrificed"):
        shape=hook_skull_shape(image)
        if shape and scores[shape]>=.75:
            # Hook silhouette plus reference agreement is stronger than
            # either signal alone. Do not similarly promote terminal states.
            return shape,min(max(scores[shape],.80) if shape=="hooked" else
                             max(.90,scores[shape]) if obs.symbol and scores[shape]>=.85
                             and scores[shape]-scores["hooked"]>=.035 else scores[shape],.95)
        # A warm/colored face is not a hook or death glyph. Ambiguous
        # silhouettes are unknown, never an irreversible terminal event.
        if obs.portrait and not obs.symbol:
            return (None,max(s,confidence))
        if shape is None and obs.symbol and not obs.portrait and best in ("hooked","sacrificed") and s>=.94 and s-scores[runner]>=.09:
            return best,s
        return None,max(s,confidence)
    if s>=.77 and s-scores[runner]>=.025:
        if best in ("dead","escaped","downed","carried") and obs.portrait and not obs.symbol:
            return None,s
        if best!="free" or (not obs.symbol and base not in special):
            return best,s
    if base=='free' and slash and scores['injured']>=.73 and scores['injured']>=scores['free']-.025:
        # Avoid calling unresolved slashed portraits healthy.
        return None,max(scores.values())
    if base in special and obs.portrait and not obs.symbol:return None,confidence
    if base=="free" and obs.symbol:return None,confidence
    if base is None and retry_portrait and best=="free" and s>=.70 and not slash:
        # A slightly displaced portrait can put a light shoulder or power
        # ring into the original core. Retry only a probable face, not an
        # unresolved incapacity glyph. Two nested interior crops must agree.
        w,h=image.size
        samples=[image.crop((round(w*.08),0,round(w*.92),round(h*f))) for f in (.84,.92)]
        checks=[classify_state(sample,local_refs=local_refs,retry_portrait=False) for sample in samples]
        if all(state=="free" for state,_ in checks):return "free",min(score for _,score in checks)
    return base,confidence

def crop(capture,box):return capture(tuple(round(v) for v in box))

def chase_marker(image,history=None):
    """Require paired side arms; static obsession brackets are not a chase."""
    a=np.asarray(image.convert('RGB').resize((126,95)),dtype=np.int16)
    low=a.min(2);sat=a.max(2)-low
    median=float(np.median(low))
    mask=(low>60)&(sat<29)&(low>median+22)
    bright=(low>140)&(sat<35)
    if bright[:32,40:86].sum()>55 and bright[65:,40:86].sum()>55:
        if history is not None:history.clear()
        return None
    sides=[];upper=[];lower=[];brightness=[];positions=[];heights=[]
    for m,l in ((mask,low),(mask[:,::-1],low[:,::-1])):
        u=m[5:48,3:42];v=m[50:90,3:42]
        upper.append(int(u.sum()));lower.append(int(v.sum()))
        sides.append(m[5:90,3:42])
        ys,xs=np.nonzero(v)
        brightness.append(float(np.median(l[50:90,3:42][v])) if len(xs) else 0.)
        positions.append(float(xs.mean()) if len(xs) else 0.)
        heights.append(len(np.unique(ys)))
    long_arms=min(upper)>=35 or (max(upper)>=100 and min(lower)>=55 and max(positions)>=10)
    if history is not None:
        # Several short/empty observations can release a stale obsession
        # classification without losing it during the arm animation. Missing or occluded observations do not start a chase.
        if long_arms:
            history["obsession"]=True;history["short_frames"]=0
        elif history.get("obsession"):
            history["short_frames"]=history.get("short_frames",0)+1
            if history["short_frames"]>=8:history.clear()
    obsession=long_arms or (history is not None and history.get("obsession",False))
    if obsession:
        # Compare the bright, narrow arm strokes on each side, rather than
        # the entire portrait or the brightness of the static brackets.
        # Relative thresholds make uniform exposure changes largely invariant.
        motion_masks=[]
        for l,st in ((low,mask),(low[:,::-1],mask[:,::-1])):
            crop=l[5:90,3:42]
            valid=st[5:90,3:42]
            peak=float(np.percentile(crop[valid],80)) if valid.any() else 0.
            motion_masks.append(valid & (crop>=max(median+22,peak*.72)))
        old=history.get("motion_masks") if history is not None else None
        paired=min(lower)>=35 and min(heights)>=10
        motion=old is not None and all(
            np.logical_xor(current,previous).sum()/max(1,np.logical_or(current,previous).sum())>=.16
            for current,previous in zip(motion_masks,old))
        # Two bilateral changes are required. A brightening alone, frozen
        # frame or permanent white obsession brackets cannot start a chase.
        if history is None:return False
        history["motion_masks"]=motion_masks
        now=history.get("at")
        frame=history.get("frame",0)+1
        history["frame"]=frame
        stamp=now if now is not None else frame*.25
        strong=min(brightness)>=max(150,median+35)
        recent=[t for t in history.get("motion_times",[]) if 0<=stamp-t<=1.5]
        if paired and strong and motion:recent.append(stamp)
        if paired and not strong:recent=[]
        history["motion_times"]=recent[-4:]
        active=bool(paired and strong and (len(recent)>=2 or
                    (history.get("active",False) and bool(recent))))
        history["active"]=active if paired else history.get("active",False) and bool(recent)
        return active if paired else None
    # Short arms stay near the outer border on at least one side, have
    # vertical extent, and contain pale strokes stronger than dim scenery.
    return bool(min(lower)>=30 and max(lower)>=40 and min(heights)>=10
                and any(x<=12 and lum>=80 for x,lum in zip(positions,brightness)))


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
    if np.max(ridge.mean(1))>=.58 or np.max((diff>22).mean(1))>=.58 or np.max(((rdiff>38)&(red[3:-3]>a[3:-3,:,1]*1.4)).mean(1))>=.58:
        return True
    # Dim HUD: require a continuous thin ridge, adjusting for the observed
    # brightness. Never stretch a nearly black frame into positive evidence.
    peak=float(np.percentile(a.max(2),98))
    if peak<18 or peak>120:return False
    scale=max(.22,peak/160)
    neutral=(a[3:-3].max(2)-a[3:-3].min(2))<max(8,30*scale)
    warm=(red[3:-3]>a[3:-3,:,2]*1.4)
    gold_edge=(red[3:-3]>max(12,70*scale))&warm&(red[3:-3]>a[3:-3,:,1]*1.03)&((red[3:-3]-np.minimum(red[:-6],red[6:]))>max(5,15*scale))
    adaptive=((diff>max(4,17.6*scale))&neutral)|((rdiff>max(4,24*scale))&warm)|gold_edge
    return bool(np.max(adaptive.mean(1))>=.66)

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
    direct=match_feature(image,"activity_",("repair","heal_other","self_heal","idle"),.78,.04)
    if direct and direct!="idle":return direct
    # Only retry ambiguous silhouettes. Remove slowly varying scenery, then
    # require two independent filters to agree on the symbol, never guess.
    if ranks[0][0]>=.72 and ranks[0][0]-ranks[1][0]>=.025:
        low=np.asarray(inner.convert("RGB"),dtype=np.int16).min(2)
        bg=np.asarray(Image.fromarray(low.astype(np.uint8)).filter(ImageFilter.GaussianBlur(3)),dtype=np.int16)
        detail=Image.fromarray(np.clip((low-bg)*3,0,255).astype(np.uint8))
        v=activity_shape(detail)
        refined=sorted(((score_bank(v,refs.get("activity_symbol_"+k,())),k) for k in ACTIVITY_TYPES),reverse=True)
        a,b=ranks[0],refined[0]
        gap=a[0]-ranks[1][0];detail_gap=b[0]-refined[1][0]
        if a[1]==b[1] and ((a[0]>=.80 and gap>=.075 and b[0]>=.75 and detail_gap>=.025) or
                           (b[0]>=.78 and detail_gap>=.05)):
            return a[1]
    return direct

def objective(image):
    return match_feature(image,"objective_",("generator","exit","hatch"),.77,.045)


def objective_descriptor(image):
    v=descriptor(image)
    if v is not None:return v
    gray=image.convert("L")
    lo,hi=np.percentile(np.asarray(gray),[5,95])
    if hi-lo<9:return None
    return descriptor(ImageOps.autocontrast(gray,cutoff=2))


def fractional_crop(image,box):
    """Sample the same physical HUD region without rounding both edges."""
    a,b,c,e=box
    return image.transform((max(1,round(c-a)),max(1,round(e-b))),
                           Image.Transform.EXTENT,box,Image.Resampling.BILINEAR)


def hud_objectives(crop,x,y,d,with_role=False,features=None,read_digit=True,alternate_crop=None,role_hint=None,roles=("killer","survivor")):
    """Isolated door, hatch, generator glyphs for both HUD layouts."""
    def score(im,label):
        if im is None:return -1.
        vector=features.read(objective_descriptor,im) if features is not None else objective_descriptor(im)
        return score_bank(vector,references().get(label,()))
    def sample(source):
        def glyph(cx,half=.33):
            return source((x+d*(cx-half),y+d*.88,x+d*(cx+half),y+d*1.57))
        candidates=[]
        for role,exit_x,gen_x,hatch_x in (("killer",.95,1.43,1.80),("survivor",0,.52,1.08)):
            if role not in roles:continue
            ex=score(glyph(exit_x),"objective_icon_exit")
            ge=score(glyph(gen_x,.40),"objective_icon_generator")
            # Hatch is relevant only when exits are plausible. Save the
            # extra descriptor in the common generator/empty-HUD case.
            ha=score(glyph(hatch_x),"objective_icon_hatch") if ex>=.78 and ex-ge>=.035 else -1.
            candidates.append((max(ex,ge),ex,ge,ha,role))
        return candidates
    def identify(candidate):
        _,ex,ge,ha,role=candidate
        if ex>=.78 and ex-ge>=.035:return ("hatch" if ha>=.78 else "exit"),role
        if ge>=.77 and ge-ex>=.025:return "generator",role
        return None,None
    def select(candidates):
        # A high but internally ambiguous score must not suppress a lower,
        # well-separated glyph in the other HUD layout. Conversely two
        # similarly strong valid layouts are not enough to establish a role.
        eligible=[q for q in candidates if identify(q)[0] is not None]
        if len(eligible)==2 and abs(eligible[0][0]-eligible[1][0])<.025:
            return max(candidates,key=lambda q:q[0]),(None,None),True
        best=max(eligible or candidates,key=lambda q:q[0])
        return best,identify(best),False
    candidates=sample(crop)
    if not candidates:return (None,None,None) if with_role else (None,None)
    primary,(obj,role),ambiguous=select(candidates)
    # Rounding pixel edges has a disproportionately large effect on small
    # icons. Retry only an almost-matching objective, never a blank region.
    if obj is None and not ambiguous and alternate_crop is not None and d<85 and primary[0]>=.70:
        secondary,(alternative,layout),_=select(sample(alternate_crop))
        # Require the same most likely role AND broad icon class, and do
        # not infer absence of the hatch from a weak alternate exit sample.
        if layout==primary[-1] and ((alternative=="generator" and primary[2]>=primary[1]) or
                                    (alternative=="hatch" and primary[1]>=primary[2]) or
                                    (alternative=="exit" and primary[1]>=.75 and primary[1]>=primary[2])):
            obj,role=alternative,layout
    digit=None
    if obj=="generator" and read_digit:
        box=counter_box(x,y,d,role)
        im=crop(box)
        digit=(features.read(recognize_counter_robust,im) if features is not None else recognize_counter_robust(im)) if im is not None else None
        if digit is None and im is not None and alternate_crop is not None and d<85:
            digit=recognize_counter_resampled(im,alternate_crop(box))
    # A faint glyph may fail its own threshold despite a readable number.
    # Require independent agreement and a previously verified HUD layout.
    if obj is None and not ambiguous and read_digit and role_hint in roles:
        candidate=next(q for q in candidates if q[-1]==role_hint)
        _,ex,ge,_,_=candidate
        if ge>=.70 and ge-ex>=.045 and max(q[1] for q in candidates)<.78:
            box=counter_box(x,y,d,role_hint)
            im=crop(box)
            digit=(features.read(recognize_counter_robust,im) if features is not None else recognize_counter_robust(im)) if im is not None else None
            if digit is not None:obj,role="generator",role_hint
    return (obj,digit,role) if with_role else (obj,digit)


def calibrated_objectives(store,rect,capture,profile,*,features=None,read_digit=False,role_hint=None):
    """Inspect only the explicitly calibrated objective areas for each role.

    All icon sub-crops retain the fixed geometry derived from the manually
    selected portraits. An out-of-bounds sub-crop is absent, never expanded.
    """
    if store is None or profile is None:return None,None,None
    l,t,r,b=rect;size=(r-l,b-t)
    if getattr(store,"svg_templates",False):
        # Both roles share this exact digit rectangle. The approved SVG has
        # no objective icon; do not infer a role or fabricate an icon crop.
        approved=store.absolute("hud.generators",rect)
        if approved is None:return None,None,None
        im=capture(approved)
        digit=features.read(recognize_counter_robust,im) if features is not None else recognize_counter_robust(im)
        return ("generator",digit,role_hint) if digit is not None else (None,None,None)
    x,y,d=profile.centres(rect)[-1]
    candidates=[]
    for role in ("killer","survivor"):
        approved=store.box("hud."+role+".objective",size)
        if approved is None:continue
        bounds=tuple(v+(l if i%2==0 else t) for i,v in enumerate(approved))
        def crop(box):
            a,c,e,f=tuple(round(v) for v in box)
            if not (bounds[0]<=a<e<=bounds[2] and bounds[1]<=c<f<=bounds[3]):return None
            return capture((a,c,e,f))
        observation=hud_objectives(crop,x,y,d,with_role=True,features=features,
            read_digit=read_digit,roles=(role,),role_hint=role_hint)
        if observation[0] is None:
            # The user may choose a group whose geometry differs from the
            # standard offset of the objective relative to the portraits.
            # Try the complete approved group once, not a moving search.
            obj=features.read(objective,capture(bounds)) if features is not None else objective(capture(bounds))
            if obj is not None:observation=(obj,None,role)
        if observation[0] is not None:candidates.append(observation)
    if len(candidates)==1:return candidates[0]
    if len(candidates)>1 and role_hint in ("killer","survivor"):
        preferred=[v for v in candidates if v[2]==role_hint]
        if len(preferred)==1:return preferred[0]
    return None,None,None
