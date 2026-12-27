"""Build small numeric glyph templates from local, licensed sans-serif fonts.

Usage: python scripts/build_counter_templates.py font1.ttf font2.ttf
No font files, screenshots or game assets are bundled.
"""
import argparse
import json
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont

def build(fonts):
    glyphs=[]
    for path in fonts:
        font=ImageFont.truetype(str(path),64)
        for digit in range(1,6):
            im=Image.new("L",(100,100))
            ImageDraw.Draw(im).text((5,0),str(digit),font=font,fill=255)
            im=im.crop(im.getbbox())
            glyphs.append({"digit":digit,"size":list(im.size),"pixels":im.tobytes().hex()})
    return {"version":1,"glyphs":glyphs}

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("fonts",nargs="+",type=Path)
    args=parser.parse_args()
    out=Path(__file__).resolve().parents[1]/"assets"/"counter-digit-templates.json"
    out.write_text(json.dumps(build(args.fonts),separators=(",",":"))+"\n",encoding="utf-8")
