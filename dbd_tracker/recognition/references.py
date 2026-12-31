"""Exact-crop cache identity and independent local feature comparisons."""
from hashlib import blake2b


def crop_key(image,role):
    if image.width*image.height>65536:return None
    return role,image.mode,image.size,blake2b(image.tobytes(),digest_size=16).digest()


def show_candidates(parent,detail,language):
    from tkinter import messagebox
    messagebox.showinfo("Сходство эталонов" if language=="ru" else "Reference similarity",detail,parent=parent)


def local_consensus(feature, pairs, detail_feature, canonical):
    """Two independent shape/edge scores; reject close or inconsistent labels.

    Local user-provided variants are authoritative only with a distinctly
    matching silhouette and interior contours, not a single optimistic score.
    """
    import numpy as np
    if feature is None:return None,[]
    detail=detail_feature(feature)
    if detail is None:return None,[]
    ranked={}
    for name,reference in pairs:
        other=detail_feature(reference)
        if other is None:continue
        shape=float(np.dot(feature,reference));edge=float(np.dot(detail,other))
        score=.6*shape+.4*edge
        name=canonical(name)
        if name not in ranked or score>ranked[name][0]:ranked[name]=(score,shape,edge)
    ordered=sorted(ranked.items(),key=lambda x:(-x[1][0],x[0]))
    shortlist=[(n,v[0]) for n,v in ordered]
    if len(ordered)<2:return None,shortlist
    name,(score,shape,edge)=ordered[0]
    return (name if shape>=.96 and edge>=.92 and score-ordered[1][1][0]>=.055 else None),shortlist
