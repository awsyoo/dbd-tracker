"""Conservative scoreboard-only outcome classification. Local labelled examples stay local."""
import json
from pathlib import Path
import numpy as np
from PIL import Image

LABELS=("escaped","dead","sacrificed","left")

def descriptor(image, relative=None):
    a=np.asarray(image.convert("RGB"),dtype=np.float32)
    gray=a.mean(2)
    if relative is None:
        mask=(gray>=145)&((a.max(2)-a.min(2))<75)
    else:
        # Local contrast rather than a fixed white level, for dimmed rows.
        baseline,peak=np.percentile(gray,(50,97))
        if peak-baseline<12:return None
        neutral=(a.max(2)-a.min(2))<max(15,(peak-baseline)*.65)
        mask=(gray>=baseline+relative*(peak-baseline))&neutral
        if not .025<=mask.mean()<=.40:return None
    ys,xs=np.where(mask)
    if len(xs)<35: return None
    x0,x1=int(np.percentile(xs,2)),int(np.percentile(xs,98))+1
    y0,y1=int(np.percentile(ys,2)),int(np.percentile(ys,98))+1
    if x1-x0<8 or y1-y0<12: return None
    img=Image.fromarray((mask[y0:y1,x0:x1]*255).astype("uint8"))
    small=np.asarray(img.resize((6,6),Image.Resampling.BOX),dtype=float)/255
    return np.r_[small.flatten(),(x1-x0)/(y1-y0)*.7]


class OutcomeClassifier:
    def __init__(self,builtin,path=None):
        self.path=Path(path) if path is not None else None
        self.builtin=self._validated(builtin)
        self.local={}
        if self.path is not None and self.path.is_file():
            try:
                if self.path.stat().st_size<=512_000:
                    self.local=self._validated(json.loads(self.path.read_text(encoding="utf-8")))
            except (OSError,ValueError,TypeError):pass

    @staticmethod
    def _validated(data):
        result={}
        if not isinstance(data,dict):return result
        for label in LABELS:
            rows=data.get(label,[])
            if not isinstance(rows,(list,tuple)):continue
            for raw in rows[:32]:
                try:
                    v=np.asarray(raw,dtype=float)
                    if v.shape==(37,) and np.isfinite(v).all() and np.all(v>=0) and np.all(v<=3) and np.linalg.norm(v)>.1:
                        result.setdefault(label,[]).append(v)
                except (TypeError,ValueError):pass
        return result

    def _classify(self,feature):
        if feature is None:return "unknown"
        scores=[]
        for label in LABELS:
            vectors=self.local.get(label,[])+self.builtin.get(label,[])
            if vectors:scores.append((min(float(np.linalg.norm(feature-v)) for v in vectors),label))
        scores.sort()
        # A single label is insufficient evidence to distinguish other outcomes.
        if len(scores)<2:return "unknown"
        if scores[0][0]<=1.10 and scores[1][0]-scores[0][0]>=.35:return scores[0][1]
        return "unknown"

    def detect(self,image,features=descriptor):
        result=self._classify(features(image))
        if result!="unknown":return result
        votes=[self._classify(features(image,t)) for t in (.50,.60)]
        if votes[0]==votes[1]:return votes[0]
        if votes[0]=="unknown" and votes[1]!="unknown" and self._classify(features(image,.65))==votes[1]:return votes[1]
        return "unknown"

    def import_directory(self,folder):
        """Expected four labelled subdirectories containing only cropped outcome icons."""
        folder=Path(folder)
        if not folder.is_dir() or self.path is None:raise ValueError("Expected local outcome sample directory and writable reference path")
        added=0
        for label in LABELS:
            for file in sorted((folder/label).glob("*.png"))[:128]:
                try:
                    if file.stat().st_size>1_000_000:continue
                    with Image.open(file) as im:
                        if not 16<=im.width<=256 or not 16<=im.height<=256:continue
                        v=descriptor(im)
                    if v is None:continue
                    rows=self.local.setdefault(label,[])
                    if any(np.linalg.norm(v-prior)<.035 for prior in rows):continue
                    if len(rows)>=32:rows.pop(0)
                    rows.append(v);added+=1
                except (OSError,ValueError):continue
        if added:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.path.with_suffix(".tmp")
            temp.write_text(json.dumps({k:[v.tolist() for v in vs] for k,vs in self.local.items()},separators=(",",":")),encoding="utf-8")
            temp.replace(self.path)
        return added
