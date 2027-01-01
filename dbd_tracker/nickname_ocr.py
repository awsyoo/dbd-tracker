"""Small visible nickname crops: preserve spaces and compare scripts locally."""
import hashlib
from pathlib import Path
import os
import re
import tempfile
import threading
import time
import urllib.request

# Official RapidOCR registry, pinned model and digest. No player data is sent.
MODEL_URL="https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv4/rec/cyrillic_PP-OCRv3_rec_mobile.onnx"
MODEL_SHA="1efb65bdc460af1c0e8733d005b20952b17ca5aac10ddb56c968333791c5eaa3"

def ensure_cyrillic_model(folder):
    folder=Path(folder);path=folder/"cyrillic.onnx"
    if path.is_file():return True
    tmp=None
    try:
        folder.mkdir(parents=True,exist_ok=True)
        with urllib.request.urlopen(MODEL_URL,timeout=12) as response, tempfile.NamedTemporaryFile(dir=folder,delete=False) as out:
            tmp=Path(out.name);digest=hashlib.sha256();total=0
            while block:=response.read(65536):
                total+=len(block)
                if total>30*1024*1024:return False
                digest.update(block);out.write(block)
        if digest.hexdigest()!=MODEL_SHA:return False
        import onnxruntime as ort
        opt=ort.SessionOptions();opt.intra_op_num_threads=1;opt.inter_op_num_threads=1
        session=ort.InferenceSession(str(tmp),sess_options=opt,providers=["CPUExecutionProvider"])
        if not session.get_modelmeta().custom_metadata_map.get("character"):return False
        del session
        os.replace(tmp,path);return True
    except Exception:return False
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)

# One background download per model directory, with bounded retries even
# when the first attempt failed or the OCR consumer was recreated.
_model_lock=threading.Lock()
_model_requests={}

def request_cyrillic_model(folder):
    folder=Path(folder).resolve()
    if (folder/"cyrillic.onnx").is_file():return
    with _model_lock:
        now=time.monotonic()
        prior=_model_requests.get(folder)
        if prior and (prior[0].is_alive() or now-prior[1]<60):return
        worker=threading.Thread(target=ensure_cyrillic_model,args=(folder,),daemon=True)
        _model_requests[folder]=(worker,now)
        worker.start()

HOMOGLYPHS=str.maketrans(dict(zip("ABCEHKMOPTXYaceopxykmt","АВСЕНКМОРТХУасеорхукмт")))
def normalize_mixed(name,original):
    # The two OCR models confuse visually identical Latin/Cyrillic forms.
    # Resolve them only inside a predominantly Cyrillic word, not arbitrary
    # Latin nicknames or an English prefix such as Mr.
    def word(m):
        value=m.group()
        cyr=len(re.findall("[А-Яа-яЁё]",value));latin=len(re.findall("[A-Za-z]",value))
        return value.translate(HOMOGLYPHS) if cyr>=3 and cyr>latin else value
    name=re.sub("[A-Za-zА-Яа-яЁё]+",word,name)
    prefix=re.match(r"([A-Za-z]{1,4}[.])",original)
    alternate=re.match(r"([A-Za-zА-Яа-яЁё]{1,5}[.])",name)
    if prefix and alternate and len(re.findall("[A-Za-z]",alternate[1]))>=2:
        if prefix[1][0].casefold()==alternate[1][0].casefold():name=prefix[1]+name[alternate.end():]
    return name

def choose_name(original,confidence,readings):
    """Never transliterate a nickname; use only text seen by a recognizer."""
    best=(original,confidence)
    for name,score in readings:
        if not 2<=len(name)<=64 or score<.67:continue
        cyrillic=len(re.findall("[А-Яа-яЁё]",name))
        distinctive=len(re.findall("[БбГгДдЖжЗзИиЙйЛлПпУуФфЦцЧчШшЩщЪъЫыЬьЭэЮюЯя]",name))
        if cyrillic>=3 and distinctive>=2 and score>=max(.73,best[1]-.14):best=(normalize_mixed(name,original),score)
        elif not re.search("[А-Яа-яЁё]",best[0]) and score>best[1]+.035:best=(name,score)
        elif " " in name and " " not in best[0] and name.replace(" ","").casefold()==best[0].casefold() and score>=best[1]-.12:best=(name,score)
    return best

def read_nickname(image,original,confidence,english,alternate):
    import cv2
    import numpy as np
    from dbd_tracker.ocr_filters import local_text_contrast
    crop=local_text_contrast(image)
    gray=np.asarray(crop)
    arr=cv2.cvtColor(gray,cv2.COLOR_GRAY2BGR)
    # Large enough for small glyphs but no second expensive detector pass.
    arr=cv2.resize(arr,None,fx=3,fy=3,interpolation=cv2.INTER_CUBIC)
    readings=[]
    def read(engine,array):
        try:
            result,_=engine(array,use_det=False,use_cls=False)
            if result:return str(result[0][0]).strip(),float(result[0][1])
        except Exception:pass
        return "",0.
    for engine in (english,alternate):
        if engine is not None:readings.append(read(engine,arr))
    # Restore word boundaries only using visible wide gaps in the text crop.
    ink=(gray<110).sum(axis=0)>=max(1,round(gray.shape[0]*.10))
    runs=np.flatnonzero(np.diff(np.r_[True,ink,True].astype(int)))
    gaps=[(a,b) for a,b in zip(runs[::2],runs[1::2]) if a>1 and b<gray.shape[1]-1 and b-a>=max(3,round(gray.shape[0]*.26))]
    if gaps and len(gaps)<=6:
        cuts=[0]+[3*((a+b)//2) for a,b in gaps]+[arr.shape[1]]
        for engine in (english,alternate):
            if engine is None:continue
            parts=[read(engine,arr[:,a:b]) for a,b in zip(cuts,cuts[1:])]
            if all(t and c>=.68 for t,c in parts):readings.append((" ".join(t for t,c in parts),min(c for t,c in parts)))
    return choose_name(original,confidence,readings)
