"""Locate the five-row scoreboard from visible repeated perk diamonds.

Coordinates are mapped to a reference canvas, not stretched by monitor aspect
ratio. The fixed-layout fallback remains available for standard screens whose
perks are missing or use an unfamiliar icon pack.
"""
from dataclasses import dataclass
import numpy as np
from PIL import Image

REFERENCE_SIZE=(2048,1148)
FIRST=(242,354)
PITCH_X=172/3
PITCH_Y=116


@dataclass(frozen=True)
class ScoreboardLayout:
    scale: float=1.
    x: float=0.
    y: float=0.
    verified: bool=False

    def normalize(self,image):
        if self.scale==1. and self.x==0 and self.y==0:
            if image.size==REFERENCE_SIZE:return image
            return image.crop((0,0,*REFERENCE_SIZE))
        return image.transform(REFERENCE_SIZE,Image.Transform.AFFINE,
                               (self.scale,0,self.x,0,self.scale,self.y),
                               Image.Resampling.BICUBIC)


def height_normalized(image):
    """Remove genuinely black letterbox bars, then preserve physical aspect."""
    im=image.convert("RGB")
    w,h=im.size
    if min(w,h)<240 or not 1.2<=w/h<=4:
        raise ValueError("Неподдерживаемый размер игрового окна.")
    small=np.asarray(im.resize((160,90),Image.Resampling.BOX))
    # A bar must be consistently nearly black; avoid cropping dark gameplay.
    row=(small.max(2)<=5).mean(1)>=.99
    col=(small.max(2)<=5).mean(0)>=.99
    def border(flags):
        if flags.all():return (0,0)
        a=int(np.argmax(~flags));b=int(np.argmax(~flags[::-1]))
        if min(a,b)<2 or abs(a-b)>3 or a+b>len(flags)*.40:return (0,0)
        return a,b
    top,bottom=border(row);left,right=border(col)
    if top or left:
        box=(round(left*w/160),round(top*h/90),w-round(right*w/160),h-round(bottom*h/90))
        im=im.crop(box);w,h=im.size
    size=(round(w*1148/h),1148)
    return im if im.size==size else im.resize(size,Image.Resampling.LANCZOS)


def _colour(im,div,lower_tiers=False):
    arr=np.asarray(im.resize((round(im.width/div),round(im.height/div)),Image.Resampling.BOX),dtype=np.float32)
    r,g,b=arr.transpose(2,0,1)
    # Purple dominates normal high-level perks. Lower tiers are supporting
    # evidence, downweighted because green/yellow scenery is more common.
    purple=np.minimum(r-g,b-g)
    green=(g-np.maximum(r,b))*.65
    yellow=np.minimum(r-b,g-b)*.42
    weight=np.maximum(0,np.maximum(purple,np.maximum(green,yellow)) if lower_tiers else purple)
    peak=float(np.percentile(arr.max(2),99.5))
    if 15<=peak<110:weight*=min(4.,200/peak)
    return weight


def _response(colour,radius):
    """Diamond interior chroma minus its outside corners, vectorized."""
    radius=max(3.,radius)
    pad=int(np.ceil(radius*1.25))+1
    a=np.pad(colour,pad,mode="constant")
    h,w=colour.shape
    def shifted(x,y):
        x=round(x*radius);y=round(y*radius)
        return a[pad+y:pad+y+h,pad+x:pad+x+w]
    inside=sum(shifted(x,y) for x,y in ((0,0),(.45,0),(-.45,0),(0,.45),(0,-.45),
                                     (.36,.36),(.36,-.36),(-.36,.36),(-.36,-.36)))/9
    outside=sum(shifted(x,y) for x,y in ((.68,.68),(.68,-.68),(-.68,.68),(-.68,-.68)))/4
    return np.maximum(0,inside-outside)


def _search(colour,div,scales,bounds=None):
    h,w=colour.shape
    best=None
    for scale in scales:
        step_x=PITCH_X*scale/div;step_y=PITCH_Y*scale/div
        # Anchor to the first perk in the top row, allowing translated and
        # resized panels. All twenty expected positions must fit on screen.
        xa=max(0,round(100/div));xb=min(w-round(3*step_x)-4,round(w*.68))
        ya=round(170/div);yb=min(h-round(4*step_y)-4,round(690/div))
        if bounds:
            cx,cy,delta=bounds
            xa=max(xa,round((cx-delta)/div));xb=min(xb,round((cx+delta)/div)+1)
            ya=max(ya,round((cy-delta)/div));yb=min(yb,round((cy+delta)/div)+1)
        if xa>=xb or ya>=yb:continue
        resp=_response(colour,24*scale/div)
        total=np.zeros((yb-ya,xb-xa),dtype=np.float32)
        support=np.zeros_like(total);rows=np.zeros_like(total)
        previous=np.zeros_like(total);previous_count=np.zeros_like(total)
        pad=round(step_x)
        padded=np.pad(resp,((0,0),(2*pad,0)))
        for i in range(5):
            dy=round(i*step_y);count=np.zeros_like(total)
            for j in range(4):
                dx=round(j*step_x)
                v=resp[ya+dy:yb+dy,xa+dx:xb+dx]
                total+=np.minimum(v,100)
                count+=(v>=3.)
            support+=count
            rows+=(count>=2)
            preceding=padded[ya+dy:yb+dy,xa+pad:xb+pad]
            earlier=padded[ya+dy:yb+dy,xa:xb]
            previous+=np.minimum(preceding,100)+.65*np.minimum(earlier,100)
            previous_count+=(preceding>=3.)|(earlier>=3.)
        # Genuine repeated layout, not a single colourful banner or row.
        score=(total/20)*(.5+.5*support/20)
        # A fifth apparent perk to the left indicates a one-column shift.
        # Prestige is farther left, while real perks repeat in every row.
        score-=np.where(previous_count>=3,previous/5*.95,0)
        score[(rows<4)|(support<11)]=-1.
        if not bounds:
            # Weak prior, never enough to defeat a convincing translated grid.
            score-=abs(scale-1)*.15
        k=np.unravel_index(score.argmax(),score.shape)
        value=float(score[k])
        candidate=(value,scale,(xa+k[1])*div,(ya+k[0])*div,int(support[k]),int(rows[k]))
        if best is None or candidate[0]>best[0]:best=candidate
    return best


def standard_row_structure(image):
    """Verify the standard panel by its long, regularly spaced dividers.

    Player banners, portraits and perk colours can change independently of
    this geometry. Test several disjoint horizontal segments so a short
    decorative edge cannot substitute for a scoreboard row boundary.
    """
    if abs(image.width-REFERENCE_SIZE[0])>45:return False
    gray=np.asarray(image.convert("L"),dtype=np.float32)
    # The top of each row is about 24px above the identity baseline.
    offsets=[]
    for i in range(6):
        expected=274+i*PITCH_Y
        best=None
        for y in range(round(expected)-11,round(expected)+12):
            if not 6<=y<gray.shape[0]-6:continue
            band=gray[y-1:y+2,80:1064].min(0)
            upper=gray[y-6:y-3,80:1064].mean(0)
            lower=gray[y+4:y+7,80:1064].mean(0)
            contrast=(upper+lower)*.5-band
            segments=np.array_split(contrast,8)
            votes=sum(float(np.mean(s>=5))>=.40 and float(np.median(s))>=3 for s in segments)
            strength=float(np.clip(contrast,0,35).mean())
            rank=(votes,strength)
            if best is None or rank>best[0]:best=(rank,y-expected)
        if best and best[0][0]>=5 and best[0][1]>=4:offsets.append(best[1])
    if len(offsets)<4:return False
    med=float(np.median(offsets))
    return sum(abs(v-med)<=7 for v in offsets)>=4


def locate(image):
    """Return reference transform and explicit evidence status."""
    # A conventional scoreboard with custom banners and hidden killer perks
    # has stronger geometric evidence than the coloured-perk search.
    if standard_row_structure(image):return ScoreboardLayout(verified=True)
    # Search once per saved scoreboard, not continuously during gameplay.
    scales=np.arange(.58,1.321,.025)
    lower_tiers=False
    coarse=_search(_colour(image,4),4,scales)
    if coarse is None or coarse[0]<3.0:
        lower_tiers=True
        coarse=_search(_colour(image,4,True),4,scales)
    if coarse is None or coarse[0]<3.0:return ScoreboardLayout()
    _,scale,x,y,_,_=coarse
    fine=_search(_colour(image,2,lower_tiers),2,np.arange(max(.55,scale-.04),min(1.36,scale+.041),.006),(x,y,12))
    if fine is None or fine[0]<3.:return ScoreboardLayout()
    _,scale,x,y,_,_=fine
    dx=x-FIRST[0]*scale;dy=y-FIRST[1]*scale
    # Default screenshots already have five row-level micro-alignments;
    # preserve their pixels rather than resampling for negligible offsets.
    if abs(scale-1)<=.022 and abs(dx)<=12 and abs(dy)<=14 and abs(image.width-2048)<=12:
        return ScoreboardLayout(verified=True)
    # The entire text/score region must fit; do not extrapolate offscreen.
    if dx+180*scale<0 or dx+900*scale>image.width or dy+270*scale<0 or dy+860*scale>image.height:
        return ScoreboardLayout()
    return ScoreboardLayout(float(scale),float(dx),float(dy),True)


def non_perk_shape(image):
    """Reject strong square/hexagonal coloured frames before glyph matching.

    Dim or neutral perk frames stay eligible; only structural counter-evidence
    is a rejection. Coordinates are relative to a normalized 52px slot.
    """
    a=np.asarray(image.convert("RGB").resize((52,52)),dtype=np.float32)
    r,g,b=a.transpose(2,0,1)
    yy,xx=np.indices((52,52));x=np.abs(xx-25.5);y=np.abs(yy-25.5)
    # Chroma of yellow/green/purple frames, not white foreground glyphs.
    chroma=np.maximum.reduce([np.minimum(r-g,b-g),np.minimum(r-b,g-b),g-np.maximum(r,b)])
    core=(x+y>=10)&(x+y<=20)
    corners=(x>=9)&(y>=9)&(x+y>=25)&(x+y<=32)
    # Square/hexagon has substantial colour outside the diamond in several
    # quadrants. One stray coloured scenery patch is insufficient.
    c=float(np.percentile(chroma[core],65))
    if c<4:return False
    count=0
    for qx,qy in ((1,1),(1,-1),(-1,1),(-1,-1)):
        region=corners&((xx-25.5)*qx>0)&((yy-25.5)*qy>0)
        if (chroma[region]>=max(4,c*.55)).mean()>=.43:count+=1
    if count>=3:return True
    # Rescaled crops from a misaligned row can contain a smaller hexagon
    # entirely inside the fixed sampling ring. Inspect the dominant frame's
    # contour, scale independently of its absolute size.
    import cv2
    mask=np.uint8(chroma>=max(4,c*.45))*255
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    # Yellow/green frames may be perks, but only if they have diamond geometry.
    colored=np.maximum(np.minimum(r-b,g-b),g-np.maximum(r,b))
    nongold=np.minimum(r-g,b-g)
    lower=float(np.percentile(colored[core],65))>max(10,float(np.percentile(nongold[core],65))*1.35)
    for contour in contours:
        bx,by,w,h=cv2.boundingRect(contour)
        if not (bx<=26<=bx+w and by<=26<=by+h and min(w,h)>=16):continue
        fill=cv2.contourArea(contour)/(w*h)
        hull=cv2.contourArea(cv2.convexHull(contour))/(w*h)
        if (lower and fill>=.58 and hull>=.69) or (fill>=.76 and hull>=.84):return True
    return False
