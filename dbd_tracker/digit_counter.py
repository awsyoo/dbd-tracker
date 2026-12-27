"""Specialized 1–5 HUD digit classifier; uncertain input falls back to OCR."""
from functools import lru_cache
from pathlib import Path
import json
import numpy as np
from PIL import Image,ImageFilter

W,H=28,40


def feature(im):
    gray=im.convert("L").resize((W,H),Image.Resampling.BILINEAR)
    a=np.asarray(gray,dtype=np.float32)
    blur=np.asarray(gray.filter(ImageFilter.GaussianBlur(2.0)),dtype=np.float32)
    # Local contrast, both bright stroke and dark outline; suppress scenery.
    q=a-blur
    q[[0,-1],:]=0;q[:,[0,-1]]=0
    return q.ravel(),float(np.linalg.norm(q))


@lru_cache(maxsize=1)
def templates():
    data=json.loads((Path(__file__).resolve().parents[1]/"assets"/"counter-digit-templates.json").read_text(encoding="utf-8"))
    rows={digit:[] for digit in range(1,6)}
    for item in data["glyphs"]:
        im=Image.frombytes("L",tuple(item["size"]),bytes.fromhex(item["pixels"]))
        for height in (23,26,29):
            for width in (max(4,round(im.width*height/im.height)),max(4,round(im.width*height/im.height*.85))):
                glyph=im.resize((width,height),Image.Resampling.LANCZOS)
                for dx in (-5,-2,1,4,7):
                    for dy in (-1,2,5,8):
                        a=Image.new("L",(W,H));a.paste(glyph,((W-width)//2+dx,(H-height)//2+dy))
                        q,n=feature(a)
                        if n>0:rows[item["digit"]].append(q/n)
    return {digit:np.asarray(v,dtype=np.float32) for digit,v in rows.items()}


def rank(image):
    vector,n=feature(image)
    if n<8:return []
    try:bank=templates()
    except (OSError,ValueError,KeyError,TypeError):return []
    return sorted(((float(np.max(np.einsum("ij,j->i",rows,vector/n,optimize=False))),digit)
                   for digit,rows in bank.items() if len(rows)),reverse=True)


def accepted(ranks):
    if len(ranks)<2:return None
    score,digit=ranks[0];margin=score-ranks[1][0]
    threshold,delta=(.72,.12) if digit==2 else (.49,.12) if digit==4 else (.55,.05)
    return digit if score>=threshold and margin>=delta else None

def recognize_counter(image):
    """Return 1–5 only for a sufficiently distinctive isolated numeral.

    Digit 2 has no real reference clip yet; require an especially large
    margin on synthetic templates, otherwise invoke the normal OCR fallback.
    """
    return accepted(rank(image))

def recognize_counter_alternate(primary,alternate):
    first=rank(primary)
    if not first:return None
    second=accepted(rank(alternate))
    # A tighter crop may recover low contrast, but must agree on identity.
    return second if second==first[0][1] else None


def counter_box(x,y,d,role):
    """Same aligned numeral ROI for the fast classifier and OCR."""
    offset=(.82 if role=="killer" else -.20)+.08
    return (x+d*(offset-.27),y+d*.83,x+d*(offset+.27),y+d*1.67)


def recognize_counter_robust(image):
    primary=rank(image)
    result=accepted(primary)
    if result is not None or not primary:return result
    # White/grey HUD lettering survives minimum-channel filtering better
    # than coloured scenery. Never choose a different digit on this retry.
    neutral=Image.fromarray(np.asarray(image.convert("RGB")).min(axis=2))
    second=accepted(rank(neutral))
    return second if second==primary[0][1] else None


def recognize_counter_resampled(primary,alternate):
    """An unresolved rounded crop may agree with an interpolated crop."""
    first=rank(primary)
    if not first:return None
    second=recognize_counter_robust(alternate)
    return second if second==first[0][1] else None
