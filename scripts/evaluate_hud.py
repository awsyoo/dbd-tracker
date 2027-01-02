"""Offline evaluation of explicitly annotated portrait regions. No uploads."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import sys
import time

from PIL import Image, ImageEnhance

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dbd_tracker.game_state.portraits import TERMINAL
from dbd_tracker.recognition.detectors.portraits import PortraitDetector, STATES


def evaluate(manifest, augmented=True):
    cases=json.loads(manifest.read_text(encoding="utf-8"))
    options=list(product((-4,0,4),(-4,0,4),(.9,1.,1.1),(.65,1.,1.20))) if augmented else [(0,0,1.,1.)]
    detector=PortraitDetector();counts=Counter();confusion=Counter();frames=0;tiles=0
    start=time.perf_counter()
    for case in cases:
        with Image.open(manifest.parent/case["image"]) as source:
            image=source.convert("RGB")
        frames+=1
        for slot in case["slots"]:
            x,y,d=slot["centre"]
            expected=slot["state"]
            if expected not in STATES:raise ValueError(f"Unknown state: {expected}")
            if not (d>=16 and d/2<=x<=image.width-d/2 and d/2<=y<=image.height-d/2):
                raise ValueError("Invalid manually annotated portrait")
            tiles+=1
            for dx,dy,scale,exposure in options:
                cx,cy,d2=x+dx,y+dy,d*scale
                def capture(box):
                    return ImageEnhance.Brightness(image.crop(box)).enhance(exposure)
                r=detector.read_slot(capture,(cx,cy,d2),wide=True)
                threshold=.72 if r.state=="free" else .90 if r.state in TERMINAL else .80
                actual=r.state if r.strength>=threshold else None
                counts[expected]+=1
                confusion[(expected,actual or "unknown")]+=1
    total=sum(counts.values())
    correct=sum(confusion[k,k] for k in counts)
    return {"source_frames":frames,"annotated_portraits":tiles,"augmented":augmented,
            "observations":total,"correct":correct,"accuracy":round(correct/max(total,1),4),
            "seconds":round(time.perf_counter()-start,3),
            "per_state":{k:{"total":n,"correct":confusion[k,k],
                            "predictions":{a:v for (e,a),v in confusion.items() if e==k}} for k,n in sorted(counts.items())}}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path,help="JSON array of image paths and manually annotated centre [x,y,diameter] and state")
    parser.add_argument("--original-only",action="store_true",help="Do not simulate brightness, position and size variations")
    args=parser.parse_args()
    print(json.dumps(evaluate(args.manifest,not args.original_only),ensure_ascii=False,indent=2))
