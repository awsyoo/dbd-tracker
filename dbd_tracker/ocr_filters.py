"""Local contrast variants for small visible HUD text regions."""
import numpy as np
from PIL import Image, ImageFilter


def local_text_contrast(image):
    """Extract light neutral strokes, suppress coloured scenery and broad gradients."""
    gray=Image.fromarray(np.asarray(image.convert("RGB")).min(axis=2))
    radius=max(2.,min(12.,gray.height*.16))
    a=np.asarray(gray,dtype=np.float32)
    background=np.asarray(gray.filter(ImageFilter.GaussianBlur(radius)),dtype=np.float32)
    delta=np.maximum(a-background,0)
    # Avoid amplifying sensor noise or entirely blank regions.
    peak=max(12.,float(np.percentile(delta,98)))
    return Image.fromarray((255-np.clip(delta/peak*255,0,255)).astype(np.uint8))


def filtered_bgr(array):
    """Convert the filtered grayscale variant to the BGR shape OCR expects."""
    gray=np.asarray(local_text_contrast(Image.fromarray(array[:,:,::-1])))
    return np.repeat(gray[:,:,None],3,axis=2)
