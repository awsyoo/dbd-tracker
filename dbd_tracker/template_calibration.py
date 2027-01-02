"""Approved SVG geometry for the legacy Tk interface.

All placements are explicit and resolution-bound. Lobby nickname rectangles
and HUD objective positions can be edited independently; other SVGs retain
their shared transform.
"""
from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path
from threading import RLock
from xml.etree import ElementTree as ET

from dbd_tracker.calibration import checked_box, size_key

ASSET_DIR = Path(__file__).resolve().parents[1] / "assets" / "calibration"
TEMPLATES = {
    "lobby-killer": ("Лобби убийцы", "Killer lobby"),
    "lobby-survivor": ("Лобби выживших", "Survivor lobby"),
    "scoreboard": ("Итоговая таблица", "Scoreboard"),
    "match-hud": ("HUD матча", "Match HUD"),
    "map-intro": ("Карта в начале матча", "Map intro"),
    "map-tab": ("Карта при Tab", "Map TAB"),
}
HUD_OBJECTIVES = ("hud.exit", "hud.hatch", "hud.generators")
FIXED = {"hud.scores": (1552, 101, 947, 318), "hud.collapse": (442, 23, 1661, 70)}
ALIASES = {"map_intro": "map.intro", "map_tab": "map.tab", "generators": "hud.generators",
           **{f"survivor_{i}":f"hud.portrait.{i}" for i in range(1,5)}}


@dataclass(frozen=True)
class Shape:
    key: str
    kind: str
    coords: tuple

    @property
    def bounds(self):
        x, y, *rest = self.coords
        if self.kind == "rect":
            return x,y,x+rest[0],y+rest[1]
        if self.kind == "circle":
            return x-rest[0],y-rest[0],x+rest[0],y+rest[0]
        return min(self.coords[::2]),min(self.coords[1::2]),max(self.coords[::2]),max(self.coords[1::2])

    def transformed(self, x, y, scale):
        if self.kind == "rect":
            a,b,w,h=self.coords
            coords=(x+a*scale,y+b*scale,w*scale,h*scale)
        elif self.kind == "circle":
            a,b,r=self.coords
            coords=(x+a*scale,y+b*scale,r*scale)
        else:
            coords=tuple(v*scale+(x if i%2==0 else y) for i,v in enumerate(self.coords))
        return Shape(self.key,self.kind,coords)

    def box(self,size):
        l,t,r,b=self.bounds
        return checked_box((math.ceil(l),math.ceil(t),math.floor(r),math.floor(b)),size)

    def crop(self,image):
        box=self.box(image.size)
        crop=image.crop(box)
        if self.kind != "rect":
            from PIL import Image,ImageDraw
            mask=Image.new("L",crop.size)
            draw=ImageDraw.Draw(mask)
            if self.kind=="circle":
                l,t,r,b=self.bounds
                draw.ellipse((l-box[0],t-box[1],r-box[0],b-box[1]),fill=255)
            else:
                draw.polygon([(x-box[0],y-box[1]) for x,y in zip(self.coords[::2],self.coords[1::2])],fill=255)
            crop=Image.composite(crop,Image.new(crop.mode,crop.size),mask)
        return crop


@lru_cache(maxsize=6)
def template(name):
    if name not in TEMPLATES:raise ValueError("Unknown template")
    root=ET.parse(ASSET_DIR/(name+"-v1.svg")).getroot()
    result=[]
    for node in root.iter():
        kind=node.tag.rsplit("}",1)[-1]
        if kind not in ("rect","circle","polygon"):continue
        raw=node.attrib
        key=ALIASES.get(raw["id"],raw["id"])
        if kind=="rect":coords=tuple(float(raw[k]) for k in ("x","y","width","height"))
        elif kind=="circle":coords=tuple(float(raw[k]) for k in ("cx","cy","r"))
        else:coords=tuple(float(s) for s in raw["points"].replace(","," ").split())
        result.append(Shape(key,kind,coords))
    if not result or len({s.key for s in result})!=len(result):raise ValueError("Invalid template")
    return tuple(result)


def bounds(shapes):
    boxes=[s.bounds for s in shapes]
    return min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes)


def placement(name,size,x,y,scale,offsets=None):
    size_key(size)
    if not all(type(v) in (float,int) and math.isfinite(v) for v in (x,y,scale)) or scale<=0:
        raise ValueError("Invalid template transform")
    offsets=offsets or {}
    keys={s.key for s in template(name)} if name.startswith("lobby-") else set(HUD_OBJECTIVES) if name=="match-hud" else set()
    if not isinstance(offsets,dict) or set(offsets)-keys:raise ValueError("Invalid individual placement")
    for delta in offsets.values():
        if not isinstance(delta,(tuple,list)) or len(delta)!=2 or not all(type(v) in (int,float) and math.isfinite(v) for v in delta):
            raise ValueError("Invalid individual offset")
    shapes=tuple(s.transformed(x+offsets.get(s.key,(0,0))[0]*scale,
                               y+offsets.get(s.key,(0,0))[1]*scale,scale) for s in template(name))
    for shape in shapes:
        l,t,r,b=shape.bounds
        if not (0<=l<r<=size[0] and 0<=t<b<=size[1]):raise ValueError("Template outside screenshot")
        shape.box(size)
    if name.startswith("lobby-"):
        _check_lobby_overlap(shapes)
    elif name=="match-hud" and offsets:
        auxiliaries=hud_auxiliary_shapes(shapes,size,offsets,(x,y,scale))
        if not (set(offsets)-{"hud.generators"})<={s.key for s in auxiliaries}:raise ValueError("Objective outside screenshot")
    return shapes


def _check_lobby_overlap(shapes):
    for i,a in enumerate(shapes):
        l,t,r,b=a.bounds
        for other in shapes[i+1:]:
            x1,y1,x2,y2=other.bounds
            if l<x2 and x1<r and t<y2 and y1<b:raise ValueError("Nickname regions overlap")


def lobby_shapes(name,size,rectangles):
    """Validate four absolute client-pixel rectangles, without any scaling."""
    if name not in ("lobby-killer","lobby-survivor"):raise ValueError("Not a lobby template")
    keys=tuple(s.key for s in template(name))
    if not isinstance(rectangles,dict) or set(rectangles)!=set(keys):
        raise ValueError("Four nickname rectangles required")
    result=[]
    for key in keys:
        l,t,r,b=checked_box(rectangles[key],size)
        result.append(Shape(key,"rect",(l,t,r-l,b-t)))
    _check_lobby_overlap(result)
    return tuple(result)


def hud_auxiliary_shapes(shapes,size,offsets=None,transform=(0,0,1.)):
    # Derived nickname region moves/scales with each confirmed portrait.
    scale=transform[2]
    result=[]
    for parent in shapes:
        if parent.key.startswith("hud.portrait."):
            x,y,r=parent.coords;d=2*r
            regions=[Shape(parent.key.replace("portrait","nick"),"rect",(x+d*.60,y-d*.01,d*3.20,d*.35))]
        elif parent.key=="hud.generators":
            # Exit/hatch defaults derive from the original shared SVG anchor,
            # not the independently moved digit rectangle. This keeps all
            # three objective positions independent, with no rounding drift.
            anchor=next(s for s in template("match-hud") if s.key=="hud.generators")
            x,y,w,h=anchor.transformed(*transform).coords
            regions=[Shape("hud.exit","rect",(x+w*.12,y,w*1.44,h)),
                     Shape("hud.hatch","rect",(x+w*1.70,y,w*1.40,h))]
        else:continue
        for region in regions:
            dx,dy=(offsets or {}).get(region.key,(0,0))
            if dx or dy:region=region.transformed(dx*scale,dy*scale,1.)
            l,t,r,b=region.bounds
            if 0<=l<r<=size[0] and 0<=t<b<=size[1]:result.append(region)
    return tuple(result)


def initial_placement(name,size):
    """An unsaved editing proposal, never used by a recognizer."""
    l,t,r,b=bounds(template(name))
    scale=min(1.,size[0]/(r-l)*.9,size[1]/(b-t)*.9)
    if scale==1. and r<=size[0] and b<=size[1] and name!="scoreboard":
        return 0.,0.,1.
    return ((size[0]-(r-l)*scale)/2-l*scale,(size[1]-(b-t)*scale)/2-t*scale,scale)


class TemplateCalibration:
    """The saved template placements are independent of legacy calibration files."""
    svg_templates=True
    def __init__(self,path):
        self.path=Path(path);self._lock=RLock();self.revision=0;self.error=""
        self._placements={}
        if self.path.exists():
            try:
                raw=json.loads(self.path.read_text(encoding="utf-8"))
                if raw["version"]!=1 or not isinstance(raw["templates"],dict):raise ValueError("Invalid file")
                for name,data in raw["templates"].items():
                    size=tuple(data["size"]);x,y,scale=data["transform"]
                    offsets=data.get("offsets",{})
                    independent=data.get("independent",False)
                    if type(independent) is not bool:raise ValueError("Invalid independent flag")
                    shapes=(lobby_shapes(name,size,data["regions"]) if independent
                            else placement(name,size,x,y,scale,offsets))
                    expected={s.key:list(s.box(size)) for s in shapes}
                    # 0.20.0 stored the same transform and the five original HUD
                    # regions. Accept exactly that legacy geometry; the new
                    # attached activity rectangles follow the saved transform.
                    legacy={k:v for k,v in expected.items() if not k.startswith("hud.activity.")}
                    if data["regions"]!=expected and not (name=="match-hud" and data["regions"]==legacy):
                        raise ValueError("Geometry mismatch")
                    self._placements[name]=(size,x,y,scale,shapes,offsets,independent)
            except (ValueError,TypeError,KeyError,AttributeError,IndexError,OSError,OverflowError):
                self._placements={};self.error="Invalid SVG calibration; recalibrate"

    def frozen(self):
        """Immutable placement snapshot for a single retained recognition job."""
        with self._lock:
            clone=object.__new__(TemplateCalibration)
            clone.path=self.path;clone._lock=RLock();clone.revision=self.revision
            clone.error=self.error;clone._placements=dict(self._placements)
            return clone

    def transform(self,name,size):
        with self._lock:
            p=self._placements.get(name)
            return p[1:4] if p and p[0]==size else None

    def offsets(self,name,size):
        with self._lock:
            p=self._placements.get(name)
            return {k:tuple(v) for k,v in p[5].items()} if p and p[0]==size else {}

    def lobby_rectangles(self,name,size):
        with self._lock:
            p=self._placements.get(name)
            return {s.key:s.box(size) for s in p[4]} if name.startswith("lobby-") and p and p[0]==size else {}

    def configured(self,name,size=None):
        with self._lock:
            p=self._placements.get(name)
            return bool(p and (size is None or p[0]==size))

    def ready_size(self,name):
        with self._lock:
            p=self._placements.get(name)
            return p[0] if p else None

    def _save(self,updated):
        from dbd_tracker.map_overlay import atomic_bytes
        raw={"version":1,"templates":{name:{"size":list(p[0]),"transform":list(p[1:4]),
            "regions":{s.key:list(s.box(p[0])) for s in p[4]},"offsets":p[5],
            **({"independent":True} if p[6] else {})} for name,p in updated.items()}}
        self.path.parent.mkdir(parents=True,exist_ok=True)
        atomic_bytes(self.path,json.dumps(raw,ensure_ascii=False,indent=2).encode("utf-8"))
        self._placements=updated;self.revision+=1;self.error=""

    def save_template(self,name,size,x,y,scale,offsets=None):
        size=tuple(size);offsets={k:tuple(v) for k,v in (offsets or {}).items()}
        shapes=placement(name,size,x,y,scale,offsets)
        with self._lock:self._save({**self._placements,name:(size,x,y,scale,shapes,offsets,False)})

    def save_lobby_rectangles(self,name,size,rectangles):
        size=tuple(size)
        shapes=lobby_shapes(name,size,rectangles)
        with self._lock:self._save({**self._placements,name:(size,0,0,1,shapes,{},True)})

    def clear_template(self,name):
        with self._lock:self._save({k:v for k,v in self._placements.items() if k!=name})

    def shape(self,key,size):
        with self._lock:
            for p in self._placements.values():
                if p[0]==size:
                    for shape in (*p[4],*hud_auxiliary_shapes(p[4],size,p[5],p[1:4])):
                        if shape.key==key:return shape
        return None

    def box(self,key,size):
        if key in FIXED:
            # These are the two user-approved *fixed normalized* automatic regions.
            if not self.configured("match-hud",size):return None
            x,y,w,h=FIXED[key];sw,sh=size
            return checked_box((round(x*sw/2560),round(y*sh/1440),
                                round((x+w)*sw/2560),round((y+h)*sh/1440)),size)
        if key=="hud.portraits":
            with self._lock:shapes=[self.shape(f"hud.portrait.{i}",size) for i in range(1,5)]
            if not all(shapes):return None
            l,t,r,b=bounds(shapes)
            return math.ceil(l),math.ceil(t),math.floor(r),math.floor(b)
        shape=self.shape(key,size)
        return shape.box(size) if shape else None

    def boxes(self,keys,size):
        with self._lock:
            result=tuple(self.box(k,size) for k in keys)
            return result if all(result) else None

    def absolute(self,key,rect):
        l,t,r,b=rect;box=self.box(key,(r-l,b-t))
        return (box[0]+l,box[1]+t,box[2]+l,box[3]+t) if box else None

    def expected(self,key,size):return ""

    def crop(self,key,image):
        shape=self.shape(key,image.size)
        if shape is None:raise ValueError("Area not calibrated")
        return shape.crop(image)
