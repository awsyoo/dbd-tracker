"""Bounded text-line recognition inside manually approved lobby rectangles.

Labels are horizontal. Segment locally instead of invoking the costly general
text detector separately for each rectangle (including empty scenery).
"""
def line_regions(image):
    import cv2
    import numpy as np

    rgb=np.asarray(image.convert("RGB"))
    h,w=rgb.shape[:2]
    if h<8 or w<12:return []
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    low=rgb.min(axis=2)
    spread=rgb.max(axis=2)-low
    # Local bright, mostly neutral strokes, not overall scene brightness.
    kernel=max(5,min(9,round(h/15)//2*2+1))
    top=cv2.morphologyEx(gray,cv2.MORPH_TOPHAT,np.ones((kernel,kernel),np.uint8))
    mask=((top>=25)&(low>=90)&(spread<=50)).astype(np.uint8)
    _,labels,stats,_=cv2.connectedComponentsWithStats(mask)
    _,_,ww,hh,area=stats.T
    valid=(hh>=2)&(hh<=min(48,h*.8))&(ww>=1)&(ww<=max(40,h))&(area>=3)
    valid[0]=False
    keep=valid[labels]
    rows=keep.sum(axis=1)>=max(3,w*.023)
    runs=np.flatnonzero(np.diff(np.r_[False,rows,False].astype(int))).reshape(-1,2)
    merged=[]
    for t,b in runs:
        if merged and t-merged[-1][1]<=1:merged[-1][1]=b
        else:merged.append([t,b])
    regions=[]
    for index,(t,b) in enumerate(merged):
        if not 5<=b-t<=min(52,h*.8):continue
        xs=np.flatnonzero(keep[t:b].sum(axis=0))
        if len(xs)<8:continue
        # Keep padding inside the ROI and don't include the neighbouring line.
        a=max(0,t-3, (merged[index-1][1]+t)//2 if index else 0)
        z=min(h,b+3, (b+merged[index+1][0])//2 if index+1<len(merged) else h)
        l,r=max(0,xs[0]-3),min(w,xs[-1]+4)
        regions.append((int(l),int(a),int(r),int(z)))
    # Reject highly textured scenery rather than sending many arbitrary crops.
    return regions if len(regions)<=4 else []


def recognize_packed(engine, image, boxes):
    """Use the recognizer only, once for a batch; no detection or resizing of ROIs."""
    if not boxes:return []
    crops=[image[t:b,l:r].copy() for l,t,r,b in boxes]
    results,_=engine.text_rec(crops,False)
    return [(str(text).strip(),float(score)) for text,score in results]


def recognize_lines(engine, crops):
    """One call across the OCR admission lane and native process boundary."""
    import numpy as np
    if not crops:return []
    width=max(a.shape[1] for a in crops)
    height=sum(a.shape[0] for a in crops)
    packed=np.zeros((height,width,3),np.uint8)
    boxes=[];y=0
    for a in crops:
        h,w=a.shape[:2]
        packed[y:y+h,:w]=a
        boxes.append((0,y,w,y+h));y+=h
    if hasattr(engine,"recognize_packed"):
        return engine.recognize_packed(packed,tuple(boxes))
    return recognize_packed(engine,packed,boxes)
