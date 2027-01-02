"""Opt-in, pre-match Twitch badges from visible floating survivor labels only."""
from dbd_tracker.recognition.scheduler import Priority
from dbd_tracker.recognition.validation import fresh as frame_is_fresh
from dbd_tracker.capture_broker import CaptureCancelled
from dbd_tracker.window_capture import FrameUnavailable
from contextlib import nullcontext
from dataclasses import dataclass, asdict, replace
from pathlib import Path
from difflib import SequenceMatcher
from functools import lru_cache
from dbd_tracker.performance_monitor import measured_scan
import json
import logging
import queue
import re
import sys
import threading
import time
import unicodedata

from dbd_tracker.map_overlay import atomic_bytes
from dbd_tracker.streamer_journal import LobbyJournal, Observation, LobbyMembership
from dbd_tracker.lobby_controls import (READY_BOX,READY_WIDE,BACK_BOX,BACK_WIDE,PROFILE_NICK_BOX,
    READY_WORDS,BACK_WORDS,MENU_WORDS,SEARCH_WORDS,LOADING_WORDS,CONTROL_WORDS)
from dbd_tracker.twitch_api import DEFAULT_CLIENT_ID, TwitchClient, Resolver, AuthRequired, TwitchError, CLIENT, candidates


def key(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text).casefold()
                   if c.isalnum() and not unicodedata.combining(c))


class Characters:
    def __init__(self, catalog):
        self.names = {}
        self.alias_labels = {}
        self.killers = set()
        for base, data in catalog.items():
            if data["role"] == "survivor":
                for name in (base, data.get("en", base), data.get("ru", ""), *data.get("aliases", [])):
                    if name:
                        self.names[key(name)] = base
                        self.alias_labels[key(name)] = name.title() if name.isupper() else name
            elif data["role"]=="killer":
                self.killers.update(key(name) for name in (base,data.get("en",base),data.get("ru",""),*data.get("aliases",[])) if name)

    @lru_cache(maxsize=2048)
    def match(self, text):
        normalized = key(text)
        if normalized in self.names:
            return self.names[normalized]
        if len(normalized) < 7:
            return None
        matches = sorted(((SequenceMatcher(None, normalized, alias).ratio(), base)
                          for alias, base in self.names.items()), reverse=True)
        if matches and matches[0][0] >= .91:
            score, base = matches[0]
            if not any(s >= score-.035 and b != base for s, b in matches[1:]):
                return base
        return None

    def anonymous(self, nickname, character):
        # Custom/private lobbies append _01 etc. Hidden-name formats also
        # include normal or legendary outfit names without a suffix.
        name = re.sub(r"(?:[\s_#-]+[0-9oOlI]{1,3}|\d{1,3})$", "", nickname.strip())
        return self.match(name) is not None or bool(re.fullmatch(r"(?:anonymous|аноним)(?:[\s_#-]*\d+)?", nickname, re.I))

    def anonymous_label(self,nickname):
        """Keep exact anonymous aliases stable across OCR whitespace changes."""
        match=re.fullmatch(r"(.+?)(_\d{1,3})",nickname.strip())
        if not match:return nickname
        label=self.alias_labels.get(key(match[1]))
        return label+match[2] if label else nickname



@dataclass(frozen=True)
class Line:
    text: str
    confidence: float
    box: tuple  # coordinates normalized to game client

    @property
    def center(self):
        return (self.box[0]+self.box[2])/2


@dataclass(frozen=True)
class Player:
    character: str
    nickname: str
    box: tuple


def pair_labels(lines, catalog, my_nick="", audit=None, survivor=False):
    """Recognize known character headers and the smaller line immediately below."""
    headers = [(line, catalog.match(line.text)) for line in lines
               if line.confidence>=.72 and not re.search(r"[_#-]\s*[0-9oOlI]{1,3}$",line.text.strip())]
    headers = [(line, char) for line, char in headers if char]
    found = []
    observations=[]
    for head, char in headers:
        h = head.box[3]-head.box[1]
        if not .005 <= h <= .034 or not .12 <= head.center <= (.92 if survivor else .82):
            continue
        choices = []
        for nick in lines:
            if nick is head or nick.confidence < .69:
                continue
            gap = nick.box[1]-head.box[3]
            delta = abs(nick.center-head.center)
            nh = nick.box[3]-nick.box[1]
            if (-.003 <= gap <= max(.009, h*.9) and delta <= max(.018, (head.box[2]-head.box[0])*.40)
                    and .004 <= nh <= h*1.45 and 1 < len(nick.text.strip()) <= 64):
                choices.append((delta+abs(gap)*.8, nick))
        if not choices:
            continue
        choices.sort(key=lambda item:item[0])
        # Adjacent players can overlap; don't invent an identity if placement is ambiguous.
        if len(choices)>1 and choices[1][0]-choices[0][0] < .002:
            continue
        nick = choices[0][1]
        name = nick.text.strip()
        if name.casefold() == my_nick.strip().casefold():state="self"
        elif catalog.anonymous(name, char):
            state="anonymous";name=catalog.anonymous_label(name)
        elif not candidates(name):state="unsupported"
        else:state="candidate"
        observations.append(Observation(name,char,state,min(head.confidence,nick.confidence),nick.box,head.box))
        if state=="candidate":found.append(Player(char,name,nick.box))
    # Same OCR line cannot belong to two characters. Keep no ambiguous duplicates.
    unique=[p for p in found if sum(q.nickname.casefold()==p.nickname.casefold() for q in found)==1][:4]
    if audit is not None:
        seen=set()
        for item in observations:
            ident=(item.nickname,item.character)
            if ident in seen:continue
            seen.add(ident)
            if item.state=="candidate" and not any(p.nickname==item.nickname and p.character==item.character for p in unique):
                item=Observation(item.nickname,item.character,"ambiguous_ocr",item.confidence,item.box,item.header_box)
            audit.append(item)
            if len(audit)>=4:break
    return unique


def with_unreadable_labels(lines,observations,catalog,survivor=False):
    """Draw a neutral placeholder at a recognized header even before nickname OCR."""
    result=list(observations)
    for head in lines:
        char=catalog.match(head.text) if head.confidence>=.88 and not re.search(r"[_#-]\s*[0-9oOlI]{1,3}$",head.text.strip()) else None
        h=head.box[3]-head.box[1]
        if not char or not .005<=h<=.034 or not .12<=head.center<=(.92 if survivor else .82):continue
        if any(abs(head.center-(o.box[0]+o.box[2])/2)<.035 and
               (-.005<=o.box[1]-head.box[3]<=.035 or abs(o.box[1]-head.box[1])<.004)
               for o in result):continue
        width=max(.025,(head.box[2]-head.box[0])*.70)
        box=(max(0,head.center-width/2),head.box[3]+h*.12,min(1,head.center+width/2),head.box[3]+h*1.0)
        name=f"@unreadable:{key(char)}:{round(head.center*25)}"
        result.append(Observation(name,char,"unreadable",head.confidence,box,head.box))
        if len(result)>=4:break
    return result[:4]


def lobby_controls(lines):
    words={key(s) for s in lines}
    # Cancel belongs to matchmaking as well; it is not a Ready button.
    return not words&(MENU_WORDS|SEARCH_WORDS|LOADING_WORDS) and bool(words&READY_WORDS and words&BACK_WORDS)


def killer_button(image):
    """Conservative visual gate for the red killer emblem at bottom right.

    No game internals. The shape gate intentionally fails closed on unsupported HUDs.
    """
    import numpy as np
    w,h=image.size
    a=np.asarray(image.crop((round(.91*w),round(.89*h),round(.95*w),round(.96*h))).convert("RGB")).astype("int16")
    red=(a[:,:,0]>105)&(a[:,:,0]>a[:,:,1]*1.6)&(a[:,:,0]>a[:,:,2]*1.5)
    if not .045 <= red.mean() <= .38:
        return False
    # Several long narrow vertical strokes, not a flat red button.
    col=red.mean(axis=0)>.20
    groups=int((col & ~np.r_[False,col[:-1]]).sum())
    return groups>=3 and red.mean(axis=0).max()>.35


def preprocess(image):
    """Suppress colorful scenery while preserving small grey/white text."""
    import numpy as np
    a=np.asarray(image.convert("RGB")).astype("int16")
    low=a.min(axis=2)
    m=np.clip((low-85)*2.5,0,255).astype("uint8")
    m[a.max(axis=2)-low>55]=0
    from PIL import Image
    return Image.fromarray(255-m).convert("RGB")


def label_unchanged(previous,current,box,threshold=.76):
    """Compare bright text strokes, tolerant of small shifts and animated scenery."""
    import numpy as np
    from PIL import ImageFilter
    if previous.size!=current.size or not box:return False
    w,h=previous.size
    l,t,r,b=box
    region=(max(0,round(l*w)-3),max(0,round(t*h)-3),min(w,round(r*w)+3),min(h,round(b*h)+3))
    if region[2]-region[0]<6 or region[3]-region[1]<5:return False
    def strokes(image):
        crop=image.crop(region).convert("L")
        gray=np.asarray(crop,dtype=np.float32)
        blur=np.asarray(crop.filter(ImageFilter.GaussianBlur(1.2)),dtype=np.float32)
        return np.maximum(gray-blur-8,0)
    a,b=strokes(previous),strokes(current)
    norm=float(np.linalg.norm(a)*np.linalg.norm(b))
    if norm<100:return False
    if float(np.sum(a*b))/norm>=threshold:return True
    for dy in range(-2,3):
        for dx in range(-2,3):
            if not (dx or dy):continue
            shifted=np.roll(b,(dy,dx),(0,1))
            if float(np.sum(a*shifted))/norm>=threshold:return True
    return False


def label_blank(image,box):
    """Positive evidence of an empty label location, not just missed OCR."""
    import numpy as np
    from PIL import ImageFilter
    if not box:return False
    w,h=image.size
    l,t,r,b=box
    crop=image.crop((max(0,round(l*w)-4),max(0,round(t*h)-3),min(w,round(r*w)+4),min(h,round(b*h)+3))).convert("RGB")
    if crop.width<6 or crop.height<5:return False
    pixels=np.asarray(crop,dtype=np.float32)
    low=pixels.min(axis=2)
    gray=np.asarray(crop.convert("L"),dtype=np.float32)
    base=np.asarray(crop.convert("L").filter(ImageFilter.GaussianBlur(1.2)),dtype=np.float32)
    strokes=(gray-base>9)&(low>65)&(pixels.max(axis=2)-low<65)
    return int(strokes.sum())<max(3,round(strokes.size*.003))


def slot_vacant(image,observation):
    """Positive absence across the movement envelope of both text lines."""
    if image is None or not observation.box:return False
    boxes=[observation.box]
    if observation.header_box:boxes.append(observation.header_box)
    l=min(b[0] for b in boxes);t=min(b[1] for b in boxes)
    r=max(b[2] for b in boxes);b=max(b[3] for b in boxes)
    # A missed match or blank at the *old pixel coordinates* is not absence.
    return label_blank(image,(max(0,l-.02),max(0,t-.03),min(1,r+.02),min(1,b+.03)))


CONTROL_BOXES=((.75,.90,.89,.95),(.045,.928,.115,.965))

CALIBRATED_CONTROLS=("lobby.ready","lobby.back")
CALIBRATED_ROLES=("killer","survivor")


def calibrated_lobby_regions(calibration,size):
    """Return only completed user-approved lobby profiles at this exact size."""
    if getattr(calibration,"svg_templates",False):
        roles={}
        for role in CALIBRATED_ROLES:
            slots=calibration.boxes(tuple(f"lobby.{role}.nick.{n}" for n in range(1,5)),size)
            if slots:roles[role]=slots
        return None,roles
    controls=calibration.boxes(CALIBRATED_CONTROLS,size)
    roles={}
    if controls:
        for role in CALIBRATED_ROLES:
            keys=(f"lobby.{role}.marker",*(f"lobby.{role}.nick.{n}" for n in range(1,5)))
            boxes=calibration.boxes(keys,size)
            if boxes:roles[role]=boxes
    return controls,roles


def _normalized_box(box,size):
    return tuple(v/d for v,d in zip(box,size*2))


def _inside(box,region):
    return bool(box) and region[0]<=box[0]<=box[2]<=region[2] and region[1]<=box[1]<=box[3]<=region[3]


def calibrated_slot_observation(lines,catalog,my_nick,region):
    """One approved region, one nickname (or one character/name pair)."""
    readable=[line for line in lines if _inside(line.box,region) and line.confidence>=.69 and 1<len(line.text.strip())<=64]
    if not readable:return None
    readable.sort(key=lambda line:(line.box[1],line.box[0]))
    header=None;character=""
    if len(readable)>1:
        first=readable[0]
        if first.confidence>=.72 and not re.search(r"[_#-]\s*[0-9oOlI]{1,3}$",first.text.strip()) and catalog.match(first.text):
            header=first;character=catalog.match(first.text)
            readable=[line for line in readable[1:] if line.box[1]>=first.box[3]-.003]
        # Never pick the most optimistic of any conflicting text candidates.
        if len({line.text.strip().casefold() for line in readable})!=1:return None
    if not readable:return None
    line=max(readable,key=lambda x:x.confidence)
    name=line.text.strip()
    if my_nick.strip() and name.casefold()==my_nick.strip().casefold():state="self"
    elif catalog.anonymous(name,character) or re.match(r"^(?:BOT|БОТ)(?:\s|$)",name,re.I):
        state="anonymous";name=catalog.anonymous_label(name)
    elif not candidates(name):state="unsupported"
    else:state="candidate"
    return Observation(name,character,state,min(header.confidence,line.confidence) if header else line.confidence,
                       line.box,header.box if header else ())


def _calibrated_slot_box(calibration,size,role,observation):
    """Locate a previously observed label in its one approved slot."""
    if role not in CALIBRATED_ROLES:return None
    boxes=calibration.boxes(tuple(f"lobby.{role}.nick.{n}" for n in range(1,5)),size)
    if not boxes:return None
    matches=[box for box in boxes if _inside(observation.box,_normalized_box(box,size)) and
             (not observation.header_box or _inside(observation.header_box,_normalized_box(box,size)))]
    return matches[0] if len(matches)==1 else None


def calibrated_slot_unchanged(calibration,role,previous,current,observation,*,nickname_only=False):
    if previous.size!=current.size or observation.state in ("unreadable","ambiguous_ocr"):return False
    box=_calibrated_slot_box(calibration,current.size,role,observation)
    if not box:return False
    l,t,r,b=box;w,h=current.size
    def local(region):
        return ((region[0]*w-l)/(r-l),(region[1]*h-t)/(b-t),
                (region[2]*w-l)/(r-l),(region[3]*h-t)/(b-t))
    a,p=previous.crop(box),current.crop(box)
    # Internal visual verification is clipped even when the OCR line lies
    # right against a calibrated edge. It never relocates the ROI.
    return label_unchanged(a,p,local(observation.box),threshold=.88) and (
        nickname_only or not observation.header_box or label_unchanged(a,p,local(observation.header_box),threshold=.88))


def calibrated_slot_vacant(calibration,role,image,observation):
    if image is None:return False
    box=_calibrated_slot_box(calibration,image.size,role,observation)
    return bool(box and label_blank(image.crop(box),(0,0,1,1)))


def calibrated_controls_unchanged(calibration,role,previous,current):
    if previous.size!=current.size or role not in CALIBRATED_ROLES:return False,False,False
    boxes=calibration.boxes((*CALIBRATED_CONTROLS,f"lobby.{role}.marker"),current.size)
    if not boxes:return False,False,False
    return tuple(label_unchanged(previous.crop(box),current.crop(box),(0,0,1,1)) for box in boxes)

def lobby_visual_evidence(previous,current,rows,tracked=None):
    """Compare only player text and controls, not animated lobby scenery."""
    boxes=[o.box for o in rows if o.box and o.state!="unreadable"]
    if not boxes or previous.size!=current.size:return "unknown"
    labels=len(tracked) if tracked is not None else len(track_rows(previous,current,rows))
    if not labels:labels=sum(label_unchanged(previous,current,box) for box in boxes)
    ready,back=(label_unchanged(previous,current,box) for box in CONTROL_BOXES)
    if labels and (ready or back):return "lobby"
    if labels or ready:return "unknown"
    # Back also stays on the main menu, so it cannot independently prove a
    # lobby. With one label, require both controls gone or positive blanks.
    if len(boxes)>=2 or (not back and all(label_blank(current,box) for box in boxes)):
        return "departed"
    return "unknown"

def track_slot(previous,current,observation,*,strict=False,nickname_only=False):
    """Relocate two matching text lines; never infer identity from body motion.

    Normally both text lines must move together. Strict nickname-only
    matching provides independent identity evidence if the character changes.
    """
    if previous.size!=current.size or not observation.box or (not nickname_only and not observation.header_box):
        return None
    if observation.state in ("unreadable","ambiguous_ocr"):return None
    import cv2
    import numpy as np
    w,h=previous.size
    dx=max(3,round(w*.012));dy=max(3,round(h*.018))
    def pattern(im,rect):
        rgb=np.asarray(im.crop(rect).convert("RGB"),dtype=np.float32)
        gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
        blur=cv2.GaussianBlur(gray,(0,0),1.2)
        out=np.maximum(gray-blur-6,0)
        out[(rgb.min(axis=2)<60)|(rgb.max(axis=2)-rgb.min(axis=2)>85)]=0
        return out
    def scores(box):
        l,t,r,b=(round(v*n) for v,n in zip(box,(w,h,w,h)))
        l-=3;t-=3;r+=3;b+=3
        if r-l<8 or b-t<6 or l-dx<0 or t-dy<0 or r+dx>w or b+dy>h:return None
        template=pattern(previous,(l,t,r,b))
        if np.linalg.norm(template)<100:return None
        search=pattern(current,(l-dx,t-dy,r+dx,b+dy))
        # Slight subpixel movement changes antialiasing, particularly on
        # small gray usernames. Smooth the strokes before integer alignment.
        smooth=lambda a:cv2.GaussianBlur(a,(0,0),.85)
        return cv2.matchTemplate(smooth(search),smooth(template),cv2.TM_CCORR_NORMED),template,search
    nick=scores(observation.box);header=scores(observation.header_box) if not nickname_only else None
    if nick is None or (not nickname_only and header is None):return None
    combined=nick[0] if nickname_only else np.minimum(nick[0],header[0])
    _,score,_,(x,y)=cv2.minMaxLoc(combined)
    if score<.88:return None
    # Similar-looking text elsewhere is not proof. Reject a competing peak.
    competing=combined.copy()
    competing[max(0,y-3):y+4,max(0,x-3):x+4]=0
    if float(competing.max())>=score-.035:return None
    if strict and observation.state=="candidate":
        # A visually similar username (even just one different glyph) is
        # not sufficient to re-use network identity or validate late OCR.
        # Require strong unsmoothed agreement throughout the nickname.
        if score<.94:return None
        template,search=nick[1:]
        target=search[y:y+template.shape[0],x:x+template.shape[1]]
        def similarity(a,b):
            norm=float(np.linalg.norm(a)*np.linalg.norm(b))
            return float(np.sum(a*b))/norm if norm>100 else 0.
        if similarity(template,target)<.90:return None
        step=max(7,round(template.shape[0]*.55))
        for left in range(0,template.shape[1],step):
            a=template[:,left:left+step];b=target[:,left:left+step]
            if np.linalg.norm(a)>60 and similarity(a,b)<.78:return None
    u=(x-dx)/w;v=(y-dy)/h
    def moved(box):return (box[0]+u,box[1]+v,box[2]+u,box[3]+v)
    return replace(observation,box=moved(observation.box),header_box=moved(observation.header_box) if observation.header_box else ())


def track_rows(previous,current,rows,*,strict=False):
    return [moved for row in rows if (moved:=track_slot(previous,current,row,strict=strict)) is not None]


def slot_text_unchanged(previous,current,observation):
    return label_unchanged(previous,current,observation.box,threshold=.95) and (
        not observation.header_box or label_unchanged(previous,current,observation.header_box,threshold=.95))

def lobby_labels_unchanged(previous,current,audit):
    return bool(audit) and all(slot_text_unchanged(previous,current,o) for o in audit) and all(
        label_unchanged(previous,current,box) for box in CONTROL_BOXES)


class LobbyOCR:
    def __init__(self, model_folder, language, pool=None):
        from dbd_tracker.map_overlay import Ocr
        self.model_folder=Path(model_folder);self.pool=pool
        # English headings remain readable even when nicknames use another script.
        self.reader=Ocr(model_folder,"en",pool).engine
        self.cyrillic_reader=None;self.model_retry_at=0.
        self.language=language;self.name_cache={};self.label_pass=0;self.control_cache={};self.control_visual={};self.refine_index=0

    def alternate_reader(self):
        from dbd_tracker.map_overlay import Ocr
        from dbd_tracker.nickname_ocr import request_cyrillic_model
        if self.cyrillic_reader is not None:return self.cyrillic_reader
        model=self.model_folder/"cyrillic.onnx"
        if model.is_file():
            if time.monotonic()<self.model_retry_at:return None
            try:
                self.cyrillic_reader=Ocr(self.model_folder,"ru",self.pool).engine
                self.name_cache.clear();self.control_cache.clear();self.control_visual.clear()
            except Exception:
                self.model_retry_at=time.monotonic()+60
                logging.getLogger("dbd_tracker.runtime").exception("Cyrillic nickname OCR initialization failed")
        else:
            request_cyrillic_model(self.model_folder)
        return self.cyrillic_reader

    def refine(self,image,lines,catalog,my_nick):
        if image is None or not hasattr(self,"model_folder"):return lines
        from dbd_tracker.nickname_ocr import read_nickname
        alternate=None
        w,h=image.size
        # Re-read only paired nickname lines, not the whole scene twice.
        audit=[];pair_labels(lines,catalog,my_nick,audit,survivor=True)
        targets={o.box for o in audit if o.state not in ("anonymous","self")}
        out=[]
        # Limit additional nickname inference to one uncertain crop per frame.
        # Rotate across uncertain rows; cached results remain available.
        uncertain=[line for line in lines if line.box in targets and line.confidence<.95]
        index=getattr(self,"refine_index",0)
        selected=uncertain[index%len(uncertain)] if uncertain else None
        self.refine_index=index+1
        for line in lines:
            if line.box in targets and line.confidence<.95:
                l,t,r,b=line.box
                crop=image.crop((max(0,round(l*w)-3),max(0,round(t*h)-2),min(w,round(r*w)+3),min(h,round(b*h)+2)))
                import hashlib
                token=(getattr(self,"language","en"),line.text,crop.size,hashlib.blake2b(crop.tobytes(),digest_size=16).digest())
                cached=self.name_cache.get(token)
                now=time.monotonic()
                if cached and now-cached[0]<12:name,conf=cached[1]
                elif line is selected:
                    alternate=self.alternate_reader()
                    name,conf=read_nickname(crop,line.text,line.confidence,self.reader,alternate)
                    if len(self.name_cache)>=64:self.name_cache.clear()
                    self.name_cache[token]=(now,(name,conf))
                else:
                    name,conf=line.text,line.confidence
                line=Line(name,conf,line.box)
            out.append(line)
        return out

    def read_zone(self, image, zone, mask=False, scale=2):
        import cv2
        import numpy as np
        w,h=image.size
        l,t,r,b=(round(v*s) for v,s in zip(zone,(w,h,w,h)))
        crop=image.crop((l,t,r,b))
        if mask=="local":
            from dbd_tracker.ocr_filters import local_text_contrast
            crop=local_text_contrast(crop)
        elif mask:
            crop=preprocess(crop)
        arr=cv2.cvtColor(np.asarray(crop.convert("RGB")),cv2.COLOR_RGB2BGR)
        # Avoid blowing up the entire detector input on 1440p/4K.
        # Small targeted nickname crops can still use their full upscale.
        scale=min(scale,1440/max(crop.size))
        arr=cv2.resize(arr,None,fx=scale,fy=scale,interpolation=cv2.INTER_CUBIC if scale>1 else cv2.INTER_AREA)
        reader=(self.alternate_reader() if getattr(self,"language","en")=="ru" else None) or self.reader
        result,_=reader(arr,use_cls=False,text_score=.55)
        lines=[]
        for points,txt,conf in result or []:
            xs=[p[0]/scale+l for p in points]
            ys=[p[1]/scale+t for p in points]
            lines.append(Line(str(txt).strip(),float(conf),(max(l,min(xs))/w,max(t,min(ys))/h,min(r,max(xs))/w,min(b,max(ys))/h)))
        return lines

    def read_control(self,image,zone):
        import cv2
        import numpy as np
        w,h=image.size
        crop=image.crop(tuple(round(v*s) for v,s in zip(zone,(w,h,w,h))))
        # Activate a newly available Russian model before consulting caches.
        alternate=self.alternate_reader() if getattr(self,"language","en")=="ru" else None
        # Buttons barely move; exact-pixel reuse avoids repeated inference.
        import hashlib
        cache=getattr(self,"control_cache",None)
        if cache is None:cache=self.control_cache={}
        token=(zone,crop.size,hashlib.blake2b(crop.tobytes(),digest_size=16).digest())
        if token in cache:return cache[token]
        visual=getattr(self,"control_visual",None)
        if visual is None:visual=self.control_visual={}
        prior=visual.get(zone)
        if prior and label_unchanged(prior[0],crop,(0,0,1,1),threshold=.93):
            return prior[1]
        arr=cv2.cvtColor(np.asarray(crop.convert("RGB")),cv2.COLOR_RGB2BGR)
        result,_=self.reader(arr,use_det=False,use_cls=False)
        text=str(result[0][0]) if result and float(result[0][1])>=.65 else ""
        if getattr(self,"language","en")=="ru" and key(text) not in {"ready","back","backesc","play","cancel","unready"}:
            if alternate is not None:
                alt,_=alternate(arr,use_det=False,use_cls=False)
                if alt and float(alt[0][1])>=.65:text=str(alt[0][0])
        if len(cache)>=48:cache.clear()
        if text:cache[token]=text;visual[zone]=(crop,text)
        return text

    def _scan_known_slots(self,image,catalog,my_nick):
        reference=getattr(self,"slot_reference",None)
        if not reference:return None
        previous,rows=reference
        if previous.size!=image.size or len(rows)!=4 or any(not o.header_box or o.state in {"unreadable","ambiguous_ocr"} for o in rows):return None
        rows=sorted(rows,key=lambda o:(o.box[0]+o.box[2])/2)
        centres=[(o.box[0]+o.box[2])/2 for o in rows]
        relocated=[track_slot(previous,image,o,strict=True) for o in rows]
        changed=[i for i,o in enumerate(rows) if relocated[i] is None and not (not o.header_box and slot_text_unchanged(previous,image,o))]
        if len(changed)>2:return None
        zones={}
        for i in changed:
            o=rows[i];l,t,r,b=o.box;hl,ht,hr,hb=o.header_box
            left=(centres[i-1]+centres[i])/2 if i else 0
            right=(centres[i]+centres[i+1])/2 if i+1<len(rows) else 1
            zone=(max(left,min(l,hl)-.025),max(0,min(t,ht)-.015),min(right,max(r,hr)+.025),min(1,max(b,hb)+.015))
            if not 0<zone[2]-zone[0]<=.21 or not 0<zone[3]-zone[1]<=.13:return None
            zones[i]=zone
        result=[relocated[i] or o for i,o in enumerate(rows) if i not in changed]
        preview=getattr(self,"preview",lambda rows:None)
        if result:preview(list(result))
        for i in changed:
            try:
                lines=self.read_zone(image,zones[i],mask="local",scale=2)
                refined=self.refine(image,lines,catalog,my_nick)
                fresh=[];pair_labels(refined,catalog,my_nick,fresh)
                fresh=with_unreadable_labels(refined,fresh,catalog)
                fresh=[o for o in fresh if abs((o.box[0]+o.box[2])/2-centres[i])<=.045]
                if len(fresh)==1:result.extend(fresh)
            except (CaptureCancelled,MemoryError):raise
            except Exception as exc:
                import logging
                logging.getLogger("dbd_tracker.runtime").warning("Lobby position OCR: %s",type(exc).__name__)
            if result:preview(list(result))
        # Never pass two conflicting observations of the same nickname to the resolver.
        result=[o for o in result if o.state!="candidate" or sum(q.nickname.casefold()==o.nickname.casefold() for q in result)==1]
        self.partial_scan=True
        return result

    def _recover_lower_line(self,image,lines,catalog,my_nick,zone,survivor=False):
        """Read one missed nickname crop below an identified character."""
        if image is None:return lines
        rows=[];pair_labels(lines,catalog,my_nick,rows,survivor=survivor)
        if len(rows)>=4:return lines
        missing=with_unreadable_labels(lines,rows,catalog,survivor)
        missing=[o for o in missing if o.state=="unreadable"]
        if not missing:return lines
        # Rotate across unreadable slots on successive passes.
        i=getattr(self,"missing_pass",0);self.missing_pass=i+1
        o=missing[i%len(missing)]
        l,t,r,b=o.header_box;mid=(l+r)/2;h=b-t
        region=(max(zone[0],mid-.075),max(zone[1],b-.003),
                min(zone[2],mid+.075),min(zone[3],b+max(.027,h*2.3)))
        if region[0]>=region[2] or region[1]>=region[3]:return lines
        extra=self.read_zone(image,region,mask="local",scale=2.5)
        return [*lines,*(line for line in extra if not any(abs(line.center-old.center)<.008 and abs(line.box[1]-old.box[1])<.006 for old in lines))]

    def _killer_labels(self,image,catalog,my_nick,audit,*,require_identity=False):
        self.gate_reason="lobby"
        partial=self._scan_known_slots(image,catalog,my_nick)
        if partial is not None and (not require_identity or len(partial)>=2 and not any(o.state=="self" for o in partial)):
            self.lobby_role="killer"
            if audit is not None:audit.extend(partial)
            return True,[Player(o.character,o.nickname,o.box) for o in partial if o.state=="candidate"]
        compact=(.29,.34,.56,.55)
        mode=getattr(self,"label_pass",0)%4
        zone=(.14,.20,.80,.75) if mode==3 else (.24,.28,.65,.67) if mode==2 else compact
        self.label_pass=getattr(self,"label_pass",0)+1
        lines=self.read_zone(image,zone,mask="local" if mode in (0,3) else True,scale=2.2)
        lines=[line for line in lines if zone[0]<=line.box[0]<=line.box[2]<=zone[2] and zone[1]<=line.box[1]<=line.box[3]<=zone[3]]
        observed=[];pair_labels(lines,catalog,my_nick,observed)
        # A red emblem alone cannot prove role: require two independent
        # distant paired labels, without our own name, before using them.
        recovered=False
        if require_identity and sum(o.confidence>=.80 for o in observed)<2 and not any(o.state=="self" for o in observed):
            lines=self._recover_lower_line(image,lines,catalog,my_nick,zone)
            observed=[];pair_labels(lines,catalog,my_nick,observed);recovered=True
        if require_identity and (sum(o.confidence>=.80 for o in observed)<2 or any(o.state=="self" for o in observed)):
            self.gate_reason="survivor_identity"
            return False,[]
        self.lobby_role="killer"
        getattr(self,"preview",lambda rows:None)(with_unreadable_labels(lines,observed,catalog))
        if not recovered:lines=self._recover_lower_line(image,lines,catalog,my_nick,zone)
        rows=[]
        players=pair_labels(self.refine(image,lines,catalog,my_nick),catalog,my_nick,rows)
        if audit is not None:audit.extend(with_unreadable_labels(lines,rows,catalog))
        # Retain a successful compact detection profile instead of forcing
        # a wide, lower-resolution pass after already reading every label.
        if len(rows)==4 and all(o.state not in ("unreadable","ambiguous_ocr") for o in rows):
            self.label_pass=0
        return True,players

    def _safe_survivor_rows(self,rows):
        if any(o.state=="self" for o in rows):return rows
        known=getattr(self,"known_peer_names",set())
        return [replace(o,state="unreadable",nickname=f"@unreadable:{key(o.character)}:{round((o.box[0]+o.box[2])*12.5)}")
                if o.state=="candidate" and o.nickname not in known else o for o in rows]

    def read_template_lines(self,image,slots,catalog):
        """Segment and recognize all approved slots in one model admission."""
        import cv2
        import numpy as np
        from dbd_tracker.recognition.lobby_lines import line_regions,recognize_lines
        entries=[]
        for slot,box in enumerate(slots):
            crop=image.crop(box)
            for l,t,r,b in line_regions(crop):
                region=(box[0]+l,box[1]+t,box[0]+r,box[1]+b)
                arr=cv2.cvtColor(np.asarray(crop.crop((l,t,r,b))),cv2.COLOR_RGB2BGR)
                entries.append((slot,_normalized_box(region,image.size),arr))
        if not entries:return [[] for _ in slots]
        crops=[entry[2] for entry in entries]
        readings=recognize_lines(self.reader,crops)
        # Always use the English model for English character captions. For
        # uncertain text, optionally read the same line with the local mixed-
        # script model (including nicknames when UI language is English).
        uncertain=[i for i,(text,score) in enumerate(readings)
                   if score<.90 or getattr(self,"language","en")=="ru"]
        if uncertain:
            alternate=self.alternate_reader()
            if alternate is not None:
                from dbd_tracker.nickname_ocr import choose_name
                results=recognize_lines(alternate,[crops[i] for i in uncertain])
                for i,alt in zip(uncertain,results):
                    if not catalog.match(readings[i][0]):
                        readings[i]=choose_name(*readings[i],[alt])
        grouped=[[] for _ in slots]
        for (slot,region,_),(text,confidence) in zip(entries,readings):
            if text:grouped[slot].append(Line(text,confidence,region))
        return grouped

    def _template_scan(self,image,catalog,my_nick,audit):
        """Only completed, manually positioned rectangles, no scene OCR."""
        import hashlib
        self.partial_scan=False;self.lobby_role="";self.gate_reason="calibration_required"
        _,roles=calibrated_lobby_regions(self.calibration,image.size)
        if not roles:return False,[]
        own=my_nick.strip()
        cache=getattr(self,"calibrated_cache",{});next_cache={};eligible=[]
        # Reuse exact pixels only; animation is cheap to re-read in a batch.
        slots=[(role,i,box) for role in ("survivor","killer")
               for i,box in enumerate(roles.get(role,()),1)]
        alternate_ready=bool(getattr(self,"cyrillic_reader",None)) or (hasattr(self,"model_folder") and (self.model_folder/"cyrillic.onnx").is_file())
        tokens=[(image.size,role,i,box,getattr(self,"language","en"),alternate_ready,
                 hashlib.blake2b(image.crop(box).tobytes(),digest_size=16).digest())
                for role,i,box in slots]
        missing=[n for n,token in enumerate(tokens) if token not in cache]
        if missing:
            groups=self.read_template_lines(image,[slots[n][2] for n in missing],catalog)
            for n,lines in zip(missing,groups):next_cache[tokens[n]]=lines
        for token in tokens:
            if token in cache:next_cache[token]=cache[token]
        self.calibrated_cache=next_cache;self.partial_scan=not missing
        for role in ("survivor","killer"):
            rows=[]
            for (slot_role,i,box),token in zip(slots,tokens):
                if slot_role!=role:continue
                region=_normalized_box(box,image.size)
                lines=next_cache.get(token,[])
                row=calibrated_slot_observation(lines,catalog,own,region)
                # A known character caption alone is not a readable nickname.
                # Preserve the slot locally, never invent a Twitch identity.
                caption=next((line for line in lines if line.confidence>=.85 and catalog.match(line.text)),None)
                if caption and (row is None or row.box==caption.box and row.state!="self"):
                    row=Observation(f"@unreadable:{role}:{i}",catalog.match(caption.text),"unreadable",caption.confidence,region,caption.box)
                if row:rows.append(row)
            rows=[replace(o,state="ambiguous_ocr") if sum(q.nickname.casefold()==o.nickname.casefold() for q in rows)>1 else o for o in rows]
            strong=[o for o in rows if o.confidence>=.78 and o.state in ("candidate","anonymous","self","unsupported")]
            self_seen=any(o.state=="self" for o in strong)
            # Role confirmation is independent of missing/anonymous nicknames.
            # In particular, two clear killer nicknames are sufficient even
            # when the other two slots are clipped or written in another script.
            if (role=="survivor" and self_seen and len(strong)>=2) or (
                    role=="killer" and not self_seen and (len(strong)>=3 or
                    len(strong)>=2 and all(o.confidence>=.85 for o in strong))):
                eligible.append((role,rows))
                if role=="survivor":break
        if len(eligible)!=1:
            self.gate_reason="lobby_role";return False,[]
        self.lobby_role,rows=eligible[0];self.gate_reason="lobby"
        getattr(self,"on_controls",lambda:None)()
        if audit is not None:audit.extend(rows)
        return True,[Player(o.character,o.nickname,o.box) for o in rows if o.state=="candidate"]

    def _calibrated_scan(self,image,catalog,my_nick,audit):
        """No guessed roles, moving rectangles, or fallback whole-scene reads."""
        self.partial_scan=False;self.lobby_role="";self.gate_reason="calibration_required"
        calibration=self.calibration
        controls,roles=calibrated_lobby_regions(calibration,image.size)
        if not roles:return False,[]
        read=lambda box:self.read_control(image,_normalized_box(box,image.size))
        ready,back=(read(box) for box in controls)
        if any(key(text) in MENU_WORDS|SEARCH_WORDS|LOADING_WORDS for text in (ready,back)):
            self.gate_reason="main_menu";return False,[]
        if not lobby_controls((ready,back)):
            self.gate_reason="lobby_controls";return False,[]
        own=my_nick.strip() or getattr(self,"known_self_name","").strip()
        # If the user has not supplied their nickname, only an explicitly
        # calibrated profile label may be used as independent identity.
        if not own and (profile:=calibration.box("lobby.profile",image.size)):
            own=read(profile).strip()
        matched=[]
        for role,(marker,*_) in roles.items():
            text=read(marker)
            expected=calibration.expected(f"lobby.{role}.marker",image.size)
            if expected and key(expected):
                proved=key(text)==key(expected)
            elif role=="killer":proved=key(text) in catalog.killers
            else:proved=bool(own and text.strip().casefold()==own.casefold())
            if proved:matched.append(role)
        if len(matched)!=1:
            self.gate_reason="lobby_role";return False,[]
        role=self.lobby_role=matched[0]
        self.gate_reason="lobby"
        getattr(self,"on_controls",lambda:None)()
        import hashlib
        cache=getattr(self,"calibrated_cache",{})
        next_cache={};rows=[];all_cached=True
        for slot,box in enumerate(roles[role][1:],1):
            region=_normalized_box(box,image.size)
            crop=image.crop(box)
            token=(image.size,role,slot,box,getattr(self,"language","en"),
                   hashlib.blake2b(crop.tobytes(),digest_size=16).digest())
            if token in cache:lines=cache[token]
            else:
                # Preprocess only these very pixels; resizing concerns OCR
                # input quality, not UI geometry or a spatial search.
                lines=self.read_zone(image,region,mask="local",scale=2)
                all_cached=False
            next_cache[token]=lines
            row=calibrated_slot_observation(lines,catalog,own,region)
            if row:rows.append(row)
        self.calibrated_cache=next_cache
        self.partial_scan=all_cached
        # Overlapping boxes may have read a nickname twice. Fail closed on
        # ambiguity, including the identity of the user's own slot.
        rows=[replace(o,state="ambiguous_ocr") if sum(q.nickname.casefold()==o.nickname.casefold() for q in rows)>1 else o for o in rows]
        if role=="survivor" and not any(o.state=="self" for o in rows):
            if not own or not getattr(self,"known_survivor",False):
                self.gate_reason="survivor_identity"
                return False,[]
            rows=self._safe_survivor_rows(rows)
        if audit is not None:audit.extend(rows)
        return True,[Player(o.character,o.nickname,o.box) for o in rows if o.state=="candidate"]

    def scan(self, image, catalog, my_nick, audit=None):
        if getattr(self,"calibration",None) is not None:
            if getattr(self.calibration,"svg_templates",False):return self._template_scan(image,catalog,my_nick,audit)
            return self._calibrated_scan(image,catalog,my_nick,audit)
        self.partial_scan=False;self.lobby_role=""
        self.gate_reason="killer_emblem"
        ready=self.read_control(image,READY_BOX)
        if key(ready) not in CONTROL_WORDS:ready=self.read_control(image,READY_WIDE)
        if key(ready) in MENU_WORDS|SEARCH_WORDS|LOADING_WORDS:
            self.label_pass=0;self.gate_reason="main_menu";return False,[]
        red_emblem=killer_button(image);killer=red_emblem;role_caption=False
        if getattr(self,"known_survivor",False):
            killer=False
        elif not killer or my_nick:
            # Public matchmaking uses a gray emblem when the countdown is
            # active. The visible killer name under Ready is an independent,
            # stronger role signal than the colour of the emblem.
            role=self.read_control(image,(.75,.95,.865,.99))
            role_caption=key(role) in catalog.killers; killer=role_caption
        # Controls are independently sampled. No search outside an identified lobby.
        back=self.read_control(image,BACK_BOX)
        if key(back) not in BACK_WORDS:back=self.read_control(image,BACK_WIDE)
        quick=[back,ready]
        if any(key(x) in MENU_WORDS|SEARCH_WORDS|LOADING_WORDS for x in quick):
            self.label_pass=0;self.gate_reason="main_menu";return False,[]
        # An independent fresh phase confirmation can replace a missed Back
        # label, but never a missing Ready label or a positive Play label.
        ready_words=READY_WORDS
        strict_ready=key(ready) in ready_words
        phase_ready=getattr(self,"confirmed_lobby",False) and strict_ready
        controls_confirmed=lobby_controls(quick)
        if not controls_confirmed and not phase_ready:
            controls=self.read_zone(image,(.0,.90,.17,.99),scale=1.5)+self.read_zone(image,(.74,.88,.91,.97),scale=1.5)
            control_text=[line.text for line in controls if line.confidence>=.65]
            strict_ready=strict_ready or any(key(text) in ready_words for text in control_text)
            if any(key(x) in MENU_WORDS|SEARCH_WORDS|LOADING_WORDS for x in control_text):
                self.label_pass=0;self.gate_reason="main_menu";return False,[]
            controls_confirmed=lobby_controls(control_text)
            if not controls_confirmed:
                self.gate_reason="lobby_controls"
                return False,[]
        if controls_confirmed and strict_ready:getattr(self,"on_controls",lambda:None)()
        distant_attempted=False
        if not role_caption and red_emblem and image is not None and not getattr(self,"known_survivor",False):
            # Custom killer lobbies may not show the killer caption under
            # Ready. Prove the distinct floating campsite geometry first.
            distant_attempted=True
            proved,players=self._killer_labels(image,catalog,my_nick,audit,require_identity=True)
            if proved:return True,players
            killer=False
        if not killer:
            # Survivor names are above the characters, not in the killer's
            # distant campsite. Require our own visible name before sending
            # any other player's nickname.
            # Rotate contrast on incomplete frames; gray aliases can vanish
            # in the white-text mask against snow and other bright scenery.
            mode=getattr(self,"survivor_pass",0)
            self.survivor_pass=mode+1
            lines=self.read_zone(image,(.29,.09,.94,.32),mask=True if mode%2==0 else "local",scale=1.4)
            initial=[]
            known_self=getattr(self,"known_self_name","")
            effective=my_nick or known_self
            pair_labels(lines,catalog,effective,initial,survivor=True)
            if image is not None and initial and not any(o.state=="self" for o in initial) and not getattr(self,"known_survivor",False):
                # The profile caption is a local, independent self identity,
                # useful when the configured nickname is blank or outdated.
                profile=self.read_control(image,PROFILE_NICK_BOX)
                matches=[o for o in initial if profile and o.nickname.casefold()==profile.strip().casefold()]
                if len(matches)==1:
                    effective=matches[0].nickname
                    initial=[];pair_labels(lines,catalog,effective,initial,survivor=True)
            if effective and (any(o.state=="self" for o in initial) or getattr(self,"known_survivor",False)):
                self.lobby_role="survivor"
                getattr(self,"preview",lambda rows:None)(with_unreadable_labels(lines,self._safe_survivor_rows(initial),catalog,True))
            if image is not None and len(initial)<4 and mode%2==1:
                # Recover a missed nickname directly beneath a recognized header.
                for head in tuple(lines):
                    if head.confidence<.80 or not catalog.match(head.text):continue
                    if any(abs(head.center-(o.box[0]+o.box[2])/2)<.035 and 0<=o.box[1]-head.box[3]<.035 for o in initial):continue
                    h=head.box[3]-head.box[1]
                    zone=(max(.29,head.center-.065),max(.09,head.box[3]-.002),min(.94,head.center+.065),min(.32,head.box[3]+max(.022,h*2.1)))
                    for line in self.read_zone(image,zone,mask="local",scale=2):
                        if not any(abs(line.center-old.center)<.008 and abs(line.box[1]-old.box[1])<.006 for old in lines):lines.append(line)
                    break
            observed=[]
            players=pair_labels(self.refine(image,lines,catalog,effective),catalog,effective,observed,survivor=True)
            if effective and (any(o.state=="self" for o in observed) or (observed and getattr(self,"known_survivor",False))):
                self.lobby_role="survivor"
                if not any(o.state=="self" for o in observed):
                    # Previously proven role, but self is presently unreadable;
                    # do not send newly encountered names while identity is uncertain.
                    observed=self._safe_survivor_rows(observed)
                    confirmed={o.nickname for o in observed if o.state=="candidate"}
                    players=[p for p in players if p.nickname in confirmed]
                if audit is not None:audit.extend(with_unreadable_labels(lines,observed,catalog,True))
                self.gate_reason="lobby"
                return True,players
            if not distant_attempted and not getattr(self,"known_survivor",False):
                # Gray countdown/custom controls also lose their role
                # caption. The distant labels can still prove killer role.
                proved,players=self._killer_labels(image,catalog,my_nick,audit,require_identity=True)
                if proved:return True,players
            if observed:
                # The lobby is confirmed but our identity may still be
                # unreadable. Show position-only placeholders, never query
                # Twitch for a potentially own or anonymous nickname.
                if getattr(self,"confirmed_lobby",False):
                    tentative=[Observation(f"@unreadable:{key(o.character)}:{round((o.box[0]+o.box[2])*12.5)}",
                                          o.character,"unreadable",o.confidence,o.box,o.header_box) for o in observed if o.box]
                    getattr(self,"preview",lambda rows:None)(with_unreadable_labels(lines,tentative,catalog,True))
                self.gate_reason="survivor_identity"
                return False,[]
            self.gate_reason="survivor_identity"
            return False,[]
        return self._killer_labels(image,catalog,my_nick,audit)



def nickname_distance(a,b):
    """Levenshtein distance, case-insensitive; never a Twitch search variant."""
    a,b=a.casefold(),b.casefold()
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        nxt=[i]
        for j,y in enumerate(b,1):
            nxt.append(min(nxt[-1]+1,row[j]+1,row[j-1]+(x!=y)))
        row=nxt
    return row[-1]


class LobbyRoster:
    """Roster survives partial observations; only confirmed absence/replacement removes a visit."""
    def __init__(self):self.rows={};self.misses={};self.missing_since={};self.replacements={};self.promoted=set()
    def clear(self):self.rows.clear();self.misses.clear();self.missing_since.clear();self.replacements.clear();self.promoted.clear()
    def remove(self,names):
        for n in names:
            self.rows.pop(n,None);self.misses.pop(n,None);self.missing_since.pop(n,None);self.replacements.pop(n,None)
    @staticmethod
    def close(a,b):
        return abs((a.box[0]+a.box[2]-b.box[0]-b.box[2])/2)<.035 and abs(a.box[1]-b.box[1])<.045
    def normalize(self,rows):
        # Case-only OCR variations represent the same Twitch login. Do not
        # use character/skin names to determine membership.
        existing={n.casefold():n for n in self.rows}
        return [replace(o,nickname=existing.get(o.nickname.casefold(),o.nickname)) for o in rows]
    def update(self,audit,players,now=None,vacant=(),*,locked=(),tolerance=1,matched=(),changed=(),vote=True):
        now=time.monotonic() if now is None else now
        self.promoted=set()
        current={o.nickname:o for o in self.normalize(audit) if o.box}
        for name,old in list(self.rows.items()):
            if name in current:
                self.misses[name]=0;self.missing_since.pop(name,None)
                if vote:self.replacements.pop(name,None)
                continue
            replacements=[o for o in current.values() if self.close(old,o)]
            if old.state=="unreadable" and any(o.state!="unreadable" for o in replacements):
                self.remove((name,));continue
            if name in vacant and vote:
                self.misses[name]=self.misses.get(name,0)+1
                first=self.missing_since.setdefault(name,now)
            else:
                if vote:self.misses[name]=0;self.missing_since.pop(name,None)
                first=self.missing_since.get(name,now)
            different=next((o for o in replacements if o.state not in ("unreadable","ambiguous_ocr") and o.confidence>=.88),None)
            hits=0;needed=2
            if different and name not in matched:
                # A small edit is plausible OCR noise, particularly when the
                # old text still matches visually. Never fuzzy-match a login
                # for a network request; only delay a possible replacement.
                limit=min(tolerance,max(0,(min(len(name),len(different.nickname))-1)//3))
                near=nickname_distance(name,different.nickname)<=limit
                if name in locked and near:
                    # Positive matching pixels always win; if visual proof is
                    # unavailable, require an additional high-confidence OCR.
                    needed=3 if name in changed else 4
                    if name not in changed and different.confidence<.95:different=None
                if different and vote:
                    prior=self.replacements.get(name)
                    hits=1+prior[1] if prior and prior[0].casefold()==different.nickname.casefold() else 1
                    self.replacements[name]=(different.nickname,hits)
                elif vote:self.replacements.pop(name,None)
            elif vote:self.replacements.pop(name,None)
            if hits>=needed or (vote and self.misses.get(name,0)>=3 and now-first>=5):
                if hits>=needed and different and different.state=="candidate":self.promoted.add(different.nickname)
                self.remove((name,))
            elif replacements:
                for o in replacements:current.pop(o.nickname,None)
        for name,o in current.items():
            if name in self.rows or len(self.rows)<4:self.rows[name]=o
        return list(self.rows.values())


class Presence:
    """Distinct OCR frames confirm names; visual tracking never grants identity."""
    def __init__(self):
        self.previous={}
        self.visible={}
        self.votes={}
        self.last_frame=None
    def drop(self,names):
        for n in names:
            self.visible.pop(n,None);self.votes.pop(n,None);self.previous.pop(n,None)
    def observe(self,roster,observations,frame=None,proven=()):
        current={o.nickname:Player(o.character,o.nickname,o.box) for o in roster if o.state=="candidate"}
        self.drop((set(self.visible)|set(self.votes))-set(current))
        self.visible={n:current[n] for n in self.visible if n in current}
        if frame is None or (self.last_frame is not None and frame<=self.last_frame):return self.visible
        self.last_frame=frame
        rows={o.nickname:o for o in roster if o.state=="candidate"}
        observed_names={o.nickname for o in observations if o.state=="candidate"}
        for n in tuple(self.votes):
            if n not in self.visible and n not in observed_names and n in rows and any(
                    o.state=="candidate" and LobbyRoster.close(rows[n],o) for o in observations):
                self.votes.pop(n,None)
        seen=set()
        for o in observations:
            n=o.nickname
            if n in seen:continue
            seen.add(n)
            if o.state!="candidate" or o.confidence<.80 or n not in current or n in self.visible:continue
            previous=self.votes.get(n)
            hits=previous[1]+1 if previous and 0<frame-previous[0]<=12 else 1
            self.votes[n]=(frame,hits)
            if hits>=2 or n in proven:self.visible[n]=current[n]
        return self.visible
    def update(self,lobby,players,confirmed=()):
        # Compatibility helper for direct callers: consecutive exact names.
        current={p.nickname:p for p in players} if lobby else {}
        self.visible={n:p for n,p in current.items() if n in self.previous}
        self.previous=current
        return self.visible


@dataclass
class Settings:
    enabled: bool=False
    client_id: str=DEFAULT_CLIENT_ID
    show_offline: bool=True
    language: str="en"
    provider: str="decapi"
    badge_x: float=0.0
    badge_y: float=0.0
    badge_scale: int=100
    background_capture: bool=False
    nickname_tolerance: int=1

    @classmethod
    def load(cls,path):
        try:
            raw=json.loads(path.read_text(encoding="utf-8"))
            client=raw["client_id"] if CLIENT.fullmatch(str(raw.get("client_id",""))) else DEFAULT_CLIENT_ID
            provider=raw.get("provider")
            legacy=provider not in ("decapi","heatsync","official")
            if legacy:provider="official" if client else "decapi"
            # Existing users only opted into official Twitch, not third-party
            # lookups; require a new enable action if the provider changes.
            enabled=raw.get("enabled") is True and not (legacy and not client)
            def bounded(key,low,high,default):
                v=raw.get(key)
                return v if type(v) in (int,float) and low<=v<=high else default
            return cls(enabled,client,raw.get("show_offline") is not False,
                       raw.get("language") if raw.get("language") in ("en","ru") else "en",provider,bounded("badge_x",-.15,.15,0.),bounded("badge_y",-.15,.15,0.),int(bounded("badge_scale",70,150,100)),raw.get("background_capture") is True,raw["nickname_tolerance"] if type(raw.get("nickname_tolerance")) is int and 0<=raw["nickname_tolerance"]<=3 else 1)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            return cls()

    def save(self,path):
        path.parent.mkdir(parents=True,exist_ok=True)
        atomic_bytes(path,json.dumps(asdict(self)).encode())


class StreamerController:
    def __init__(self, root, home, find_window, blocked, catalog, my_nick, encounter_counts=lambda names:{}, remember_twitch=lambda values:None,capture_broker=None,confirmed_gameplay=lambda:False,ocr_pool=None,window_capture=None,foreground=lambda game:True):
        self.root=root
        self.home=Path(home)/"overlays"
        self.path=self.home/"streamers.json"
        self.settings=Settings.load(self.path)
        self.catalog=Characters(catalog)
        self.my_nick=my_nick
        self.find_window=find_window
        self.blocked=blocked
        self.window_capture=window_capture;self.foreground=foreground;self.frame_wait=False;self.capture_retry_at=0;self.target_identity=None;self.exit_misses=0
        self.capture_mode=None
        self.capture_broker=capture_broker;self.confirmed_gameplay=confirmed_gameplay;self.ocr_pool=ocr_pool;self.phase=lambda:"unknown";self.early_exit=lambda:False;self.capture_interval=lambda:1.
        self.presence=Presence()
        self.journal=LobbyJournal()
        self.members=LobbyMembership()
        self.encounter_counts=encounter_counts
        self.remember_twitch=remember_twitch
        self._recent_candidates={}
        self._candidate_lock=threading.Lock()
        self.gate_misses=0
        self.positions={}
        self.roster=LobbyRoster()
        self.generation=0
        self.messages=queue.Queue()
        self.ocr=None
        self.ocr_language=None
        self.scan_worker=None
        self.visual_anchors={};self.position_at={};self.visual_vacancies={};self.retired_at={}
        self.visual_worker=None;self.last_visual=-1e9;self.visual_reference=None;self.visual_misses=0;self.visual_last_at=-1e9;self.latest_visual=None;self.last_full_ocr=-1e9
        self.network_worker=None
        self.network_workers={}
        self.auth_worker=None
        self.client=None
        self.resolver=None
        self.public_resolvers={}
        self.cancel=threading.Event()
        self.timer=None
        self.closed=False
        self.suspended=False
        self.last_scan=-1e9
        self.last_frame=0
        self.last_scan_capture=None
        self.last_phase="unknown"
        self.last_lobby_frame=None
        self.retry_at=0
        self.game=None
        self.status="disabled"
        self.window=None
        self.listeners=[]
        self.lobby=False;self.lobby_epoch=None

    def recent_candidates(self):
        # Only a short-lived lookup buffer; durable entries require saved matches.
        with self._candidate_lock:
            now=time.time()
            return {n:v for n,v in self._recent_candidates.items() if now-v[1]<7200}

    def remember_lookup(self,batch,diagnostics):
        accepted={n:(diagnostics[n][1],time.time()) for n,t in batch.items()
                  if self.members.visits.get(n)==t and self.members.inflight.get(n)==t
                  and n in diagnostics and diagnostics[n][0] in
                  ("live","live_dbd","live_cached","live_dbd_cached","offline","channel_unknown")
                  and diagnostics[n][1]}
        if not accepted:return
        with self._candidate_lock:
            now=time.time()
            self._recent_candidates={n:v for n,v in self._recent_candidates.items() if now-v[1]<7200}
            self._recent_candidates.update(accepted)
        try:self.remember_twitch(accepted)
        except Exception:pass  # Metadata storage must not break lobby scanning.

    def notify(self):
        for listener in list(self.listeners):
            try:listener()
            except Exception:self.listeners.remove(listener)

    def clear(self,reason="paused",preserve=False):
        self.journal.freeze(reason)
        self.positions={}
        self.visual_anchors.clear();self.position_at.clear();self.visual_vacancies.clear();self.retired_at.clear()
        self.generation+=1
        self.presence=Presence()
        if preserve:self.members.interrupt()
        else:self.members.reset();self.roster.clear();self.gate_misses=0
        self.last_frame=0
        self.last_scan_capture=None
        self.last_lobby_frame=None
        self.lobby=False;self.lobby_epoch=None;self.frame_wait=False;self.exit_misses=0
        self.capture_retry_at=0;self.capture_mode=None;self.last_scan=-1e9
        self.visual_reference=None;self.visual_misses=0;self.visual_last_at=-1e9;self.latest_visual=None;self.last_full_ocr=-1e9
        if self.window:self.window.hide()

    def changed(self):
        self.settings.save(self.path)
        if self.settings.provider!="official":self.cancel.set()
        if self.client and self.client.client_id!=self.settings.client_id:
            self.cancel.set()
            self.client=None
            self.resolver=None
        self.clear()
        self.retry_at=0
        self.status="waiting" if self.settings.enabled else "disabled"
        self.notify()

    def _client(self):
        if self.client is None:
            self.client=TwitchClient(self.settings.client_id)
            self.resolver=Resolver(self.client)
        return self.client

    def _selected_resolver(self):
        if self.settings.provider=="official":
            self._client()
            return self.resolver
        from dbd_tracker.public_twitch import PublicResolver
        provider=self.settings.provider
        if provider not in self.public_resolvers:
            self.public_resolvers[provider]=PublicResolver(provider)
        return self.public_resolvers[provider]

    def probe(self):
        """Explicit test on a known public Twitch account, not a lobby nickname."""
        if self.network_worker and self.network_worker.is_alive():return
        if self.auth_worker and self.auth_worker.is_alive():return
        try:resolver=self._selected_resolver()
        except AuthRequired:
            self.status="client_id";self.notify();return
        generation=self.generation
        self.status="testing";self.notify()
        def worker():
            try:
                from dbd_tracker.public_twitch import PublicResolver
                args={"cancelled":lambda:self.closed or generation!=self.generation} if isinstance(resolver,PublicResolver) else {}
                result=resolver.check(["twitchdev"],time.monotonic(),**args)
                status=getattr(resolver,"status","connected")
                self.messages.put(("probe",generation,status if "twitchdev" in result else "network_error"))
            except AuthRequired:self.messages.put(("probe",generation,"connect"))
            except Exception:self.messages.put(("probe",generation,"network_error"))
        self.network_worker=threading.Thread(target=worker,daemon=True)
        self.network_worker.start()

    def connect(self, browser):
        if self.auth_worker and self.auth_worker.is_alive():
            return
        try:client=self._client()
        except AuthRequired:
            self.status="client_id";self.notify();return
        self.clear()
        self.cancel=threading.Event()
        cancel=self.cancel
        self.status="authorizing";self.notify()
        def worker():
            try:
                client.authorize(browser,cancel)
                if not cancel.is_set():self.messages.put(("auth",client,"connected"))
            except AuthRequired:self.messages.put(("auth",client,"connect"))
            except Exception:self.messages.put(("auth",client,"network_error"))
        self.auth_worker=threading.Thread(target=worker,daemon=True)
        self.auth_worker.start()

    def disconnect(self):
        self.cancel.set()
        client=self.client
        if client is None and CLIENT.fullmatch(self.settings.client_id):
            try:client=self._client()
            except Exception:pass
        self.client=None;self.resolver=None
        self.clear()
        if client:
            def revoke_local():
                try:client.disconnect()
                except Exception:pass
            threading.Thread(target=revoke_local,daemon=True).start()
        self.status="connect";self.notify()

    def outside_lobby(self):
        phase=self.phase()
        if getattr(self,"state_bridge",None):return phase!="lobby"
        if self.early_exit() or phase not in ("unknown","lobby","menu"):return True
        if phase=="lobby":return False
        if self.lobby and self.last_lobby_frame is not None and time.monotonic()-self.last_lobby_frame<12:return False
        return self.confirmed_gameplay()

    def can_scan_lobby(self):
        # Observe lobby controls independently of an often delayed phase OCR.
        # Rendering and network requests still require authoritative LOBBY.
        if getattr(self,"state_bridge",None):
            if getattr(getattr(self,"calibration",None),"svg_templates",False):
                return self.phase() in ("unknown","menu","search","lobby","results")
            return self.phase() in ("unknown","menu","search","lobby")
        return not self.outside_lobby()

    def calibration_ready(self,game):
        calibration=getattr(self,"calibration",None)
        if calibration is None:return True
        l,t,r,b=game.bbox
        return bool(calibrated_lobby_regions(calibration,(r-l,b-t))[1])

    def background_ready(self,game):
        if not self.settings.background_capture or self.window_capture is None:return False
        probe=getattr(self.capture_broker,"background_ready",None)
        return bool(probe(game)) if callable(probe) else True

    def _track_label(self,previous,current,o,role,*,strict=False,nickname_only=False):
        calibration=getattr(self,"calibration",None)
        if calibration is None:return track_slot(previous,current,o,strict=strict,nickname_only=nickname_only)
        return o if calibrated_slot_unchanged(calibration,role,previous,current,o,nickname_only=nickname_only) else None

    def _slot_vacant(self,image,o,role):
        calibration=getattr(self,"calibration",None)
        return slot_vacant(image,o) if calibration is None else calibrated_slot_vacant(calibration,role,image,o)

    def lobby_visible(self,now):
        if not self.lobby or self.outside_lobby() or self.frame_wait:return False
        if getattr(self,"state_bridge",None):
            # A positive recent visual lease is needed even if the core still
            # reports lobby while its text detector is busy.
            return self.visual_misses==0 and self.last_lobby_frame is not None and 0<=now-self.last_lobby_frame<=max(3.,2.5*self.capture_interval())
        if self.phase()=="lobby" and (self.game is None or self.foreground(self.game)):return True
        return (self.last_lobby_frame is not None
                and 0<=now-self.last_lobby_frame<=max(5.,2.5*self.capture_interval()))

    def badges_visible(self):
        if getattr(self,"state_bridge",None):
            at=self.last_lobby_frame
            if self.visual_misses or at is None or not 0<=time.monotonic()-at<=max(3.,2.5*self.capture_interval()):return False
        return bool(self.lobby and self.positions and not self.outside_lobby())

    def scan_interval(self):
        interval=self.capture_interval()
        return interval
    def start(self):
        if not self.closed and self.timer is None:
            delay=75 if self.game else 250
            self.timer=self.root.after(delay,self.tick)

    def finish_match(self):
        self.clear()

    def toggle_visibility(self):
        self.suspended=not self.suspended
        self.clear(preserve=True)

    def close(self):
        self.closed=True;self.cancel.set()
        if self.timer is not None:
            try:self.root.after_cancel(self.timer)
            except Exception:pass
        self.timer=None
        self.clear()
        if self.window:self.window.destroy();self.window=None
        if self.scan_worker is None or not self.scan_worker.is_alive():self.ocr=None;self.ocr_language=None
        self.listeners.clear()

    @measured_scan("streamers_visual","capture_broker")
    def _watch_visual(self,generation,game,reference):
        """Cheap foreground-only exit check, independent of queued OCR."""
        try:
            def valid():
                return not self.closed and generation==self.generation and self.settings.enabled and not self.suspended and self.find_window()==game and self.foreground(game) and self.calibration_ready(game)
            if not valid():return
            if self.capture_broker is None:raise CaptureCancelled("Shared capture unavailable")
            image,_,at=self.capture_broker.capture(game,"streamers_visual",game.bbox,valid,borrow_full=True,include_timestamp=True)
            if not valid():return
            self.latest_visual=(generation,game,at,image)
            ref_at,ref_image,rows=reference
            anchors=dict(self.visual_anchors) or {o.nickname:(ref_at,ref_image,o) for o in rows}
            tracked=[];vacant=set();verified=set()
            role=self.journal.role
            for name,(_,previous,o) in anchors.items():
                moved=self._track_label(previous,image,o,role,strict=True)
                if moved is None and o.state=="candidate":moved=self._track_label(previous,image,o,role,strict=True,nickname_only=True)
                if moved is not None:
                    tracked.append(moved);verified.add(name)
                else:
                    moved=self._track_label(previous,image,o,role)
                    if moved is not None:tracked.append(moved)
                    elif self._slot_vacant(image,o,role):vacant.add(name)
            calibration=getattr(self,"calibration",None)
            if calibration is None:evidence=lobby_visual_evidence(ref_image,image,rows,tracked)
            elif getattr(calibration,"svg_templates",False):
                evidence="lobby" if len(tracked)>=2 else "departed" if not tracked and vacant else "unknown"
            else:
                ready,back,marker=calibrated_controls_unchanged(calibration,role,ref_image,image)
                if tracked and marker and (ready or back):evidence="lobby"
                elif not tracked and not ready and not marker and (len(rows)>=2 or (not back and vacant)):evidence="departed"
                else:evidence="unknown"
            if valid():self.messages.put(("visual",generation,at,ref_at,evidence,tracked,vacant,image,verified))
        except (CaptureCancelled,OSError,RuntimeError):return

    @measured_scan("streamers","capture_broker")
    def _scan(self,generation,game,language):
        try:
            def active():return not self.closed and generation==self.generation and not self.blocked() and self.find_window()==game and self.settings.enabled and not self.suspended and self.can_scan_lobby() and self.calibration_ready(game)
            if not active():return
            if self.ocr is None or self.ocr_language!=language:
                self.ocr=LobbyOCR(self.home/"models",language,self.ocr_pool) if self.ocr_pool is not None else LobbyOCR(self.home/"models",language);self.ocr_language=language
            calibration=getattr(self,"calibration",None)
            svg=bool(getattr(calibration,"svg_templates",False))
            self.ocr.calibration=calibration
            if not active():return
            def grab():
                if not self.foreground(game):
                    if not self.background_ready(game):raise CaptureCancelled("Background capture paused")
                    def visible():return active() and self.background_ready(game) and not self.foreground(game)
                    try:return self.window_capture(game,visible)
                    except (OSError,RuntimeError,ImportError) as exc:
                        if visible():raise FrameUnavailable("Background frame unavailable") from exc
                        raise CaptureCancelled() from exc
                def visible():return active() and self.foreground(game)
                if self.capture_broker is None:raise CaptureCancelled("Shared capture unavailable")
                try:image,_,at=self.capture_broker.capture(game,"streamers",game.bbox,visible,borrow_full=True,include_timestamp=True)
                except CaptureCancelled as exc:
                    if visible():raise FrameUnavailable("Foreground frame unavailable") from exc
                    raise
                if not visible():raise CaptureCancelled()
                return image,at
            latest=self.latest_visual
            if self.foreground(game) and latest and latest[0]==generation and latest[1]==game and 0<=time.monotonic()-latest[2]<.25 and (self.last_scan_capture is None or latest[2]>self.last_scan_capture):
                captured_at,image=latest[2:]
            else:
                image,captured_at=grab()
                self.messages.put(("captured",generation,captured_at))
            if not active():return
            reference=self.visual_reference
            reuse=(calibration is None and reference and self.lobby and time.monotonic()-self.last_full_ocr<3
                    and len(reference[2])==4 and all(o.state not in {"unreadable","ambiguous_ocr"} for o in reference[2])
                    and all(o.state!="candidate" or o.nickname in self.members.visits for o in reference[2]))
            moved=track_rows(reference[1],image,reference[2],strict=True) if reuse else []
            if reuse and (len(moved)==4 and all(label_unchanged(reference[1],image,b) for b in CONTROL_BOXES)
                    or all(not o.header_box for o in reference[2]) and lobby_labels_unchanged(reference[1],image,reference[2])):
                audit=moved if len(moved)==4 else list(reference[2])
                players=[Player(o.character,o.nickname,o.box) for o in audit if o.state=="candidate"]
                if active():self.messages.put(("scan",generation,True,players,audit,"lobby",captured_at,captured_at,set(),image,self.journal.role,False))
                return
            self.ocr.slot_reference=(reference[1],reference[2]) if reuse else None
            audit=[]
            self.ocr.confirmed_lobby=self.phase()=="lobby" or self.lobby
            self.ocr.known_survivor=self.lobby and (self.journal.role=="survivor" or any(o.state=="self" for o in self.roster.rows.values()))
            self.ocr.known_self_name=next((o.nickname for o in self.roster.rows.values() if o.state=="self"),"")
            self.ocr.known_peer_names=set(self.members.visits)
            def fresh_frame():
                latest=self.latest_visual
                if latest and latest[0]==generation and latest[1]==game and 0<=time.monotonic()-latest[2]<.4:
                    return latest[3],latest[2]
                fresh,fresh_at=grab()
                self.messages.put(("captured",generation,fresh_at))
                return fresh,fresh_at
            def verified_rows(rows,fresh):
                verified=[]
                role=getattr(self.ocr,"lobby_role","")
                for o in rows:
                    moved=self._track_label(image,fresh,o,role,strict=True)
                    if moved is None and o.state=="candidate":moved=self._track_label(image,fresh,o,role,strict=True,nickname_only=True)
                    if moved is not None:verified.append(moved)
                    elif calibration is None and not o.header_box and slot_text_unchanged(image,fresh,o):verified.append(o)
                if calibration is None:controls_ok=any(label_unchanged(image,fresh,box) for box in CONTROL_BOXES)
                elif getattr(calibration,"svg_templates",False):controls_ok=len(verified)>=2
                else:
                    ready,back,marker=calibrated_controls_unchanged(calibration,role,image,fresh)
                    controls_ok=marker and (ready or back)
                if (verified and controls_ok
                        and (not any(o.state=="self" for o in rows) or any(o.state=="self" for o in verified))):
                    return verified
                return []
            def preview(rows):
                if not rows or not active():return
                if time.monotonic()-captured_at<1.5:
                    self.messages.put(("preview",generation,captured_at,rows,image,getattr(self.ocr,"lobby_role",""),captured_at))
                else:
                    fresh,at=fresh_frame()
                    verified=verified_rows(rows,fresh)
                    if verified and active():self.messages.put(("preview",generation,at,verified,fresh,getattr(self.ocr,"lobby_role",""),captured_at))
            self.ocr.preview=preview
            # SVG role detection uses exactly the nicknames themselves. Do
            # not report a phase from a stale original frame before the
            # visual revalidation below succeeds.
            self.ocr.on_controls=(lambda:None) if svg else (
                lambda:self.messages.put(("lobby_controls",generation,captured_at)) if active() else None)
            with (self.ocr_pool.guard(lambda:active() and frame_is_fresh(captured_at,20),priority=Priority.NORMAL,key="lobby") if self.ocr_pool is not None else nullcontext()):
                lobby,players=self.ocr.scan(image,self.catalog,self.my_nick(),audit)
            if not getattr(self.ocr,"partial_scan",False):self.last_full_ocr=time.monotonic()
            original_at=captured_at
            vacancy_image=image
            if lobby and audit and time.monotonic()-captured_at>=2 and active():
                refreshed_image,fresh_at=fresh_frame()
                # Never run extra OCR to validate an already aging result.
                verified=verified_rows(audit,refreshed_image)
                if verified:
                    audit=verified
                    players=[p for p in players if any(o.nickname==p.nickname for o in audit)]
                    captured_at=fresh_at;vacancy_image=refreshed_image
                else:
                    # This is an expired observation, not a new roster.
                    if active():self.messages.put(("stale",generation,original_at))
                    return
            names={o.nickname.casefold() for o in audit}
            role=getattr(self.ocr,"lobby_role","") or self.journal.role
            missing={n for n,old in tuple(self.roster.rows.items()) if n.casefold() not in names and self._slot_vacant(vacancy_image,old,role)}
            matched=set();changed=set()
            # Distinguish a transcription error from a real new nickname in
            # the same slot, independently of the character's outfit.
            for n,(at,previous,old) in tuple(self.visual_anchors.items()):
                if n.casefold() in names or at>captured_at or not any(self.roster.close(old,o) for o in audit):continue
                if self._track_label(previous,vacancy_image,old,role,strict=True,nickname_only=True) is not None:matched.add(n)
                else:changed.add(n)
            if active():
                if svg and lobby:self.messages.put(("lobby_controls",generation,captured_at))
                self.messages.put(("scan",generation,lobby,players,audit,self.ocr.gate_reason,captured_at,original_at,missing,vacancy_image,getattr(self.ocr,"lobby_role",""),True,matched,changed))
        except CaptureCancelled:return
        except FrameUnavailable:
            if active():self.messages.put(("frame_wait",generation))
        except Exception as exc:
            # A failed model/reader must not poison subsequent lobby scans.
            self.ocr=None;self.ocr_language=None
            logging.getLogger("dbd_tracker.runtime").exception("Lobby OCR failed (%s)",type(exc).__name__)
            self.messages.put(("scan_error",generation))
        finally:
            if self.closed:self.ocr=None;self.ocr_language=None

    def _lookup(self,generation,batch,resolver):
        names=tuple(batch)
        def current(name):return self.members.visits.get(name)==batch[name] and self.members.inflight.get(name)==batch[name]
        try:
            from dbd_tracker.public_twitch import PublicResolver
            args={"cancelled":lambda:self.closed or generation!=self.generation or self.blocked() or self.outside_lobby()} if isinstance(resolver,PublicResolver) else {}
            if self.closed or generation!=self.generation or not self.lobby_visible(time.monotonic()) or self.blocked() or self.find_window()!=self.game or not all(current(n) for n in names):
                self.messages.put(("aborted",generation,batch));return
            if isinstance(resolver,PublicResolver):
                from concurrent.futures import ThreadPoolExecutor, as_completed
                def resolve(name):
                    # Each player has independent result/cache state; public
                    # API rate limiting is shared by all workers.
                    single=PublicResolver(resolver.provider,get=resolver.get,budget=resolver.budget)
                    result=single.check((name,),time.monotonic(),cancelled=lambda:args["cancelled"]() or not current(name))
                    return result,single.status,dict(single.diagnostics)
                if len(names)==1:
                    name=names[0]
                    result,status,diagnostics=resolve(name)
                    self.messages.put(("lookup",generation,{name:batch[name]},result,status,diagnostics))
                    return
                with ThreadPoolExecutor(max_workers=3) as pool:
                    pending={pool.submit(resolve,name):name for name in names}
                    for future in as_completed(pending):
                        name=pending[future];one={name:batch[name]}
                        try:
                            result,status,diagnostics=future.result()
                            self.messages.put(("lookup",generation,one,result,status,diagnostics))
                        except TwitchError as exc:self.messages.put(("error",generation,one,"network_error",exc.retry))
                        except Exception:self.messages.put(("error",generation,one,"network_error",15))
            else:
                resolver.forget(names)
                result=resolver.check(names,time.monotonic(),**args)
                diagnostics=dict(getattr(resolver,"diagnostics",{}))
                self.messages.put(("lookup",generation,batch,result,getattr(resolver,"status","connected"),diagnostics))
        except AuthRequired:self.messages.put(("error",generation,batch,"connect",30))
        except TwitchError as exc:self.messages.put(("error",generation,batch,"network_error",exc.retry))
        except Exception:self.messages.put(("error",generation,batch,"network_error",15))

    def _launch_independent(self,batch,now,auth_busy):
        self.network_workers={key:worker for key,worker in self.network_workers.items() if worker.is_alive()}
        if not batch or auth_busy or now<self.retry_at:return
        # The official resolver caches tokens internally: serialize it.
        # Public providers share a budget but each player has its own worker.
        limit=1 if self.settings.provider=="official" else 3
        capacity=max(0,limit-len(self.network_workers))
        for name,token in list(batch.items())[:capacity]:
            one={name:token}
            self.members.started(one)
            self.journal.request_count+=1
            self.members.apply(self.journal)
            try:
                resolver=self._selected_resolver()
                worker=threading.Thread(target=self._lookup,args=(self.generation,one,resolver),daemon=True)
                self.network_workers[(self.generation,name,token)]=worker
                worker.start()
            except AuthRequired:
                self.status="client_id";self.retry_at=now+30
                self.members.finished(one,{name:("error","")},retry_seconds=30)
                self.members.apply(self.journal)
            except Exception:
                self.network_workers.pop((self.generation,name,token),None)
                self.members.finished(one,{name:("error","")},retry_seconds=20)
                self.members.apply(self.journal)
            self.notify()

    def _retire(self,names,at):
        """Owner-thread removal, atomically invalidating all state for a visit."""
        names=set(names)
        if not names:return
        self.roster.remove(names);self.presence.drop(names);self.members.departed(names)
        for n in names:
            self.positions.pop(n,None);self.position_at.pop(n,None)
            self.visual_anchors.pop(n,None);self.visual_vacancies.pop(n,None)
            if not n.startswith("@unreadable:"):self.retired_at[n.casefold()]=at
        # A delayed OCR result must not revive a confirmed departure.
        self.retired_at={n:t for n,t in self.retired_at.items() if at-t<=30}
        self.journal.rows=tuple(r for r in self.journal.rows if r.nickname not in names)
        if self.visual_reference:
            t,image,rows=self.visual_reference
            remaining=tuple(o for o in rows if o.nickname not in names)
            self.visual_reference=(t,image,remaining) if remaining else None

    def _eligible_rows(self,rows,origin,at):
        result=[]
        last_retired=max(self.retired_at.values(),default=-1e9)
        for o in self.roster.normalize(rows):
            if origin<=self.retired_at.get(o.nickname.casefold(),-1e9):continue
            if origin<=last_retired and o.nickname not in self.roster.rows:continue
            # The identity may be useful even if a newer visual frame has
            # already moved its badge; do not rewind its coordinates.
            old=self.roster.rows.get(o.nickname)
            if old and at<self.position_at.get(o.nickname,-1e9):
                o=replace(o,box=old.box,header_box=old.header_box)
            result.append(o)
        return result

    def _record_positions(self,rows,at,image=None,*,verified=None,role=None):
        """Merge observations for existing identities, never replace the roster."""
        for o in rows:
            n=o.nickname
            if not o.box or n not in self.roster.rows or at<self.position_at.get(n,-1e9):continue
            self.positions[n]=Player(o.character,n,self._display_box(o,image,role))
            self.position_at[n]=at
            self.roster.rows[n]=o
            self.visual_vacancies.pop(n,None)
            if image is not None and (verified is None or n in verified):
                self.visual_anchors[n]=(at,image,o)
        # Rows retained after an incomplete OCR pass still own a badge.
        for n,o in self.roster.rows.items():
            if o.box and n not in self.positions:
                self.positions[n]=Player(o.character,n,self._display_box(o,image,role))

    def _visual_update(self,at,tracking):
        moved=tracking[0] if tracking else []
        vacant=tracking[1] if len(tracking)>1 else set()
        image=tracking[2] if len(tracking)>2 else None
        verified=tracking[3] if len(tracking)>3 else None
        moving={o.nickname for o in moved}
        moved=[replace(self.roster.rows[o.nickname],box=o.box,header_box=o.header_box)
               for o in moved if o.nickname in self.roster.rows]
        self._record_positions(moved,at,image,verified=verified)
        departed=[]
        for n in tuple(self.roster.rows):
            if n in moving or n not in vacant:
                self.visual_vacancies.pop(n,None);continue
            if at<=self.position_at.get(n,-1e9):continue
            first,count,last=self.visual_vacancies.get(n,(at,0,-1e9))
            if at<=last:continue
            # Do not accumulate absences across disconnected frame sequences.
            if at-last>1.5:first,count=at,0
            count+=1;self.visual_vacancies[n]=(first,count,at)
            if count>=3 and at-first>=.7:departed.append(n)
        if departed:
            self._retire(departed,at);self.last_scan=-1e9
            self.notify()

    def _display_box(self,o,image,role=None):
        cal=getattr(self,"calibration",None)
        if image is not None and getattr(cal,"svg_templates",False):
            known=role or getattr(getattr(self,"journal",None),"role",None)
            roles=(known,) if known in CALIBRATED_ROLES else CALIBRATED_ROLES
            matches=[box for candidate in roles if (box:=_calibrated_slot_box(cal,image.size,candidate,o))]
            if len(matches)==1:return _normalized_box(matches[0],image.size)
        return o.box

    def _publish_roster(self,observed,at,image,role,*,identity_frame=None,proven=()):
        actual={o.nickname:o for o in observed}
        # Only accepted, actually observed rows may advance their visual
        # template. Retained rows keep the previous image and last position.
        accepted=[o for n,o in actual.items() if n in self.roster.rows and self.roster.rows[n].state==o.state]
        ref_rows=[o for o in accepted if at>=self.position_at.get(o.nickname,-1e9)]
        self._record_positions(accepted,at,image,role=role)
        audit=list(self.roster.rows.values())
        self.presence.observe(audit,observed,identity_frame,proven)
        self.members.update((o.nickname for o in audit if o.state=="candidate"),self.presence.visible)
        self.journal.scan(audit,self.presence.visible,role=role)
        count_names={o.nickname for o in audit if o.state in ("candidate","unsupported") and o.nickname not in self.members.meetings}
        if count_names:
            try:self.members.meetings.update(self.encounter_counts(count_names))
            except Exception:pass
        self.members.apply(self.journal)
        # The shared reference is for controls and fast full-frame reuse;
        # it may be partial. Per-player references above remain independent.
        if image is not None and ref_rows and (not self.visual_reference or at>self.visual_reference[0]) and (not self.visual_misses or at>=self.visual_last_at):
            self.visual_reference=(at,image,tuple(ref_rows));self.visual_misses=0

    def tick(self):
        self.timer=None
        if self.closed:return
        now=time.monotonic()
        try:
            # A cached menu phase must not block sampling the Ready button.
            # Clear the previous roster once on menu entry, then let current
            # visible lobby controls establish the next lobby independently.
            phase=self.phase()
            if phase=="menu" and self.last_phase!="menu" and self.lobby:
                # A confirmed phase transition by itself is insufficient if
                # our own lobby controls were more recently visible.
                self.last_scan=-1e9
            if phase=="lobby" and self.last_phase!="lobby":self.last_scan=-1e9
            self.last_phase=phase
            # Invalidate queued scans and network results before applying them.
            if not self.can_scan_lobby() and (self.game is not None or self.lobby or self.roster.rows or self.positions or self.journal.active):
                self.clear("phase_wait");self.game=None
                self.status="phase_wait" if self.settings.enabled else "disabled"
                self.notify()
            while True:
                try:msg=self.messages.get_nowait()
                except queue.Empty:break
                kind,*args=msg
                if kind=="auth":
                    client,status=args
                    if client is self.client and not self.cancel.is_set():
                        self.status=status;self.retry_at=0;self.notify()
                    continue
                if args[0]!=self.generation:continue
                if kind=="lobby_controls":
                    if getattr(self,"state_bridge",None) and self.can_scan_lobby():
                        if getattr(getattr(self,"calibration",None),"svg_templates",False):
                            self.state_bridge.lobby_observation(args[1],roster_only=True)
                        else:self.state_bridge.lobby_observation(args[1])
                    continue
                if kind=="captured":
                    self.frame_wait=False
                    self.capture_retry_at=0
                    if self.status=="frame_wait":
                        self.status="lobby" if self.lobby else "scanning";self.journal.reason=self.status
                    self.journal.capture_count+=1
                    self.journal.attempted_at=time.time()
                elif kind=="visual":
                    _,at,ref_at,evidence,*tracking=args
                    self.journal.capture_count+=1
                    self.journal.attempted_at=time.time()
                    if not self.visual_reference or self.visual_reference[0]!=ref_at or not 0<=now-at<1.5 or at<=self.visual_last_at:continue
                    self.visual_last_at=at
                    if evidence=="departed":self.visual_misses+=1
                    elif evidence=="lobby":self.visual_misses=0
                    if self.visual_misses>=2:
                        self.clear("phase_wait");self.status="phase_wait";self.last_scan=-1e9
                    else:
                        # Continue to authorize lookups for visually confirmed
                        # labels while a slow OCR job is still running.
                        if evidence=="lobby" and self.last_lobby_frame is not None:
                            self.last_lobby_frame=max(self.last_lobby_frame,at)
                        # If every other player leaves, the remaining Ready
                        # control may be the only evidence. Positive per-slot
                        # vacancy is useful even without a new lobby lease.
                        if evidence in ("lobby","unknown") and tracking:self._visual_update(at,tracking)
                        continue
                elif kind=="stale":
                    _,at=args
                    self.journal.processed_count+=1;self.journal.stale_count+=1
                    self.journal.scan_ms=max(0.,(now-at)*1000)
                    self.last_scan=-1e9
                elif kind=="preview":
                    _,at,rows,*frames=args
                    if getattr(self,"state_bridge",None):
                        if not self.state_bridge.valid_lobby(at):continue
                        self.lobby_epoch=self.state_bridge.engine.snapshot().lobby_epoch
                    if self.outside_lobby() or not rows or not 0<=now-at<4:continue
                    if self.last_scan_capture is not None and at<=self.last_scan_capture:continue
                    if self.visual_misses and at<=self.visual_last_at:continue
                    origin=frames[2] if len(frames)>2 else at
                    rows=self._eligible_rows(rows,origin,at)
                    # Preview draws neutral placeholders but never grants a
                    # network identity or counts as a second OCR frame.
                    for o in rows:
                        if o.state!="unreadable":
                            for name,old in tuple(self.roster.rows.items()):
                                if old.state=="unreadable" and self.roster.close(old,o):
                                    self._retire((name,),at)
                        if o.nickname not in self.roster.rows and (len(self.roster.rows)>=4 or any(self.roster.close(old,o) for old in self.roster.rows.values())):continue
                        self.roster.rows[o.nickname]=o
                    self.lobby=True;self.gate_misses=0;self.exit_misses=0;self.last_lobby_frame=max(at,self.last_lobby_frame or at)
                    self._publish_roster(rows,at,frames[0] if frames else None,frames[1] if len(frames)>1 else None)
                    self.status="lobby"
                elif kind=="scan":
                    _,lobby,players,audit,reason,captured_at,*original=args
                    self.journal.processed_count+=1
                    self.journal.scan_ms=max(0.,(now-(original[0] if original else captured_at))*1000)
                    if getattr(self,"state_bridge",None):
                        svg=getattr(getattr(self,"calibration",None),"svg_templates",False)
                        phase_at=captured_at if svg else original[0] if original else captured_at
                        if not self.state_bridge.valid_lobby(phase_at):
                            # A failed or first positive scan is useful
                            # locally, but must never authorize API requests
                            # or overlays before the core confirms the lobby.
                            if not self.lobby and self.can_scan_lobby() and 0<=now-captured_at<=5:
                                if svg and lobby and audit:
                                    self.journal.scan(audit,{},role=original[3] if len(original)>3 else None,provisional=True)
                                self.journal.reason="confirming_lobby" if lobby else reason
                                self.status=self.journal.reason
                                if lobby:self.last_scan=-1e9
                                self.notify()
                            continue
                        self.lobby_epoch=self.state_bridge.engine.snapshot().lobby_epoch
                    if self.outside_lobby():continue
                    # Keep the last accepted roster, but expose discarded scans
                    # rather than silently showing an empty journal.
                    if not 0<=now-captured_at<=max(5.,2.5*self.capture_interval()):
                        self.journal.stale_count+=1
                        if not self.lobby_visible(now):
                            if lobby and audit and not self.journal.rows:
                                self.journal.scan(audit,{})
                                self.journal.freeze("stale")
                            else:self.journal.reason="stale"
                        self.last_scan=-1e9
                        self.notify()
                        continue
                    if self.last_scan_capture is not None and captured_at<=self.last_scan_capture:continue
                    if self.visual_misses and captured_at<=self.visual_last_at:continue
                    self.last_scan_capture=captured_at
                    self.last_frame=now
                    if lobby:
                        self.lobby=True
                        self.last_lobby_frame=max(captured_at,self.last_lobby_frame or captured_at)
                        origin=original[0] if original else captured_at
                        audit=self._eligible_rows(audit,origin,captured_at)
                        before=set(self.roster.rows)
                        real=original[4] if len(original)>4 else True
                        vote=real and (self.presence.last_frame is None or origin>self.presence.last_frame)
                        self.roster.update(audit,players,now,vacant=original[1] if len(original)>1 else (),
                                           locked=set(self.members.visits),tolerance=self.settings.nickname_tolerance,
                                           matched=original[5] if len(original)>5 else (),
                                           changed=original[6] if len(original)>6 else (),vote=vote)
                        self._retire(before-set(self.roster.rows),captured_at)
                        self.gate_misses=0;self.exit_misses=0
                        self._publish_roster(audit,captured_at,original[2] if len(original)>2 else None,
                                             original[3] if len(original)>3 else None,
                                             identity_frame=origin if vote else None,proven=self.roster.promoted)
                        if self.status in ("waiting","scanning","phase_wait","main_menu","ocr_error","disabled","frame_wait","confirming_lobby","lobby_role","survivor_identity","calibration_required"):self.status="lobby"
                    else:
                        if reason=="survivor_identity":
                            # Lobby controls are still present; only the identity is unreadable.
                            if self.lobby:
                                self.last_lobby_frame=captured_at
                                origin=original[0] if original else captured_at
                                if self.presence.last_frame is None or origin>self.presence.last_frame:
                                    before=set(self.roster.rows)
                                    self.roster.update([],[],now,vacant=original[1] if len(original)>1 else ())
                                    self._retire(before-set(self.roster.rows),captured_at)
                                    self.presence.observe(list(self.roster.rows.values()),[],origin)
                            self.gate_misses=0
                        else:self.gate_misses+=1
                        if not self.lobby:
                            self.journal.reason=reason
                            self.status="scanning"
                        all_blank=bool(self.roster.rows and len(original)>1 and set(self.roster.rows)<=original[1])
                        self.exit_misses=self.exit_misses+1 if reason=="main_menu" or (reason=="lobby_controls" and all_blank) else 0
                        if (reason=="main_menu" and self.exit_misses>=2) or self.exit_misses>=4 or (self.phase()=="menu" and reason=="main_menu"):
                            self.clear(reason)
                            self.last_frame=now
                            self.journal.freeze(reason,observed=True);self.status="main_menu" if reason=="main_menu" else "scanning"
                        # An OCR miss alone is not an exit from the lobby.
                elif kind=="frame_wait":
                    self.frame_wait=True;self.capture_retry_at=now+min(2.,max(.5,self.scan_interval()))
                    self.journal.reason="frame_wait";self.status="frame_wait"
                elif kind=="scan_error":
                    self.journal.processed_count+=1
                    if not self.lobby:
                        self.journal.freeze("ocr_error",observed=True)
                    self.status="ocr_error"
                elif kind=="lookup":
                    _,batch,result,status,diagnostics=args
                    self.remember_lookup(batch,diagnostics)
                    self.members.finished(batch,diagnostics)
                    if self.journal.active:self.members.apply(self.journal)
                    self.status=status
                elif kind=="aborted":
                    _,batch=args
                    for n,t in batch.items():
                        if self.members.inflight.get(n)==t:self.members.inflight.pop(n,None)
                    if self.journal.active:self.members.apply(self.journal)
                elif kind=="probe":
                    _,self.status=args
                elif kind=="error":
                    _,batch,status,retry=args
                    self.status=status
                    if not getattr(self,"overlay_managed",False) or status=="connect":self.retry_at=now+retry
                    self.members.finished(batch,{n:("error","") for n in batch},retry_seconds=retry)
                    if self.journal.active:self.members.apply(self.journal)
                self.notify()
            active=self.settings.enabled and not self.suspended and sys.platform=="win32" and self.can_scan_lobby()
            if not self.settings.enabled and (self.scan_worker is None or not self.scan_worker.is_alive()):
                self.ocr=None;self.ocr_language=None
            game=self.find_window() if active else None
            calibration_required=bool(game and not self.calibration_ready(game))
            if calibration_required:
                if self.lobby or self.game is not None or self.roster.rows:
                    self.clear("calibration_required")
                    self.game=None
                self.status="calibration_required"
                game=None
            if game!=self.game:
                if game:
                    identity=(getattr(game,"hwnd",id(game)),getattr(game,"pid",None))
                    if self.target_identity is not None and identity!=self.target_identity:
                        self.clear("scanning")
                    self.target_identity=identity
                    self.last_scan=-1e9
                    self.capture_retry_at=0
                    if not self.lobby:self.status="scanning"
                    elif self.positions:self.journal.active=True;self.journal.reason="lobby"
                self.game=game
                self.notify()
            if not game:
                reason=("calibration_required" if calibration_required else "disabled" if not self.settings.enabled else "phase_wait" if not self.can_scan_lobby()
                        else "paused" if self.suspended or self.blocked() else "waiting")
                if self.journal.reason!=reason:
                    if self.lobby and active:self.journal.reason=reason
                    else:self.journal.freeze(reason)
                    self.notify()
            if game:
                # OCR may be queued behind another module. Do not destroy a
                # confirmed lobby solely because the current scan is slow.
                foreground=self.foreground(game)
                mode="foreground" if foreground else "background" if self.background_ready(game) else (
                    "background_unavailable" if self.settings.background_capture else "background_paused")
                if mode!=self.capture_mode:
                    prior=self.capture_mode;self.capture_mode=mode
                    # Focus or backend recovery permits an immediate retry.
                    # Do not clear a failed-frame flag merely because the game
                    # remained focused; only a delivered frame proves recovery.
                    if prior is not None:
                        self.frame_wait=False;self.capture_retry_at=0;self.last_scan=-1e9
                    if mode in ("foreground","background") and self.status in ("background_paused","background_unavailable"):
                        self.status="lobby" if self.lobby else "scanning";self.journal.reason=self.status;self.notify()
                can_capture=mode in ("foreground","background") and now>=self.capture_retry_at
                if mode in ("background_paused","background_unavailable") and self.status!=mode:
                    self.status=mode;self.journal.reason=mode;self.notify()
                if foreground and self.lobby and self.visual_reference and now-self.last_visual>=.20 and (self.visual_worker is None or not self.visual_worker.is_alive()):
                    self.last_visual=now
                    self.visual_worker=threading.Thread(target=self._watch_visual,args=(self.generation,game,self.visual_reference),daemon=True)
                    self.visual_worker.start()
                if not self.blocked() and can_capture and now-self.last_scan>=self.scan_interval() and (self.scan_worker is None or not self.scan_worker.is_alive()):
                    self.last_scan=now
                    if not self.lobby and self.journal.reason in ("waiting","phase_wait","paused","stale","ocr_error"):
                        self.journal.freeze("scanning")
                        self.status="scanning";self.notify()
                    self.scan_worker=threading.Thread(target=self._scan,args=(self.generation,game,self.settings.language),daemon=True)
                    self.scan_worker.start()
                visible=self.lobby_visible(now)
                batch=self.members.pending(self.presence.visible) if visible and not self.blocked() and mode in ("foreground","background") else {}
                auth_busy=self.auth_worker and self.auth_worker.is_alive()
                if getattr(self,"overlay_managed",False):
                    self._launch_independent(batch,now,auth_busy)
                elif batch and not auth_busy and now>=self.retry_at and (self.network_worker is None or not self.network_worker.is_alive()):
                    self.members.started(batch)
                    self.journal.request_count+=1
                    self.members.apply(self.journal);self.notify()
                    try:
                        resolver=self._selected_resolver()
                        self.network_worker=threading.Thread(target=self._lookup,args=(self.generation,batch,resolver),daemon=True)
                        self.network_worker.start()
                    except AuthRequired:
                        self.status="client_id";self.retry_at=now+30
                        self.members.finished(batch,{n:("error","") for n in batch})
                        self.members.apply(self.journal);self.notify()
                if getattr(self,"overlay_managed",False):
                    pass  # The presentation manager owns all native windows.
                elif self.badges_visible() and foreground:
                    from dbd_tracker.streamer_window import StreamerWindow
                    if self.window is None:self.window=StreamerWindow(self.root)
                    indicators={row.nickname:(row.state,row.channel) for row in self.journal.rows}
                    try:
                        count=self.window.show(game.bbox,self.positions,indicators,self.settings.show_offline,
                                         {r.nickname:r.meetings for r in self.journal.rows},self.settings)
                        failed=getattr(self.window,"last_error",False) is True
                        if self.journal.overlay_error!=failed or count!=self.journal.overlay_count:
                            self.journal.overlay_error=failed;self.journal.overlay_count=count;self.notify()
                    except (OSError,RuntimeError):
                        if not self.journal.overlay_error:
                            self.journal.overlay_error=True;self.journal.overlay_count=0;self.notify()
                else:
                    if self.window:self.window.hide()
                    if self.journal.overlay_count:
                        self.journal.overlay_count=0;self.notify()
            elif self.window:self.window.hide()
        except Exception:
            logging.getLogger("dbd_tracker.runtime").exception("Lobby controller tick failed")
            self.status="ocr_error";self.notify()
        finally:
            self.start()
