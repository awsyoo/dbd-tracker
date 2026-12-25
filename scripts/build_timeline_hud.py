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
from hook_timers import HudProfile, STATES, core_box, descriptor, suggested_profile

def build(manifest,output):
    data=json.loads(output.read_text(encoding="utf-8")) if output.exists() else {"version":1,"references":{}}
    if data["version"]!=1:raise ValueError("Unsupported reference version")
    for item in json.loads(manifest.read_text(encoding="utf-8")):
        label=item["state"];slot=item["slot"]
        if label not in STATES or not 1<=slot<=4:raise ValueError("Invalid label or slot")
        profile=HudProfile.load(item["profile"]) if "profile" in item else suggested_profile()
        if profile is None:raise ValueError("Invalid HUD profile")
        with Image.open(manifest.parent/item["image"]) as image:
            v=descriptor(image.crop(core_box(profile.centres((0,0,*image.size))[slot-1])))
        if v is None:raise ValueError("No usable icon")
        rows=data["references"].setdefault(label,[])
        vector=v.round(5).tolist()
        if vector not in rows:rows.append(vector)
    output.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    return {label:len(rows) for label,rows in data["references"].items()}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("manifest",type=Path)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    print(build(a.manifest,a.output))

if __name__=="__main__":main()
