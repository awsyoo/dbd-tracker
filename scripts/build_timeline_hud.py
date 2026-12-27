"""Build numerical HUD examples from manually labeled, authorized screenshots.
JSON list: [{"image":"frame.png","slot":1,"state":"hooked","profile":{...}}].
No screenshots or icon bitmaps are written into the repository.
"""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image
from dbd_tracker.hook_timers import HudProfile, STATES, core_box, descriptor, suggested_profile
from dbd_tracker.timeline_hud import ACTIVITY_TYPES,activity_shape

def build(manifest,output):
    data=json.loads(output.read_text(encoding="utf-8")) if output.exists() else {"version":1,"references":{}}
    if data["version"]!=1:raise ValueError("Unsupported reference version")
    for item in json.loads(manifest.read_text(encoding="utf-8")):
        label=item["state"];slot=item.get("slot")
        allowed=set(STATES)|{"objective_icon_"+v for v in ("exit","generator","hatch")}|{"counter_"+str(i) for i in range(1,6)}|{"activity_symbol_"+v for v in ACTIVITY_TYPES}
        if label not in allowed:raise ValueError("Invalid label")
        with Image.open(manifest.parent/item["image"]) as image:
            if "box" in item:
                box=tuple(item["box"])
                if len(box)!=4 or not 0<=box[0]<box[2]<=image.width or not 0<=box[1]<box[3]<=image.height:raise ValueError("Invalid box")
            else:
                if label not in STATES or slot not in range(1,5):raise ValueError("Specify a box for a non-state glyph")
                profile=HudProfile.load(item["profile"]) if "profile" in item else suggested_profile()
                if profile is None:raise ValueError("Invalid HUD profile")
                box=core_box(profile.centres((0,0,*image.size))[slot-1])
            crop=image.crop(box)
            v=activity_shape(crop) if label.startswith("activity_symbol_") else descriptor(crop)
        if v is None:raise ValueError("No usable icon")
        rows=data["references"].setdefault(label,[])
        vector=[round(float(x),5) for x in v]
        if vector not in rows:rows.append(vector)
    output.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    return {label:len(rows) for label,rows in data["references"].items()}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("manifest",type=Path)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    print(build(a.manifest,a.output))

if __name__=="__main__":main()
