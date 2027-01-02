"""Foreground-only, bounded region sampling for timeline observations."""
from collections import OrderedDict, deque
from dbd_tracker.recognition.scheduler import Priority
from dbd_tracker.recognition.validation import fresh
from dbd_tracker.performance_monitor import measured_scan
import hashlib
import queue
import re
import sys
import threading
import time
from dbd_tracker.capture_rates import poll_delay
from PIL import ImageOps
from dbd_tracker.capture_broker import CaptureCancelled
from contextlib import nullcontext
from dataclasses import replace
from dbd_tracker.recognition_cache import ExactFeatures

from dbd_tracker.hook_timers import core_box, calibrated_hud_profile
from dbd_tracker.timeline_hud import classify_state, chase_marker, collapse_bar, activity, objective, hud_objectives, fractional_crop, calibrated_objectives
from dbd_tracker.map_overlay import Ocr, read_end_label, read_map_banner, region
from dbd_tracker.digit_counter import counter_box
from dbd_tracker.ocr_filters import local_text_contrast
from dbd_tracker.timeline import Observation, Recorder, TimelineStore, parse_scores

def digit_count(lines):
    digits={int(text.strip()) for text,confidence in lines if confidence>=.85 and re.fullmatch("[0-9]",text.strip())}
    return next(iter(digits)) if len(digits)==1 and digits<=set(range(1,6)) else None

def bounded(rect,box):
    l,t,r,b=rect
    return max(l,round(box[0])),max(t,round(box[1])),min(r,round(box[2])),min(b,round(box[3]))

HUD_INTERVALS={"chase":.20,"activity":.30,"objectives":.50}


class HudSchedule:
    def __init__(self):self.last={}
    def due(self,now,recording):
        return frozenset(k for k,v in HUD_INTERVALS.items() if not recording or now-self.last.get(k,-1e9)+1e-9>=v)
    def mark(self,now,groups):
        for group in groups:self.last[group]=now


def name_box(x,y,d):
    return (x+d*.6,y-d*.12,x+d*3.8,y+d*.43)

def score_box(rect):
    l,t,r,b=rect;w=r-l;h=b-t
    return (l+w*.72,t+h*.02,l+w*.995,t+h*.36)

def heading_box(rect):
    l,t,r,b=rect;w=r-l;h=b-t
    return (l+w*.025,t+h*.055,l+w*.43,t+h*.17)

def read_name(ocr,im):
    # A BOT badge can be a separate OCR line or be fused with the nickname.
    # Retain the visible name for the live HUD without attaching the badge.
    def parse(lines,threshold):
        result=[];badge=False
        for text,c in lines:
            text=str(text).strip()
            if c<threshold:continue
            if text.upper() in ("BOT","БОТ"):badge=True;continue
            cleaned=re.sub(r"\s+(?:BOT|БОТ)$","",text,flags=re.I)
            if cleaned!=text:badge=True
            if len(cleaned)>=2:result.append(cleaned)
        unique=list(dict.fromkeys(result))
        return (unique[0] if len(unique)==1 else None),badge
    lines=ocr.read(im)
    name,bot=parse(lines,.83)
    from dbd_tracker.recognition.detectors.scoreboard import calibrated_text_ink
    if not name and (any(len(str(t).strip())>=2 for t,_ in lines) or calibrated_text_ink(im)):
        name,retry_bot=parse(ocr.read(local_text_contrast(im)),.88)
        bot=bot or retry_bot
    return name,bool(name and bot)

def read_score_text(ocr,im):
    lines=ocr.read(im)
    scores=parse_scores(lines)
    if not scores and any(c<.80 and (re.search(r"\+\s*\d",t) or re.search(r"\b(?:MAX|МАКС)\b",t,re.I)) for t,c in lines):
        retry=ocr.read(local_text_contrast(im))
        scores=parse_scores([(t,c) for t,c in retry if c>=.90])
        lines+=retry
    return scores,lines

def text_snapshot(image,rect,profile,kind,role=None,calibration=None):
    """Retain only text pixels while a potentially slow model runs."""
    if calibration is not None:
        if profile is None:return ()
        l,t,r,b=rect;size=(r-l,b-t)
        if kind=="counter" and getattr(calibration,"svg_templates",False):
            approved=calibration.box("hud.generators",size)
            boxes=[approved] if approved is not None else []
        elif kind=="counter":
            x,y,d=profile.centres(rect)[-1]
            boxes=[]
            for layout in ((role,) if role in ("killer","survivor") else ("killer","survivor")):
                approved=calibration.box("hud."+layout+".objective",size)
                if approved is None:continue
                digit=tuple(round(v-(l if i%2==0 else t)) for i,v in enumerate(counter_box(x,y,d,layout)))
                if approved[0]<=digit[0]<digit[2]<=approved[2] and approved[1]<=digit[1]<digit[3]<=approved[3]:
                    boxes.append(digit)
                else:boxes.append(approved) # exact group, no inferred extension
        elif kind.startswith("name"):
            box=calibration.box("hud.nick."+str(int(kind[-1])+1),size);boxes=[box] if box is not None else []
        elif kind=="scores":
            box=calibration.box("hud.scores",size);boxes=[box] if box is not None else []
        else:return ()
        return tuple(image.crop(box) for box in boxes)
    if kind=="counter":
        x,y,d=profile.centres(rect)[-1]
        roles=(role,) if role in ("killer","survivor") else ("killer","survivor")
        boxes=tuple(counter_box(x,y,d,r) for r in roles)
    elif kind.startswith("name"):
        boxes=(name_box(*profile.centres(rect)[int(kind[-1])]),)
    elif kind=="scores":boxes=(score_box(rect),)
    elif kind=="banner":boxes=(region(rect,"map"),)
    elif kind=="end":boxes=(region(rect,"end"),heading_box(rect))
    else:raise ValueError("Unknown text task")
    l,t,_,_=rect
    return tuple(image.crop((x-l,y-t,r-l,b-t)) for x,y,r,b in (bounded(rect,box) for box in boxes))

def read_text_snapshot(o,kind,images,ocr,*,template_counter=False):
    """Use already verified HUD evidence from this exact captured frame."""
    diagnostic={}
    if kind=="counter":
        # The fast observation already validated the HUD and generator icon
        # on this exact frame. Re-reading portraits in an OCR worker could
        # choose another layout and discard an otherwise valid digit.
        if not o.valid or (o.exit_ready is not False and not template_counter):return o,diagnostic
        digits=set();all_lines=[]
        for digit in images:
            lines=ocr.read(ImageOps.autocontrast(digit.convert("L"),cutoff=2).resize((100,120)))
            value=digit_count(lines);all_lines.extend(lines)
            if value is None and not any(c>=.85 and re.fullmatch(r"[0-9]",t.strip()) for t,c in lines):
                retry=ocr.read(local_text_contrast(digit).resize((100,120)))
                all_lines.extend(retry);value=digit_count([(t,c) for t,c in retry if c>=.90])
            if value is not None:digits.add(value)
        n=next(iter(digits)) if len(digits)==1 else None
        diagnostic.update(generator_ocr=all_lines,generator_source="ocr" if n is not None else None)
        result=replace(o,generators=n)
    elif kind=="scores":
        scores,diagnostic["score_ocr"]=read_score_text(ocr,images[0])
        result=replace(o,scores=scores)
    elif kind.startswith("name"):
        slot=int(kind[-1]);name,bot=read_name(ocr,images[0]);names=[None]*4;names[slot]=name
        result=replace(o,names=tuple(names),bot_slots=(slot,) if bot else ())
    elif kind=="banner":
        result=replace(o,intro=read_map_banner(ocr.read,images[0]))
    elif kind=="end":
        end=read_end_label(ocr.read,images[0])
        if end:
            from dbd_tracker.game_phase import scoreboard_heading,in_match_overlay_heading
            heading=ocr.read(images[1])
            end=scoreboard_heading(heading) and not in_match_overlay_heading(heading)
        result=Observation(o.now,end=end)
    else:raise ValueError("Unknown text task")
    return result,diagnostic


def read_observation(now,rect,capture,ocr,profiles,recording=False,read_names=False,read_end=True,read_banner=True,read_scores=True,read_counter=True,chase_history=None,features=None,sampled=None,name_slot=None,state_reader=None,portrait_detector=None,calibration=None,role_hint=None):
    """Shared screen-region recognition; capture() can read a saved frame."""
    if calibration is not None:
        return read_calibrated_observation(now,rect,capture,ocr,calibration,recording=recording,
            read_names=read_names,read_scores=read_scores,read_counter=read_counter,
            chase_history=chase_history,features=features,sampled=sampled,name_slot=name_slot,
            state_reader=state_reader,portrait_detector=portrait_detector,role_hint=role_hint)
    l,t,r,b=rect;w=r-l;h=b-t
    def feature(fn,image):return features.read(fn,image) if features is not None else fn(image)
    groups=set(HUD_INTERVALS if sampled is None else sampled)
    choices=[]
    # Offline test/replay callers likewise provide an explicit geometry.
    candidates=list(profiles[:1])
    if not candidates:return Observation(now,sampled=frozenset()),None,{"recognized_slots":0}
    for p in candidates:
        centers=p.centres(rect)
        x,y,d=centers[-1]
        group=bounded(rect,(x-d*.68,centers[0][1]-d*.52,x+d*2.35,y+d*1.7))
        shot=capture(group)
        def local(box):
            a,b,c,e=box;return shot.crop(tuple(round(v) for v in (a-group[0],b-group[1],c-group[0],e-group[1])))
        readings=portrait_detector.read_slots(local,centers) if portrait_detector is not None else None
        states=[(o.state,o.strength) for o in readings] if readings is not None else [feature(state_reader or classify_state,local(core_box(c))) for c in centers]
        choices.append((sum(s is not None for s,c in states),sum(c for s,c in states if s is not None),centers,states,p,shot,group,readings))
        if not recording and choices[-1][0]>=3:
            obj,_,_=hud_objectives(local,x,y,d,with_role=True,features=features,read_digit=False,
                alternate_crop=lambda box:fractional_crop(shot,tuple(v-group[i%2] for i,v in enumerate(box))))
            # Independent objective evidence prevents choosing a similar
            # scenery pattern. Prefer the first convincing geometry.
            if obj in ("generator","exit","hatch"):
                choices=[choices[-1]]
                break
    _,_,centers,states,profile,shot,group,readings=max(choices,key=lambda c:c[:2])
    def local(box):
        a,b,c,e=box;return shot.crop(tuple(round(v) for v in (a-group[0],b-group[1],c-group[0],e-group[1])))
    count=sum(s is not None for s,c in states)
    x,y,d=centers[-1]
    gen=None;intro=None;end=None;names=(None,)*4;scores=None;bot_slots=None
    chase=(None,)*4;ready=None;collapse=None;hatch=None;activities=(None,)*4
    objective_verified=False
    diagnostic={"generator_ocr":None,"generator_source":None,"score_ocr":None,"recognized_slots":count}
    if count>=3 or (recording and count>=2):
        role=chase_history.get(("role",profile)) if chase_history is not None else None
        # Initial acquisition and marginal HUD evidence need independent
        # objective evidence. A skipped group must not invalidate a live HUD.
        if not recording or count<3 or role is None:groups.add("objectives")
        if "objectives" in groups:
            obj,fast_digit,detected_role=hud_objectives(local,x,y,d,with_role=True,features=features,role_hint=role,
                alternate_crop=lambda box:fractional_crop(shot,tuple(v-group[i%2] for i,v in enumerate(box))))
            conflict=bool(recording and role and detected_role and detected_role!=role)
            pending_key=("role_pending",profile)
            if conflict and chase_history is not None:
                previous=chase_history.get(pending_key)
                hits=previous[2]+1 if previous and previous[0]==detected_role and 0<=now-previous[1]<=3 else 1
                chase_history[pending_key]=(detected_role,now,hits)
                # A role estimate on the first HUD frame can itself be wrong.
                # Only sustained evidence can recalibrate the inferred layout.
                conflict=hits<3
            objective_verified=bool(obj and not conflict)
            if conflict:
                obj=fast_digit=None
                role=None  # Do not read survivor activities from this frame.
            elif detected_role:
                role=detected_role
                if chase_history is not None:
                    chase_history[("role",profile)]=role
                    chase_history.pop(pending_key,None)
            elif chase_history is not None:
                chase_history.pop(pending_key,None)
            if obj is None and not conflict:
                obj=feature(objective,local((x-d*.53,y+d*.70,x+d*1.55,y+d*1.65)))
            hatch=True if obj=="hatch" else False if obj in ("exit","generator") else None
            ready=True if obj in ("exit","hatch") else False if obj=="generator" else None
            if ready is not True:
                gen=fast_digit
                if gen is not None:diagnostic["generator_source"]="shape"
                if read_counter and gen is None and obj=="generator":
                    # Isolate the numeral itself so the icon and scenery do not compete.
                    digits=set()
                    for layout in ((role,) if role in ("killer","survivor") else ("killer","survivor")):
                        digit=local(counter_box(x,y,d,layout))
                        enhanced=ImageOps.autocontrast(digit.convert("L"),cutoff=2).resize((100,120))
                        lines=ocr.read(enhanced)
                        diagnostic["generator_ocr"]=lines;value=digit_count(lines)
                        if value is None and not any(c>=.85 and re.fullmatch(r"[0-9]",t.strip()) for t,c in lines):
                            retry=ocr.read(local_text_contrast(digit).resize((100,120)))
                            diagnostic["generator_ocr"]=lines+retry
                            value=digit_count([(t,c) for t,c in retry if c>=.90])
                        if value is not None:digits.add(value)
                    gen=next(iter(digits)) if len(digits)==1 else None
                    if gen is not None:diagnostic["generator_source"]="ocr"
        if "chase" in groups:
            values=[]
            for i,((x,y,d),(state,_)) in enumerate(zip(centers,states)):
                key=(profile,i)
                if state in ("free","injured"):
                    history=chase_history.setdefault(key,{}) if chase_history is not None else None
                    if history is not None:
                        if now-history.get("at",now)>2.5:history.clear()
                        history["at"]=now
                    values.append(chase_marker(local((x-d*.66,y-d*.47,x+d*.66,y+d*.525)),history))
                else:
                    if chase_history is not None:chase_history.pop(key,None)
                    values.append(False if state is not None else None)
            chase=tuple(values)
        if "objectives" in groups:
            # In the standard HUD, a visible generator counter excludes
            # endgame collapse. Avoid scanning bright horizontal scenery
            # and spending CPU on a bar that cannot be present.
            if ready is False:collapse=False
            elif recording or ready is True:
                collapse=feature(collapse_bar,capture(bounded(rect,(l+w*.2266,t+h*.0104,l+w*.7695,t+h*.0694))))
        # Activity HUD is visible to survivors only. A killer's adjacent
        # power/intent/badge is never interpreted as a teammate action.
        if "activity" in groups and role=="survivor":
            activities=tuple(feature(activity,local((x+d*.78,y-d*.46,x+d*1.19,y-d*.04))) if state in ("free","injured") else "idle" if state is not None else None for (x,y,d),(state,_) in zip(centers,states))
            activities=tuple("idle" if a=="recover_dying" else a for a in activities)
        diagnostic["hud_role"]=role
        diagnostic.update(chase=chase,exit_ready=ready,collapse=collapse,hatch_open=hatch,activities=activities)
    if read_banner and not recording:
        intro=read_map_banner(ocr.read,capture(region(rect,"map")))
    if read_end and (count<3 or all(s in ("escaped","sacrificed","dead") for s,_ in states)):
        end=read_end_label(ocr.read,capture(region(rect,"end")))
        if end:
            from dbd_tracker.game_phase import scoreboard_heading,in_match_overlay_heading
            heading=ocr.read(capture(bounded(rect,(l+w*.025,t+h*.055,l+w*.43,t+h*.17))))
            end=scoreboard_heading(heading) and not in_match_overlay_heading(heading)
    # A verified objective glyph is independent HUD evidence even if its
    # adjacent digit is unreadable or intentionally not sampled.
    hud_key=("hud_recent",profile)
    recent=chase_history.get(hud_key,-1e9) if chase_history is not None else -1e9
    strong_hud=count>=3 and (objective_verified or gen is not None or ready is True or recording)
    if strong_hud and chase_history is not None:chase_history[hud_key]=now
    partial_hud=recording and count>=2 and (objective_verified or gen is not None or ready is True or
        (0<=now-recent<=1.5 and sum(state is not None and confidence>=.77 for state,confidence in states)>=2))
    valid=(strong_hud or partial_hud) and not end
    diagnostic["objective_verified"]=objective_verified
    if not valid and chase_history is not None:
        for key in list(chase_history):
            if isinstance(key,tuple) and len(key)==2 and (isinstance(key[1],int) or not recording):
                chase_history.pop(key,None)
    if valid and read_names:
        result=[None]*4;bots=[]
        for index,(x,y,d) in enumerate(centers):
            if name_slot is not None and index!=name_slot:continue
            result[index],bot=read_name(ocr,capture(name_box(x,y,d)))
            if bot:bots.append(index)
        names=tuple(result);bot_slots=tuple(bots)
    if valid and recording and read_scores:
        scores,diagnostic["score_ocr"]=read_score_text(ocr,capture(score_box(rect)))
    tiles=tuple(local(core_box(c)).convert("RGB").resize((40,42)).tobytes() if valid and state in ("free","injured") else None
                for c,(state,_) in zip(centers,states))
    return Observation(now,valid,tuple(s for s,c in states),gen,intro,end,names,scores,tuple(c for s,c in states),bot_slots,chase,ready,collapse,activities,hatch,None if sampled is None else frozenset(groups),tiles),profile,diagnostic


def read_calibrated_observation(now,rect,capture,ocr,calibration,*,recording=False,read_names=False,
        read_scores=False,read_counter=False,chase_history=None,features=None,sampled=None,
        name_slot=None,state_reader=None,portrait_detector=None,role_hint=None):
    """Only explicitly approved ROIs may be read in the live timeline."""
    l,t,r,b=rect;size=(r-l,b-t)
    profile=calibrated_hud_profile(calibration,rect)
    diagnostic={"generator_ocr":None,"generator_source":None,"score_ocr":None,"recognized_slots":0}
    if profile is None:return Observation(now,sampled=frozenset()),None,diagnostic
    def box(key):
        value=calibration.box(key,size)
        return tuple(a+(l if i%2==0 else t) for i,a in enumerate(value)) if value is not None else None
    def feature(fn,image):return features.read(fn,image) if features is not None else fn(image)
    group=box("hud.portraits");shot=capture(group)
    def local(bounds):
        a,c,e,f=tuple(round(v) for v in bounds)
        if not (group[0]<=a<e<=group[2] and group[1]<=c<f<=group[3]):
            raise CaptureCancelled("Portrait outside calibration")
        return shot.crop((a-group[0],c-group[1],e-group[0],f-group[1]))
    centres=profile.centres(rect)
    readings=(portrait_detector.read_slots(local,centres,wide=True) if getattr(calibration,"svg_templates",False) else portrait_detector.read_slots(local,centres)) if portrait_detector is not None else None
    states=[(o.state,o.strength) for o in readings] if readings is not None else [
        feature(state_reader or classify_state,local(core_box(c))) for c in centres]
    count=sum(state is not None for state,_ in states)
    diagnostic["recognized_slots"]=count
    groups=set(HUD_INTERVALS if sampled is None else sampled)
    role=role_hint if role_hint in ("survivor","killer") else chase_history.get(("role",profile)) if chase_history is not None else None
    gen=ready=hatch=collapse=None
    chase=[None]*4;activities=[None]*4;names=[None]*4;bots=[];scores=None
    objective_verified=False
    if count>=3 or (recording and count>= (1 if getattr(calibration,"svg_templates",False) else 2)):
        if not recording or count<3 or role is None:groups.add("objectives")
        if "objectives" in groups:
            obj,gen,detected_role=calibrated_objectives(calibration,rect,capture,profile,
                features=features,read_digit=True,role_hint=role)
            objective_verified=obj is not None
            if detected_role:
                role=detected_role
                if chase_history is not None:chase_history[("role",profile)]=role
            hatch=True if obj=="hatch" else False if obj in ("exit","generator") else None
            ready=True if obj in ("exit","hatch") else False if obj=="generator" else None
            if gen is not None:diagnostic["generator_source"]="shape"
            approved=box("hud.collapse")
            if approved is not None:
                if getattr(calibration,"svg_templates",False):collapse=feature(collapse_bar,capture(approved))
                elif ready is False:collapse=False
                elif recording or ready is True:collapse=feature(collapse_bar,capture(approved))
        if "chase" in groups:
            for i,(state,_) in enumerate(states):
                approved=box("hud.chase."+str(i+1))
                if approved is None:continue
                key=(profile,i)
                if state in ("free","injured"):
                    history=chase_history.setdefault(key,{}) if chase_history is not None else None
                    if history is not None:
                        if now-history.get("at",now)>2.5:history.clear()
                        history["at"]=now
                    chase[i]=chase_marker(capture(approved),history)
                else:
                    if chase_history is not None:chase_history.pop(key,None)
                    chase[i]=False if state is not None else None
        if "activity" in groups and (role=="survivor" or (role is None and getattr(calibration,"svg_templates",False))):
            for i,(state,_) in enumerate(states):
                approved=box("hud.activity."+str(i+1))
                if approved is None:continue
                if state in ("free","injured"):
                    a=feature(activity,capture(approved))
                    activities[i]="idle" if a=="recover_dying" else a
                elif state is not None:activities[i]="idle"
            # The shared SVG counter does not identify the player's role.
            # A visible, repeated action glyph is positive survivor-HUD
            # evidence; blank regions and killer HUD never imply an action.
            if role is None:
                key=("activity_role_pending",profile)
                previous=chase_history.get(key) if chase_history is not None else None
                evidence={(i,a) for i,a in enumerate(activities) if a not in (None,"idle")
                          and (a!="self_heal" or states[i][0]=="injured")}
                if previous and 0<now-previous[0]<=1.5 and evidence & previous[1]:
                    role="survivor"
                    chase_history[("role",profile)]=role
                    chase_history.pop(key,None)
                else:
                    if chase_history is not None:
                        if evidence:chase_history[key]=(now,evidence)
                        else:chase_history.pop(key,None)
                    activities=[None]*4
    hud_key=("hud_recent",profile)
    recent=chase_history.get(hud_key,-1e9) if chase_history is not None else -1e9
    has_objective=any(box(f"hud.{r}.objective") is not None for r in ("killer","survivor"))
    strong=count>=3 and (objective_verified or recording or not has_objective)
    if strong and chase_history is not None:chase_history[hud_key]=now
    partial=recording and count>=1 and ((getattr(calibration,"svg_templates",False) and collapse is True) or count>=2 and (objective_verified or
        (0<=now-recent<=1.5 and sum(state is not None and c>=.77 for state,c in states)>=2)))
    valid=strong or partial
    if valid and read_names and ocr is not None:
        for i in range(4):
            approved=box("hud.nick."+str(i+1))
            if approved is None or (name_slot is not None and i!=name_slot):continue
            names[i],bot=read_name(ocr,capture(approved))
            if bot:bots.append(i)
    if valid and recording and read_scores and ocr is not None:
        approved=box("hud.scores")
        if approved is not None:scores,diagnostic["score_ocr"]=read_score_text(ocr,capture(approved))
    tiles=tuple(local(core_box(c)).convert("RGB").resize((40,42)).tobytes() if valid and state is not None else None
                for c,(state,_) in zip(centres,states))
    diagnostic.update(hud_role=role,objective_verified=objective_verified,chase=tuple(chase),
        exit_ready=ready,collapse=collapse,hatch_open=hatch,activities=tuple(activities))
    return Observation(now,valid,tuple(s for s,c in states),gen,names=tuple(names),scores=scores,
        confidence=tuple(c for s,c in states),bot_slots=tuple(bots) if read_names else None,
        chases=tuple(chase),exit_ready=ready,collapse=collapse,activities=tuple(activities),hatch_open=hatch,
        sampled=frozenset(groups),portrait_tiles=tiles),profile,diagnostic


class ScanFrame:
    """One visible game snapshot per scan, never retained beyond that scan."""
    def __init__(self,rect,grab,check,active_check=lambda:None,shared_capture=None):
        self.rect=rect;self.grab=grab;self.check=check;self.active_check=active_check;self.image=None;self.shared_capture=shared_capture
        self.grabs=0;self.shared_grabs=0;self.crops=0;self.capture_ms=0.;self.captured_at=None
    def capture(self,box):
        self.active_check()
        if self.image is None:
            self.check()
            start=time.perf_counter()
            if self.shared_capture is not None:
                result=self.shared_capture();self.image,native=result[:2];self.grabs+=int(native);self.shared_grabs+=int(not native)
                if len(result)==3:self.captured_at=result[2]
            elif self.grab is not None:self.image=self.grab(bbox=self.rect,all_screens=True);self.grabs+=1
            else:raise CaptureCancelled("Shared capture unavailable")
            if self.captured_at is None:self.captured_at=time.monotonic()
            self.capture_ms+=(time.perf_counter()-start)*1000
            self.check()
        l,t,_,_=self.rect
        x,y,r,b=bounded(self.rect,box)
        if x>=r or y>=b:raise ValueError("Empty HUD crop")
        self.crops+=1
        return self.image.crop((x-l,y-t,r-l,b-t))


class ExactOCR:
    """Tiny exact-image cache; never approximate or reuse a changed frame."""
    def __init__(self,factory,check,cache,mode="read"):
        self.factory=factory;self.check=check;self.cache=cache;self.mode=mode
        self.calls=0;self.hits=0;self.ms=0.
    def read(self,image):
        self.check()
        start=time.perf_counter()
        key=(image.size,image.mode,hashlib.blake2b(image.tobytes(),digest_size=16).digest(),self.mode)
        if key in self.cache:
            self.hits+=1;self.cache.move_to_end(key)
            return list(self.cache[key])
        self.calls+=1
        engine=self.factory()
        self.check()
        result=tuple(getattr(engine,self.mode)(image))
        self.ms+=(time.perf_counter()-start)*1000
        self.check()
        self.cache[key]=result
        if len(self.cache)>24:self.cache.popitem(last=False)
        return list(result)


def performance_summary(samples):
    if not samples:return {}
    times=sorted(p["total_ms"] for p in samples)
    return {"samples":len(times),"mean_ms":round(sum(times)/len(times),2),
            "p95_ms":round(times[max(0,(95*len(times)+99)//100-1)],2),
            "capture_ms":round(sum(p["capture_ms"] for p in samples)/len(times),2),
            "ocr_ms":round(sum(p["ocr_ms"] for p in samples)/len(times),2),
            "ocr_init_ms":round(sum(p.get("ocr_init_ms",0) for p in samples),2),
            "other_ms":round(sum(max(0,p["total_ms"]-p["capture_ms"]-p["ocr_ms"]) for p in samples)/len(times),2),
            "crops":sum(p.get("crops",0) for p in samples),
            "cpu_ms":round(sum(p["cpu_ms"] for p in samples)/len(times),2),
            "ocr_calls":sum(p["ocr_calls"] for p in samples),
            "ocr_cache_hits":sum(p["ocr_cache_hits"] for p in samples),
            "native_grabs":sum(p["native_grabs"] for p in samples),
            "shared_grabs":sum(p.get("shared_grabs",0) for p in samples),
            "feature_hits":sum(p.get("feature_hits",0) for p in samples),
            "feature_calls":sum(p.get("feature_calls",0) for p in samples)}

class TimelineController:
    def __init__(self,root,path,models,find_window,blocked,enabled,profiles,language,capture_broker=None,ocr_pool=None):
        self.root=root;self.store=TimelineStore(path);self.store.recover()
        self.models=models;self.find_window=find_window;self.blocked=blocked;self.capture_broker=capture_broker;self.ocr_pool=ocr_pool
        self.enabled=enabled;self.profiles=profiles;self.language=language;self.phase=lambda:"unknown";self.capture_interval=lambda:.20;self.map_hint=lambda:None;self.last_phase="unknown"
        self.recorder=Recorder();self.results=queue.Queue();self.worker=None
        self.text_worker=None;self.text_results=queue.Queue();self.text_performance=deque(maxlen=60);self.text_last={};self.text_error="";self.text_epoch=0;self.last_shape_counter=-1e9;self.text_session=None;self.hud_times=deque(maxlen=120);self.ocr_counter_pending=None;self.text_diagnostic={}
        self.timer=None;self.closed=False;self.paused=False;self.generation=0;self.last_scan=0.;self.last_flush=0.
        self.ocr=None;self.ocr_key=None;self.error="";self.last_names=0.;self.cooldown=0.
        self.last_observation=None;self.last_observation_at=0.;self.last_objectives=None;self.latest_session_id=None;self.diagnostic={};self.scan_count=0;self.revision=0
        self.ocr_cache=OrderedDict();self.performance=deque(maxlen=120);self.idle_misses=0;self.features=ExactFeatures();self.hud_schedule=HudSchedule()
        self.last_game=None;self.session_window=None;self.window_alive=lambda hwnd:True;self.last_end_scan=0.;self.last_banner=0.;self.reserved=None;self.reserved_at=0.;self.active_profile=None;self.chase_history={};self.last_score_scan=0.;self.last_counter_scan=0.;self.state_reader=None;self.portrait_detector=None;self.trusted_profile=lambda:None

    def timer_release(self,game,profile,slot,kind,at,seen,state,confidence):
        # Both controllers run this callback on the Tk thread. Never join
        # timer evidence from a different window, layout, or finished match.
        if (self.closed or self.paused or not self.enabled() or self.blocked()
                or not self.accepts_phase(self.phase()) or game!=self.last_game
                or profile!=self.active_profile or not 0<=time.monotonic()-seen<=2.5):
            return
        if self.recorder.record_timer_release(slot,kind,at,seen,state,confidence):
            self.flush(self.recorder)

    def flush(self,recorder):
        self.store.flush(recorder)
        if recorder.id:
            self.latest_session_id=recorder.id
            self.revision+=1

    def remember_objectives(self,o,diagnostic):
        # Raw HUD groups are sampled at different rates. Keep the last
        # real objective reading, not an unsampled None.
        if not o.valid:self.last_objectives=None
        elif o.sampled_group("objectives"):
            n=o.generators;source=diagnostic.get("generator_source")
            if n is None and o.exit_ready is False and self.recorder.gen is not None:
                n=self.recorder.gen;source="confirmed"
            self.last_objectives={"at":o.now,"generators":n,"exit_ready":o.exit_ready,
                                  "hatch_open":o.hatch_open,"collapse":o.collapse,"source":source}

    def live_status(self,now=None,*,diagnostics=True):
        now=time.monotonic() if now is None else now
        obs=self.last_observation
        r=self.recorder
        if not self.enabled():status="disabled"
        elif self.blocked():status="busy"
        elif not self.accepts_phase(self.phase()):status="phase_wait"
        elif self.last_game is None:status="unfocused"
        elif self.error:status="error"
        elif r.status in ("finished","interrupted"):status=r.status
        elif now<self.cooldown:status="finished"
        elif r.awaiting_hud:status="intro"
        elif r.gap:status="hud_paused"
        elif obs is None or now-self.last_observation_at>8:status="scanning"
        elif not obs.valid:
            # One failed secondary HUD scan must not declare a loss while
            # the shared portrait stream still supplies coherent evidence.
            status=("recording" if any(r.stable) and 0<=now-r.last<3. else "hud_paused") if r.status=="recording" else "hud_missing"
        elif r.status=="recording":status="recording"
        else:status="confirming"
        recent=[at for at in self.hud_times if 0<=now-at<=5]
        hud_fps=round((len(recent)-1)/(recent[-1]-recent[0]),1) if len(recent)>1 and recent[-1]>recent[0] and now-recent[-1]<=2.5 else 0.
        objectives=self.last_objectives
        if objectives is not None and (status not in ("recording","confirming") or now-objectives["at"]>max(3.,self.capture_interval()*2)):
            objectives=None
        return dict(status=status,session_id=r.id or self.latest_session_id,revision=self.revision,
                    phase=self.phase(),observation=obs,age=max(0,now-self.last_observation_at) if obs else None,
                    states=tuple(r.stable),state_unknown=tuple(r.state_unknown),pending=tuple(r.pending),names=dict(r.names),generators=r.gen,
                    portrait_tiles=tuple(r.portrait_tiles),
                    objectives=dict(objectives) if objectives else None,
                    error=self.error,scan_count=self.scan_count,diagnostic={**self.diagnostic,"background_text":dict(self.text_diagnostic)} if diagnostics else {},performance=performance_summary(self.performance) if diagnostics else {},
                    text_performance=performance_summary(self.text_performance) if diagnostics else {},text_error=self.text_error,hud_fps=hud_fps,
                    capture_totals=self.capture_broker.stats() if self.capture_broker is not None else {},
                    duration_ms=r.ms(r.last) if r.id else None, elapsed_ms=r.ms(now if r.status=="recording" else r.last) if r.id else None)

    def confirmed_gameplay(self,now=None):
        now=time.monotonic() if now is None else now
        observation=self.last_observation
        return bool(not self.closed and self.enabled() and not self.paused and self.recorder.status=="recording"
                    and self.last_game is not None and observation is not None
                    and observation.valid and 0<=now-min(observation.now,self.last_observation_at)<1.5)

    def start(self):
        if not self.closed and self.enabled() and self.timer is None:
            if self.paused:self.performance.clear()
            self.paused=False;self.timer=self.root.after(150,self.tick)

    def sync_enabled(self):
        """Apply the opt-in switch without restarting the application."""
        if self.closed:return
        if self.enabled():self.start()
        else:self.pause()

    def pause(self):
        # Invalidate work before discarding results. A running native OCR
        # call can finish, but it cannot do another capture or publish results.
        if self.paused:return
        self.paused=True;self.generation+=1;self.text_epoch+=1;self.text_last.clear();self.text_performance.clear();self.text_error="";self.hud_times.clear();self.text_diagnostic.clear()
        if self.timer is not None:self.root.after_cancel(self.timer);self.timer=None
        if self.recorder.status=="recording":
            self.recorder.finish(time.monotonic())
            try:self.flush(self.recorder)
            except Exception as exc:self.error=str(exc)[:160]
        self.recorder=Recorder();self.reserved=None;self.reserved_at=0.
        self.last_game=None;self.session_window=None;self.last_observation=None;self.last_observation_at=0.;self.last_objectives=None
        self.active_profile=None;self.chase_history={};self.diagnostic={};self.idle_misses=0;self.features=ExactFeatures();self.hud_schedule=HudSchedule();self.last_phase="unknown"
        self.ocr=None;self.ocr_key=None;self.ocr_cache=OrderedDict();self.cooldown=0.;self.last_scan=0.
        while True:
            try:self.results.get_nowait()
            except queue.Empty:break
        while True:
            try:self.text_results.get_nowait()
            except queue.Empty:break

    def close(self):
        self.closed=True;self.pause()

    def freeze(self,captured_at=None):
        """Reserve only a recent observed session for a successfully read scoreboard."""
        if self.closed or not self.enabled():return None
        now=time.monotonic();self.generation+=1
        captured_at=now if captured_at is None else captured_at
        r=self.recorder;self.cooldown=now+8
        if not r.id:return self.reserved if 0<=captured_at-self.reserved_at<=120 else None
        # An active match can have a long invisible HUD (Tab, settings).
        # For a completed draft use its observed end, not its last HUD frame.
        if captured_at<r.last:return None
        if r.status!="recording" and captured_at-(r.ended_at if r.ended_at is not None else r.last)>120:return None
        if r.status=="recording":r.finish(captured_at,confirmed=True)
        self.flush(r);self.recorder=Recorder();self.last_objectives=None
        self.reserved=r.id;self.reserved_at=captured_at;self.session_window=None;self.active_profile=None;self.chase_history={};self.ocr_cache=OrderedDict();self.features=ExactFeatures()
        return r.id

    @measured_scan("timeline","capture_broker")
    def scan(self,generation,game,profiles,language,recording,read_names,read_end,read_banner,read_scores=True,read_counter=True):
        now=time.monotonic()
        try:
            if self.closed or generation!=self.generation or not self.enabled() or self.blocked() or self.find_window()!=game:return
            rect=game.bbox
            started=time.perf_counter();cpu=time.thread_time()
            def active():
                return not self.closed and generation==self.generation and self.enabled() and not self.blocked() and self.accepts_phase(self.phase())
            def check():
                if not active():raise CaptureCancelled("Capture cancelled")
            def foreground_check():
                check()
                if self.find_window()!=game:raise CaptureCancelled("Foreground changed")
            # Borrow one game-client frame from the independent shared producer.
            if self.capture_broker is None:raise CaptureCancelled("Shared capture unavailable")
            def shared():return self.capture_broker.capture(game,"timeline",rect,lambda:active() and self.find_window()==game,include_timestamp=True,borrow_full=True)
            frame=ScanFrame(rect,None,foreground_check,check,shared)
            features=self.features;old_hits=features.hits;old_calls=features.calls
            schedule=self.hud_schedule;groups=schedule.due(now,recording)
            # HUD states, objectives and chase are always evaluated without OCR.
            # Text uses the same captured image but runs in an independent worker.
            role_hint=None
            bridge=getattr(self,"state_bridge",None)
            if bridge is not None:
                session=bridge.engine.snapshot().session
                if session and session.match_id==self.recorder.id and session.role.value in ("survivor","killer"):
                    role_hint=session.role.value
            observation,profile,diagnostic=read_observation(now,rect,frame.capture,None,profiles,recording,False,False,False,False,False,self.chase_history,features,groups,state_reader=self.state_reader,portrait_detector=self.portrait_detector,calibration=getattr(self,"calibration",None),role_hint=role_hint)
            observation=replace(observation,now=frame.captured_at or now)
            foreground_check()
            schedule.mark(now,observation.sampled or groups)
            diagnostic["sampled_groups"]=sorted(observation.sampled or groups)
            diagnostic["performance"]={"total_ms":round((time.perf_counter()-started)*1000,3),
                "cpu_ms":round((time.thread_time()-cpu)*1000,3),"capture_ms":round(frame.capture_ms,3),
                "ocr_ms":0.,"ocr_init_ms":0.,"ocr_calls":0,
                "ocr_cache_hits":0,"native_grabs":frame.grabs,"shared_grabs":frame.shared_grabs,"crops":frame.crops,
                "feature_hits":features.hits-old_hits,"feature_calls":features.calls-old_calls}
            if active():
                self.results.put((generation,observation,"",profile,diagnostic))
                self.launch_text(generation,game,language,observation,profile,frame.image,recording,read_names,read_end,read_banner,read_scores,read_counter,role=diagnostic.get("hud_role"))

        except CaptureCancelled:return
        except Exception as exc:
            if not self.closed and generation==self.generation and self.enabled():
                self.results.put((generation,Observation(now),str(exc)[:160],None,{}))

    def launch_text(self,generation,game,language,o,profile,image,recording,read_names,read_end,read_banner,read_scores,read_counter,role=None):
        if self.text_worker is not None and self.text_worker.is_alive():return
        if image is None:return
        session=self.recorder
        if self.text_session is not session:
            self.text_session=session;self.text_last.clear();self.text_diagnostic.clear()
        # At most one inference job, no queue of stale screenshots. Rotate due
        # tasks by their last attempt so names cannot monopolize notifications.
        due=[]
        template_mode=getattr(getattr(self,"calibration",None),"svg_templates",False)
        intervals={"scores":.7,"counter":1.,"end":2.,"banner":2.,**{f"name{i}":12. if session.names.get(str(i)) else 1.2 for i in range(4)}}
        for kind,wanted in (("scores",read_scores and o.valid and recording),
                            *((f"name{i}",read_names and o.valid and recording) for i in range(4)),
                            ("counter",read_counter and o.valid and o.generators is None and o.exit_ready is not True and (o.exit_ready is False or template_mode)),
                            ("end",read_end and session.status=="recording" and (not o.valid or all(x in ("dead","escaped","sacrificed") for x in o.states))),
                            ("banner",read_banner and not recording)):
            if wanted and o.now-self.text_last.get(kind,-1e9)>=intervals[kind]:due.append(kind)
        calibration=getattr(self,"calibration",None)
        snapshots={}
        if calibration is not None:
            for k in due:
                snapshots[k]=text_snapshot(image,game.bbox,profile,k,role=role,calibration=calibration)
            due=[k for k in due if snapshots[k]]
        if not due:return
        # Prioritize short-lived notifications, without starving remaining tasks.
        last_kind=max(self.text_last,key=self.text_last.get) if self.text_last else None
        pending=self.ocr_counter_pending
        # Finish a two-frame counter confirmation before rotating through
        # four long-running name jobs. Alternate with score OCR otherwise.
        if "counter" in due and pending and pending[0]==self.text_epoch and pending[1] is session and 0<o.now-pending[3]<=8:
            kind="counter"
        else:
            # Acquire all four visible names promptly, including downed and
            # escaped slots, before repeatedly scanning score notifications.
            unnamed=[k for k in due if k.startswith("name") and not session.names.get(k[-1])]
            kind=min(unnamed,key=lambda k:self.text_last.get(k,-1e9)) if unnamed and all(k not in self.text_last for k in unnamed) else (
                "scores" if "scores" in due and last_kind!="scores" else min(due,key=lambda k:self.text_last.get(k,-1e9)))
        self.text_last[kind]=o.now
        self.text_worker=threading.Thread(target=self.scan_text,args=(generation,self.text_epoch,session,game,language,o,profile,snapshots[kind] if calibration is not None else text_snapshot(image,game.bbox,profile,kind,role=role),kind),daemon=True)
        self.text_worker.start()

    def scan_text(self,generation,epoch,session,game,language,o,profile,image,kind):
        # No capture, no mutation of HUD history, no calls into Tk.
        started=time.perf_counter();cpu=time.thread_time();init_ms=0.
        def active():
            return not self.closed and generation==self.generation and epoch==self.text_epoch and session is self.recorder and self.enabled() and not self.blocked() and self.find_window()==game
        def check():
            if not active():raise CaptureCancelled("Text recognition cancelled")
        try:
            check()
            if language=="ru":
                from pathlib import Path
                from dbd_tracker.nickname_ocr import request_cyrillic_model
                if not (Path(self.models)/"cyrillic.onnx").is_file():
                    request_cyrillic_model(self.models);language="en"
            if self.ocr_key!=language:
                self.ocr_cache=OrderedDict();self.ocr=None;self.ocr_key=language
            def engine():
                nonlocal init_ms
                check()
                if self.ocr is None:
                    t=time.perf_counter()
                    self.ocr=Ocr(self.models,language,self.ocr_pool) if self.ocr_pool is not None else Ocr(self.models,language)
                    init_ms+=(time.perf_counter()-t)*1000
                return self.ocr
            reader=ExactOCR(engine,check,self.ocr_cache,"read_control" if kind=="counter" else "read")
            max_age=3 if kind in ("counter","end") else 20
            priority=Priority.MEDIUM if kind in ("counter","end","banner") else Priority.NORMAL if kind.startswith("name") else Priority.BACKGROUND
            with (self.ocr_pool.guard(lambda:active() and fresh(o.now,max_age),priority=priority,key=("timeline",kind)) if self.ocr_pool is not None else nullcontext()):
                result,diagnostic=read_text_snapshot(o,kind,image,reader,template_counter=getattr(getattr(self,"calibration",None),"svg_templates",False))
            check()
            metrics={"total_ms":(time.perf_counter()-started)*1000,"cpu_ms":(time.thread_time()-cpu)*1000,
                     "capture_ms":0.,"ocr_ms":reader.ms,"ocr_init_ms":init_ms,"ocr_calls":reader.calls,
                     "ocr_cache_hits":reader.hits,"native_grabs":0}
            self.text_results.put((generation,epoch,session,kind,result,diagnostic,metrics,""))
        except CaptureCancelled:return
        except Exception as exc:
            self.ocr=None;self.ocr_key=None;self.ocr_cache=OrderedDict()
            if active():self.text_results.put((generation,epoch,session,kind,o,{},None,str(exc)[:160]))
        finally:
            if self.closed or not self.enabled():self.ocr=None;self.ocr_key=None

    def apply_text_results(self,now):
        while True:
            try:g,epoch,session,kind,o,diagnostic,metrics,error=self.text_results.get_nowait()
            except queue.Empty:return
            if g!=self.generation or epoch!=self.text_epoch or session is not self.recorder:continue
            self.text_error=error
            if metrics:self.text_performance.append(metrics)
            self.text_diagnostic[kind]={"age_ms":round(max(0,now-o.now)*1000),"error":error,
                "generator_ocr":diagnostic.get("generator_ocr"),"score_ocr":diagnostic.get("score_ocr")}
            if error:continue
            r=self.recorder
            if getattr(self,"state_bridge",None) and not self.state_bridge.valid_live(o.now,r.id):continue
            # Late OCR must never replay old states, reset the HUD clock, or
            # attach a previous match's text to a new session.
            age=now-o.now
            if not 0<=age<=20:continue
            if kind=="banner" and o.intro and getattr(self,"state_bridge",None):
                self.state_bridge.map_observation(o.intro,o.now,False,"timeline_text")
            elif kind=="banner" and o.intro and not r.id:
                r.intro=(o.intro,o.now)
            elif kind=="end" and r.status=="recording" and age<=3 and o.end is not None and r.last<=o.now:
                if getattr(self,"state_bridge",None):
                    if o.end:self.state_bridge.results_hint(o.now)
                    continue
                r.observe(replace(o,valid=False))
                if r.events:self.flush(r)
            elif r.status=="recording" and o.now>=r.started and not r.gap:
                if kind.startswith("name"):
                    r.observe_names(o,slots={int(kind[-1])})
                    self.flush(r)
                elif kind=="scores" and o.valid:r.observe_scores(o)
                elif kind=="counter" and o.valid and age<=3 and o.now>self.last_shape_counter:
                    n=o.generators
                    pending=self.ocr_counter_pending
                    if r.accepts_counter(n):
                        # Text jobs are sparse; two independent readings may be
                        # separated by several fast shape samples with no digit.
                        # Never override a newer shape reading or a matched exit.
                        if pending and pending[0]==epoch and pending[1] is r and pending[2]==n and 0<o.now-pending[3]<=8:
                            r.confirm_counter(n,pending[3]);self.ocr_counter_pending=None
                        else:self.ocr_counter_pending=(epoch,r,n,o.now)
                        if r.gen==n and self.last_objectives is not None and self.last_objectives["generators"] is None:
                            self.last_objectives.update(generators=n,source="ocr")
                    else:self.ocr_counter_pending=None
                if r.events:self.flush(r)

    def sync_core_session(self):
        bridge=getattr(self,"state_bridge",None)
        if not bridge or not self.enabled() or self.closed:return
        snap=bridge.engine.snapshot();s=snap.session;r=self.recorder
        if r.id and (not s or r.id!=s.match_id or s.ended_at is not None):
            if r.status=="recording":
                ended=bridge.engine.session(r.id)
                r.finish(ended.ended_at if ended and ended.ended_at is not None else time.monotonic(),
                         confirmed=bool(ended and ended.ended_at is not None and snap.phase.value=="results"))
                self.flush(r)
            if not s or r.id!=s.match_id:
                self.recorder=Recorder(managed=True,shared_portraits=True);self.generation+=1;self.text_epoch+=1
                self.session_window=None;self.active_profile=None;self.chase_history={};self.hud_schedule=HudSchedule()
                self.last_observation=None;self.last_objectives=None
        if s and s.ended_at is None and self.recorder.id!=s.match_id:
            self.recorder=Recorder(managed=True,shared_portraits=True);self.recorder.begin(s.started_at,s.map_id or None,match_id=s.match_id)
            self.recorder.partial=s.partial
            self.recorder.awaiting_hud=snap.phase.value=="loading"
            if s.map_id:self.recorder.intro=(s.map_id,s.started_at)
            self.generation+=1;self.text_epoch+=1;self.cooldown=0.
            self.session_window=None;self.active_profile=None;self.hud_schedule=HudSchedule();self.chase_history={}
            self.last_observation=None;self.last_objectives=None;self.flush(self.recorder)
        elif s and self.recorder.id==s.match_id and s.map_id:
            self.recorder.intro=(s.map_id,s.started_at)

    def apply_portraits(self,event):
        if not self.enabled() or self.closed:return
        self.sync_core_session()
        if self.recorder.id!=event.match_id:return
        self.recorder.apply_portraits(event.result)
        if self.recorder.events:self.flush(self.recorder)

    def begin_from_map(self,map_id,now):
        """Called only for an automatically confirmed map, never manual selection."""
        if getattr(self,"state_bridge",None):
            self.sync_core_session();return
        if self.closed or not self.enabled() or self.blocked() or now<self.cooldown:return
        phase=self.phase()
        if phase not in ("unknown","loading","match"):return
        old_map=self.recorder.intro[0] if self.recorder.intro else None
        if phase=="loading" and self.recorder.status=="recording" and self.recorder.gap and old_map and map_id and map_id!=old_map:
            # A different verified map intro after missing gameplay is new
            # match evidence. Reopening Tab on the same map is not.
            self.recorder.finish(now);self.flush(self.recorder)
            self.recorder=Recorder();self.session_window=None;self.active_profile=None;self.chase_history={};self.hud_schedule=HudSchedule()
            self.generation+=1
        if self.last_phase in ("menu","lobby","results") and self.recorder.status in ("finished","interrupted"):
            self.recorder=Recorder();self.session_window=None;self.active_profile=None;self.chase_history={};self.hud_schedule=HudSchedule()
        if self.recorder.id is None and map_id:
            self.recorder.begin_from_intro(now,map_id);self.reserved=None
            try:self.flush(self.recorder)
            except Exception as exc:self.error=str(exc)[:160]

    def accepts_phase(self,phase):
        if getattr(self,"state_bridge",None):return phase in ("loading","match")
        return phase in ("unknown","match") or (phase=="loading" and self.recorder.status=="recording")

    def scan_interval(self):
        if self.error:return max(2.,self.capture_interval())
        if self.recorder.status=="recording":return max(.25,self.capture_interval()) if self.recorder.gap or self.recorder.awaiting_hud else self.capture_interval()
        return max(1.5 if self.idle_misses>=3 else 1.,self.capture_interval())

    def tick(self):
        self.timer=None
        if self.closed:return
        if not self.enabled():
            self.pause();return
        now=time.monotonic();game=None
        try:
            managed=bool(getattr(self,"state_bridge",None))
            if managed:self.sync_core_session()
            while True:
                try:g,o,error,profile,diagnostic=self.results.get_nowait()
                except queue.Empty:break
                if g!=self.generation:continue
                if error:
                    self.error=error;self.idle_misses=min(3,self.idle_misses+1)
                    continue
                if managed and not self.state_bridge.valid_live(o.now,self.recorder.id):continue
                if managed:
                    if o.end:self.state_bridge.results_hint(o.now)
                    if o.intro:self.state_bridge.map_observation(o.intro,o.now,False,"timeline")
                    o=replace(o,end=None,intro=None)
                self.error=error
                reacquiring=self.recorder.gap or self.idle_misses>0
                self.idle_misses=0 if o.valid or (o.intro and not self.recorder.id) or o.end else min(3,self.idle_misses+1)
                self.last_observation=o;self.last_observation_at=o.now;self.scan_count+=1;self.diagnostic=diagnostic
                if "performance" in diagnostic:
                    self.performance.append(diagnostic["performance"]);self.hud_times.append(o.now)
                if self.recorder.status in ("finished","interrupted"):
                    if managed:continue
                    # A new confirmed map intro or new gameplay after the end
                    # can start its own draft, never overwrite the previous one.
                    if o.valid and any(s in ("free","injured","hooked","downed","carried") for s in o.states) and (o.intro or now-self.recorder.last>15):
                        self.recorder=Recorder();self.session_window=None;self.active_profile=None;self.chase_history={};self.hud_schedule=HudSchedule()
                    else:continue
                was_gap=self.recorder.gap
                self.recorder.observe(o)
                if self.recorder.gap!=was_gap:self.text_epoch+=1
                if o.generators is not None or o.exit_ready is True:
                    self.last_shape_counter=o.now;self.ocr_counter_pending=None
                self.remember_objectives(o,diagnostic)
                if self.recorder.id:
                    self.reserved=None
                    if o.valid and (self.active_profile is None or reacquiring):self.active_profile=profile
                if self.recorder.events:self.flush(self.recorder)
            self.apply_text_results(now)
            phase=self.phase()
            # Map detection is independent of the visible map overlay.
            # A confirmed banner is sufficient to open a draft, not to
            # invent any gameplay observations during the introduction.
            if not managed and phase in ("loading","match") and now>=self.cooldown and not self.blocked():
                hint=self.map_hint()
                new_phase=self.last_phase in ("menu","lobby","results")
                if new_phase and self.recorder.status in ("finished","interrupted"):
                    self.recorder=Recorder();self.session_window=None;self.active_profile=None;self.chase_history={};self.hud_schedule=HudSchedule()
                if hint:self.begin_from_map(hint,now)
            if not self.accepts_phase(phase):
                if not managed and (self.last_phase in ("match","unknown") or self.recorder.status=="recording"):
                    self.generation+=1
                    if self.recorder.status=="recording":
                        self.recorder.finish(now,confirmed=phase=="results");self.flush(self.recorder)
                self.last_game=None;self.idle_misses=0;self.last_objectives=None
                if phase in ("menu","lobby","loading"):self.active_profile=None
                self.last_phase=phase
                return
            if not managed and phase=="match" and self.last_phase in ("menu","lobby","loading","results"):
                # A new confirmed gameplay phase after a confirmed non-match screen.
                if self.recorder.status in ("finished","interrupted") and (self.last_phase in ("menu","lobby","results") or now-self.recorder.last>15):
                    self.recorder=Recorder();self.session_window=None;self.active_profile=None;self.chase_history={};self.hud_schedule=HudSchedule()
                hint=self.map_hint()
                if hint:self.recorder.intro=(hint,now)
            if phase!="unknown":self.last_phase=phase
            game=self.find_window() if sys.platform=="win32" and not self.blocked() else None
            if game is None or (self.last_game is not None and game!=self.last_game):
                self.last_objectives=None
                self.recorder.observe(Observation(now))
                if self.recorder.events:self.flush(self.recorder)
            if not managed and game is None and self.recorder.status=="recording" and self.session_window is not None and not self.blocked():
                # IsWindow checks only OS window metadata. A minimized or
                # unfocused game still exists; an actually closed one does not.
                if not self.window_alive(self.session_window):
                    self.recorder.finish(now);self.flush(self.recorder);self.generation+=1
                    self.session_window=None
            if game and self.recorder.status=="recording":
                hwnd=getattr(game,"hwnd",None)
                if not managed and self.session_window is not None and hwnd!=self.session_window:
                    # A different native game window is a real boundary,
                    # unlike opening a menu or losing focus in the same game.
                    self.recorder.finish(now);self.flush(self.recorder)
                    self.recorder=Recorder();self.session_window=None;self.active_profile=None;self.chase_history={};self.hud_schedule=HudSchedule()
                    self.generation+=1
                self.session_window=hwnd
            if game!=self.last_game:
                self.idle_misses=0;self.text_epoch+=1
            self.last_game=game
            if not game or now<self.cooldown or (self.worker and self.worker.is_alive()):return
            recording=self.recorder.status=="recording" and not self.recorder.awaiting_hud and self.idle_misses<3
            if now-self.last_scan < self.scan_interval():return
            self.last_scan=now
            calibration=getattr(self,"calibration",None)
            if calibration is not None:
                trusted=calibrated_hud_profile(calibration,game.bbox)
                if trusted is None:return
                profiles=[trusted]
            else:
                trusted=self.trusted_profile() if managed else None
                profiles=[trusted] if trusted is not None else [self.active_profile] if recording and self.active_profile else list(dict.fromkeys(self.profiles()))
            read_names=recording
            read_end=not managed  # Dedicated structural scoreboard watcher owns results.
            read_banner=not managed and not self.recorder.id
            read_scores=recording
            read_counter=True
            self.worker=threading.Thread(target=self.scan,args=(self.generation,game,profiles,self.language(),recording,read_names,read_end,read_banner,read_scores,read_counter),daemon=True)
            self.worker.start()
            if recording and now-self.last_flush>=5:
                self.flush(self.recorder);self.last_flush=now
        except Exception as exc:
            self.error=str(exc)[:160]
        finally:
            if not self.closed and self.enabled():
                delay=poll_delay(100,self.last_scan,self.scan_interval(),time.monotonic()) if game else 300
                self.timer=self.root.after(delay,self.tick)
