"""Offline recognition of locally supplied gameplay video. No game access.

Usage: python scripts/replay_timeline.py match.mp4 --output diagnostics.json
"""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image
from dbd_tracker.hook_timers import HudProfile, suggested_profile
from dbd_tracker.map_overlay import Ocr
from dbd_tracker.timeline import Recorder
from dbd_tracker.timeline_capture import read_observation, bounded

def replay(video,ocr,profile,step=.5):
    import cv2
    source=cv2.VideoCapture(str(video))
    if not source.isOpened():raise ValueError("Unable to open video")
    fps=source.get(cv2.CAP_PROP_FPS)
    if not 0<fps<=300:source.release();raise ValueError("Video has no usable frame rate")
    stride=max(1,round(fps*step));r=Recorder();frames=[];index=0;chase_history={}
    try:
        while source.grab():
            i=index;index+=1
            if i%stride:continue
            ok,frame=source.retrieve()
            if not ok:break
            im=Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
            rect=(0,0,*im.size);now=i/fps+1
            obs,_,diagnostic=read_observation(now,rect,lambda box:im.crop(bounded(rect,box)),ocr,[profile],
                r.status=="recording",i%(stride*12)==0,True,not r.id,chase_history=chase_history)
            r.observe(obs)
            frames.append({"video_ms":round(i/fps*1000),"observation":asdict(obs),"diagnostics":diagnostic})
            if r.status=="finished":break
        r.finish((index-1)/fps+1)
        return {"source":"offline_video","duration_ms":r.ms(r.last) if r.id else 0,
                "partial":r.partial,"events":[asdict(e) for e in r.events],"frames":frames}
    finally:source.release()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("video",type=Path);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--lang",choices=("en","ru"),default="en");p.add_argument("--models",type=Path,default=Path("data/overlays/models"))
    p.add_argument("--profile",type=Path,help="JSON object with x,y,diameter,pitch")
    p.add_argument("--step",type=float,default=.5)
    a=p.parse_args()
    if not .1<=a.step<=5:p.error("--step must be between 0.1 and 5 seconds")
    profile=HudProfile.load(json.loads(a.profile.read_text())) if a.profile else suggested_profile()
    if profile is None:p.error("Invalid HUD profile")
    data=replay(a.video,Ocr(a.models,a.lang),profile,a.step)
    a.output.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"{len(data['events'])} events; {len(data['frames'])} sampled frames")

if __name__=="__main__":main()
