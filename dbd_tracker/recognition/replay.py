"""Local replay of labelled, timestamped frames or video. Reports contain aggregate metrics only."""
import argparse
from collections import Counter,defaultdict
import json
from math import isfinite
from pathlib import Path
import time

from PIL import Image
from dbd_tracker.game_state.observations import FrameStamp,FrameTime
from dbd_tracker.game_state.portraits import PortraitValidator
from dbd_tracker.recognition.detectors.portraits import PortraitDetector
from dbd_tracker.recognition.detectors.maps import MapBannerDetector
from dbd_tracker.recognition.detectors.scoreboard import ScoreboardDetector
from dbd_tracker.recognition.metrics import Evaluation,latency_summary

FIELDS=("portraits","scoreboard","map_id","outcomes","perks")


def _local(root,value):
    if not isinstance(value,str) or not value:raise ValueError("Expected relative sample path")
    path=Path(value)
    if path.is_absolute():raise ValueError("Sample paths must be relative to dataset")
    path=(root/path).resolve()
    if not path.is_relative_to(root):raise ValueError("Sample path leaves dataset")
    return path


def load_manifest(path):
    path=Path(path).resolve();root=path.parent
    data=json.loads(path.read_text(encoding="utf-8-sig"))
    matches=data.get("matches")
    if not isinstance(matches,list):raise ValueError("Expected matches array")
    ids=set();sources={}
    for match in matches:
        ident=match.get("id");split=match.get("split")
        if not isinstance(ident,str) or not ident or ident in ids or split not in ("tuning","validation"):
            raise ValueError("Each match needs a unique ID and one split")
        ids.add(ident)
        video=_local(root,match["video"]) if "video" in match else None
        match["_video"]=video
        frames=match.get("frames")
        if not isinstance(frames,list):raise ValueError("Expected frames array")
        prior=-1
        for frame in frames:
            at=frame.get("at_ms");delay=frame.get("delay_ms",0)
            if not isinstance(at,(int,float)) or not isfinite(at) or at<=prior or at<0:raise ValueError("Frame times must strictly increase")
            if not isinstance(delay,(int,float)) or not isfinite(delay) or delay<0:raise ValueError("Invalid delay")
            prior=at
            image=_local(root,frame["image"]) if "image" in frame else None
            frame["_image"]=image
            if not frame.get("missing") and image is None and video is None:raise ValueError("Missing frame source")
            for source in (image,video):
                if source is not None:
                    if source in sources and sources[source]!=split:raise ValueError("Source shared across tuning and validation")
                    sources[source]=split
            expected=frame.get("expected",{})
            if not isinstance(expected,dict):raise ValueError("Expected label mapping")
            for field in ("portraits","outcomes"):
                if field in expected and (not isinstance(expected[field],list) or len(expected[field])!=4):raise ValueError("Expected four slot labels")
            if "perks" in expected and (not isinstance(expected["perks"],list) or len(expected["perks"])!=5 or any(not isinstance(row,list) or len(row)!=4 for row in expected["perks"])):raise ValueError("Expected five rows of four perks")
            if any(not isinstance(slot,int) or not 0<=slot<4 for slot in expected.get("unhooks",[])):raise ValueError("Unhook slot must be in 0..3")
    return matches


def _crop(image,box):
    if len(box)!=4 or not all(isinstance(v,(int,float)) and isfinite(v) and 0<=v<=1 for v in box) or not (box[0]<box[2] and box[1]<box[3]):
        raise ValueError("Expected normalized crop (left, top, right, bottom)")
    return image.crop(tuple(round(a*b) for a,b in zip(box,(*image.size,*image.size))))


class ReplayDetectors:
    """Same classifiers and validator as production; never call overlays or storage."""
    def __init__(self,language="en",models=None):
        self.language=language;self.models=models;self._ocr=None;self._refs=None
        self.portrait_detector=PortraitDetector();self.scoreboard_detector=ScoreboardDetector();self.map_detector=MapBannerDetector()

    def _read(self,image):
        if self._ocr is None:
            from dbd_tracker.map_overlay import Ocr
            from dbd_tracker.tracker import DATA
            self._ocr=Ocr(self.models or DATA/"overlays"/"models",self.language)
        return self._ocr.read(image)

    def portraits(self,image,sample):
        boxes=sample.get("portrait_boxes")
        if not boxes or len(boxes)!=4:raise ValueError("Labelled portrait frames need four normalized portrait_boxes")
        return tuple(self.portrait_detector.read(_crop(image,box)) for box in boxes)

    def scoreboard(self,image,sample):
        from dbd_tracker.game_state.observations import FrameStamp
        from dbd_tracker.auto_record import scoreboard_heading
        evidence=self.scoreboard_detector.inspect(image,FrameTime(FrameStamp(str(sample["at_ms"]),sample["_epoch"],sample["_sequence"],sample["at_ms"]/1000)))
        if not evidence.candidate:return False
        return evidence.accepts(scoreboard_heading(image,self._read,wide=not evidence.strong,fast=evidence.strong))

    def map(self,image,sample):
        box=sample.get("map_box")
        if box is None:raise ValueError("Labelled map frame needs normalized map_box")
        value,verified=self.map_detector.read(self._read,_crop(image,box),self.language)
        return value if verified else None

    @staticmethod
    def _normalized(image):
        from dbd_tracker.scoreboard_layout import height_normalized,locate
        from dbd_tracker.recognition.detectors.scoreboard import reader_layout
        source=height_normalized(image)
        return reader_layout(source,locate(source)).normalize(source)

    def outcomes(self,image,sample):
        from dbd_tracker.tracker import detect_outcome
        image=self._normalized(image)
        return [detect_outcome(image.crop((220,278+i*116,260,321+i*116))) for i in range(4)]

    def perks(self,image,sample):
        from dbd_tracker.tracker import PerkReferences,perk_crops
        from dbd_tracker.scoreboard_layout import non_perk_shape
        if self._refs is None:self._refs=PerkReferences()
        image=self._normalized(image)
        return [[None if non_perk_shape(c) else self._refs.suggest(c,"killer" if i==4 else "survivor")[0] for c in perk_crops(image,i+1)] for i in range(5)]


def _frames(match):
    video=None
    try:
        if match["_video"] is not None:
            import cv2
            video=cv2.VideoCapture(str(match["_video"]))
            if not video.isOpened():raise ValueError("Could not open local video")
        for sample in match["frames"]:
            if sample.get("missing"):yield sample,None;continue
            if sample["_image"] is not None:
                with Image.open(sample["_image"]) as image:yield sample,image.convert("RGB")
            else:
                video.set(cv2.CAP_PROP_POS_MSEC,sample["at_ms"])
                ok,raw=video.read()
                yield sample,Image.fromarray(cv2.cvtColor(raw,cv2.COLOR_BGR2RGB)) if ok else None
    finally:
        if video is not None:video.release()


def evaluate(matches,*,split,detectors=None):
    if split not in ("tuning","validation"):raise ValueError("Select tuning or validation split")
    detectors=detectors or ReplayDetectors()
    classifications=defaultdict(Evaluation);times=defaultdict(list);counts=Counter()
    expected_events=[];detected_events=[];board_expected=0;board_delays=[]
    for epoch,match in enumerate(matches,1):
        if match["split"]!=split:continue
        counts["matches"]+=1;validator=PortraitValidator();board_active=False;board_onset=None
        events_labelled=any("unhooks" in frame.get("expected",{}) for frame in match["frames"])
        for sequence,(sample,image) in enumerate(_frames(match),1):
            counts["total"]+=1;sample=dict(sample,_epoch=epoch,_sequence=sequence)
            expected=sample.get("expected",{});at=sample["at_ms"];delay=sample.get("delay_ms",0)
            expected_events.extend((epoch,slot,at) for slot in expected.get("unhooks",[]))
            missing=image is None
            expired=not missing and delay>500
            if missing:counts["missing"]+=1
            if expired:counts["expired"]+=1
            if missing or expired:validator.interrupt()

            def run(name,operation):
                start=time.perf_counter()
                try:return operation()
                finally:times[name].append((time.perf_counter()-start)*1000)

            def record(name,expected_value,actual):
                classifications[name].observe(expected_value,actual)

            if "portraits" in expected:
                readings=() if missing or expired else run("portraits",lambda:detectors.portraits(image,sample))
                for i,label in enumerate(expected["portraits"]):
                    record("portraits",label,readings[i].state if readings else None)
                if readings:
                    stamp=FrameStamp(f"{epoch}:{sequence}",epoch,sequence,at/1000)
                    layout=tuple(tuple(b) for b in sample.get("portrait_boxes",()))
                    confirmed=validator.observe(str(epoch),stamp,layout,readings)
                    if confirmed:
                        for event in confirmed.transitions:
                            if events_labelled and event.kind=="unhook":detected_events.append((epoch,event.slot,at+delay+times["portraits"][-1]))
            for name,method in (("scoreboard","scoreboard"),("map_id","map"),("outcomes","outcomes"),("perks","perks")):
                if name not in expected:continue
                # Retained final screens do not expire with delayed live OCR.
                unavailable=missing or (expired and name in ("map_id",))
                actual=None if unavailable else run(name,lambda: getattr(detectors,method)(image,sample))
                wanted=expected[name]
                if name=="scoreboard":
                    if wanted is True and not board_active:
                        board_active=True;board_onset=at;board_expected+=1
                    elif wanted is False:
                        board_active=False;board_onset=None
                    if wanted is True and actual is True and board_onset is not None:
                        elapsed=at-board_onset+delay+times[name][-1]
                        board_delays.append(elapsed);board_onset=None
                if name=="outcomes":
                    for i,value in enumerate(wanted):record(name,value,actual[i] if actual else None)
                elif name=="perks":
                    for i,row in enumerate(wanted):
                        for j,value in enumerate(row):record(name,value,actual[i][j] if actual else None)
                else:record(name,wanted,actual)
    unmatched=list(expected_events);delays=[]
    for match,slot,at in detected_events:
        choices=[(abs(at-t),i,t) for i,(m,s,t) in enumerate(unmatched) if m==match and s==slot and -100<=at-t<=500]
        if choices:
            _,index,start=min(choices);unmatched.pop(index);delays.append(max(0,at-start))
    matched=len(delays)
    return {"split":split,"frames":{k:counts[k] for k in ("matches","total","missing","expired")},
            "classification":{key:value.report() for key,value in classifications.items()},
            "latency_ms":{key:latency_summary(value) for key,value in times.items()},
            "scoreboard_episodes":{"expected":board_expected,"detected":len(board_delays),
                "within_1000_ms":sum(v<=1000 for v in board_delays),"delay_ms":latency_summary(board_delays)},
            "unhooks":{"expected":len(expected_events),"detected":len(detected_events),"matched":matched,
                       "precision":matched/len(detected_events) if detected_events else None,
                       "recall":matched/len(expected_events) if expected_events else None,"delay_ms":latency_summary(delays)}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path);parser.add_argument("--split",choices=("tuning","validation"),required=True)
    parser.add_argument("--lang",choices=("ru","en"),default="en");parser.add_argument("--models",type=Path)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    report=evaluate(load_manifest(args.manifest),split=args.split,detectors=ReplayDetectors(args.lang,args.models))
    content=json.dumps(report,ensure_ascii=False,indent=2)
    if args.output:args.output.write_text(content,encoding="utf-8")
    print(content)


if __name__=="__main__":main()
