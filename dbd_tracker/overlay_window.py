"""Native desktop overlay, not an injected game overlay."""
import sys
import ctypes
import tkinter as tk
from PIL import Image,ImageTk
from dbd_tracker.map_overlay import map_window_layout, map_hint_width

KEY="#010203"
def monitor_rects():
    if sys.platform!="win32":return []
    from ctypes import wintypes as w
    u=ctypes.windll.user32
    cb_type=ctypes.WINFUNCTYPE(w.BOOL,w.HMONITOR,w.HDC,ctypes.POINTER(w.RECT),w.LPARAM)
    rects=[]
    @cb_type
    def visit(handle,dc,rect,param):
        r=rect.contents;rects.append((r.left,r.top,r.right,r.bottom));return True
    u.EnumDisplayMonitors.argtypes=[w.HDC,ctypes.POINTER(w.RECT),cb_type,w.LPARAM]
    u.EnumDisplayMonitors.restype=w.BOOL
    u.EnumDisplayMonitors(None,None,visit,0)
    return rects

def output_rect(game, target):
    if target!="other":return game
    def overlap(r):
        return max(0,min(r[2],game[2])-max(r[0],game[0]))*max(0,min(r[3],game[3])-max(r[1],game[1]))
    rects=monitor_rects()
    if len(rects)<2:return game
    main=max(rects,key=overlap)
    return next(r for r in rects if r!=main)

def native_window(window):
    from ctypes import wintypes as w
    u=ctypes.windll.user32
    u.GetAncestor.argtypes=[w.HWND,w.UINT];u.GetAncestor.restype=w.HWND
    hwnd=u.GetAncestor(window.winfo_id(),2) or window.winfo_id()
    get=u.GetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p)==8 else u.GetWindowLongW
    put=u.SetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p)==8 else u.SetWindowLongW
    for f in (get,put):f.restype=ctypes.c_ssize_t
    get.argtypes=[w.HWND,ctypes.c_int];put.argtypes=[w.HWND,ctypes.c_int,ctypes.c_ssize_t]
    style=get(hwnd,-20)
    # LAYERED | TRANSPARENT (click-through) | NOACTIVATE | TOOLWINDOW.
    put(hwnd,-20,(style|0x80000|0x20|0x08000000|0x80)&~0x40000)
    u.SetWindowPos.argtypes=[w.HWND,w.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,w.UINT]
    u.SetWindowPos.restype=w.BOOL
    return u,hwnd

class OverlayWindow:
    def __init__(self,root):
        self.win=tk.Toplevel(root);self.win.withdraw()
        self.win.overrideredirect(True);self.win.configure(bg=KEY)
        self.win.attributes("-topmost",True)
        if sys.platform=="win32":self.win.attributes("-transparentcolor",KEY)
        self.label=tk.Label(self.win,bg=KEY,bd=0,highlightthickness=0,padx=0,pady=0)
        self.header=tk.Label(self.win,bg="#202125",fg="#cfd0d4",bd=0,highlightthickness=0,padx=0,pady=0)
        self.photo=None;self.cache=None;self.image=None;self.image_key=None;self.visible=False;self.placement=None;self.opacity=None
    def show(self,path,rect,settings,hint=""):
        image_key=(path,path.stat().st_mtime_ns)
        if self.image_key!=image_key:
            with Image.open(path) as im:self.image=im.convert("RGBA")
            self.image_key=image_key
        (x,y,w,h),(ix,iy,iw,ih),band,font=map_window_layout(rect,self.image.size,settings,hint)
        key=(image_key,iw,ih)
        if key!=self.cache:
            self.photo=ImageTk.PhotoImage(self.image.resize((iw,ih),Image.Resampling.LANCZOS),master=self.win)
            self.label.configure(image=self.photo);self.cache=key
        self.label.place(x=ix,y=iy,width=iw,height=ih)
        if band:
            self.header.configure(text=hint,font=("Segoe UI",-font))
            caption_width=min(w,map_hint_width(hint,font))
            self.header.place(x=(w-caption_width)//2,y=0,width=caption_width,height=band)
        else:
            self.header.place_forget()
        if self.opacity!=settings.opacity:
            self.win.attributes("-alpha",settings.opacity/100);self.opacity=settings.opacity
        position=(x,y,w,h)
        if self.visible and position==self.placement:return
        if sys.platform=="win32":
            # Native positioning avoids Tk's right-edge semantics for negative coordinates.
            self.win.geometry(f"{w}x{h}")
            self.win.update_idletasks()
            u,hwnd=native_window(self.win)
            if not self.visible:
                self.win.deiconify();self.win.update_idletasks();u,hwnd=native_window(self.win)
            if not u.SetWindowPos(hwnd,ctypes.c_void_p(-1),x,y,w,h,0x0010|0x0040): # NOACTIVATE | SHOWWINDOW
                raise OSError("Could not position overlay")
        else:
            self.win.geometry(f"{w}x{h}+{max(0,x)}+{max(0,y)}")
            if not self.visible:self.win.deiconify()
        self.visible=True;self.placement=position
    def hide(self):
        if self.visible:self.win.withdraw();self.visible=False
    def destroy(self):
        try:self.win.destroy()
        except tk.TclError:pass
