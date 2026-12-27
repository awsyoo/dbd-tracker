"""Build multi-template perceptual hashes from a local full default icon pack."""
import argparse
import gzip
import io
from pathlib import Path
import sys
import zipfile
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dbd_tracker.tracker import (PERK_NAMES,PERK_SHARED_NAMES,perk_icon_name,perk_model_signature,
                     reference_feature,scoreboard_feature,scoreboard_fixed_feature,perk_detail_feature)

def render_template(image,size,shift=(0,0),brightness=.7,background=(62,39,72)):
    scene=Image.new("RGBA",(52,52),(24,32,36,255))
    ImageDraw.Draw(scene).polygon([(26,1),(51,26),(26,51),(1,26)],fill=(*background,255))
    icon=np.asarray(image.resize((size,size),Image.Resampling.LANCZOS)).copy()
    icon[:,:,:3]=(icon[:,:,:3]*brightness).astype(np.uint8)
    scene.alpha_composite(Image.fromarray(icon),((52-size)//2+shift[0],(52-size)//2+shift[1]))
    return scene

def build(archive,output):
    rows=set()
    def add(mode,labels,feature):
        if feature is not None:
            h=perk_model_signature(feature).tobytes().hex()
            rows.update((mode,role,name,h) for role,name in labels)
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            path=entry.filename.replace("\\","/")
            if not path.lower().endswith(".png") or "perks" not in path.lower().split("/") or entry.file_size>4_000_000:
                continue
            key=perk_icon_name(path)
            if not key:
                continue
            with Image.open(io.BytesIO(z.read(entry))) as src:
                if max(src.size)>2048:
                    continue
                im=src.convert("RGBA")
            labels=[key]
            if key in PERK_SHARED_NAMES:
                labels.append((key[0],PERK_SHARED_NAMES[key]))
            add("shape",labels,reference_feature(im))
            add("detail",labels,perk_detail_feature(reference_feature(im)))
            for size in (38,44,50):
                for shift in ((0,0),(-2,0),(2,0),(0,-2),(0,2)):
                    scene=render_template(im,size,shift)
                    shape=scoreboard_feature(scene)
                    add("shape",labels,shape)
                    add("detail",labels,perk_detail_feature(shape))
                    add("frame",labels,scoreboard_fixed_feature(scene))
    expected={(r,n) for r,names in PERK_NAMES.items() for n in names}
    for mode in ("shape","frame","detail"):
        if {(r,n) for m,r,n,_ in rows if m==mode}!=expected:
            raise ValueError(f"Incomplete {mode} model: original file unchanged")
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    for role in PERK_NAMES:
        data=("# dbd-perk-models-512-v3\n"+"\n".join("\t".join(row) for row in sorted(rows) if row[1]==role)+"\n").encode("utf-8")
        target=output/f"perk-models-{role}.tsv.gz"
        tmp=target.with_suffix(".tmp");tmp.write_bytes(gzip.compress(data,mtime=0));tmp.replace(target)
        print(f"{role}: {len(PERK_NAMES[role])} names; {target.stat().st_size} bytes")
    print(f"{len(expected)} catalog names, {len(rows)} signatures")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    parser.add_argument("--output",type=Path,default=Path(__file__).resolve().parents[1]/"assets")
    args=parser.parse_args()
    build(args.archive,args.output)
