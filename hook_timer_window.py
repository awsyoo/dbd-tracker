"""Original circular countdown visuals; transparent, non-activating desktop window."""
import math
import sys
import ctypes
import tkinter as tk
from overlay_window import KEY,native_window

PURPLE="#c193ff"
YELLOW="#f4c84d"

def circle(canvas,x,y,r,**kw):
    return canvas.create_oval(x-r,y-r,x+r,y+r,**kw)

def arc(canvas,x,y,r,fraction,color,width):
    if fraction<=0:return
    if fraction>=.999:circle(canvas,x,y,r,outline=color,width=width)
    else:canvas.create_arc(x-r,y-r,x+r,y+r,start=90,extent=-360*fraction,
                           style="arc",outline=color,width=width)

def draw_slot(canvas,x,y,d,ds,endurance,scale=100,min_x=0):
    """Keep the central portrait unobscured; shield sits against its left edge."""
    s=d*scale/100
    if ds>0:
        radius=max(d*.5,s*.5)
        width=max(2,round(s*.065))
        circle(canvas,x,y,radius,outline="#4a355e",width=width)
        arc(canvas,x,y,radius,ds/60,PURPLE,width)
        bottom=y+max(d*.46,s*.45)
        bw=max(13,s*.27);bh=max(9,s*.16)
        canvas.create_rectangle(x-bw,bottom-bh,x+bw,bottom+bh,fill="#342144",outline="#8965a8")
        canvas.create_text(x,bottom,text=str(math.ceil(ds)),font=("Segoe UI",max(9,round(s*.27)),"bold"),fill="#ffffff")
    if endurance>0:
        r=max(10,s*.28);cx=max(min_x+r+2,x-d*.47-r*.72);cy=y
        circle(canvas,cx,cy,r,fill="#242018",outline="#6d5b2e",width=max(2,round(s*.047)))
        arc(canvas,cx,cy,r-2,endurance/10,YELLOW,max(2,round(s*.05)))
        # Original shield pictogram, not a copied game asset.
        z=r*.33; top=cy-r*.65
        canvas.create_polygon(cx,top,cx+z,top+z*.3,cx+z,top+z,
                              cx,top+z*1.6,cx-z,top+z,cx-z,top+z*.3,fill=YELLOW,outline="")
        canvas.create_text(cx,cy+r*.20,text=str(math.ceil(endurance)),font=("Segoe UI",max(9,round(r*.92)),"bold"),fill="#fff")

class TimerWindow:
    def __init__(self,root):
        self.win=tk.Toplevel(root);self.win.withdraw()
        self.win.overrideredirect(True);self.win.attributes("-topmost",True)
        if sys.platform=="win32":self.win.attributes("-transparentcolor",KEY)
        self.canvas=tk.Canvas(self.win,bg=KEY,highlightthickness=0,bd=0)
        self.canvas.pack(fill="both",expand=True)
        self.visible=False;self.position=None;self.opacity=None

    def show(self,centres,values,scale,opacity,rect=None):
        left=math.floor(min(x-d*1.4 for x,y,d in centres))
        top=math.floor(min(y-d*.85 for x,y,d in centres))
        right=math.ceil(max(x+d*.85 for x,y,d in centres))
        bottom=math.ceil(max(y+d*.95 for x,y,d in centres))
        if rect:
            left=max(left,rect[0]);top=max(top,rect[1]);right=min(right,rect[2]);bottom=min(bottom,rect[3])
        width,height=right-left,bottom-top
        if width<=0 or height<=0:self.hide();return
        position=(left,top,width,height)
        if opacity!=self.opacity:
            self.win.attributes("-alpha",opacity/100);self.opacity=opacity
        if not self.visible or self.position!=position:
            if sys.platform=="win32":
                self.win.geometry(f"{width}x{height}");self.win.update_idletasks()
                u,hwnd=native_window(self.win)
                if not self.visible:
                    self.win.deiconify();self.win.update_idletasks();u,hwnd=native_window(self.win)
                if not u.SetWindowPos(hwnd,ctypes.c_void_p(-1),left,top,width,height,0x0010|0x0040):
                    raise OSError("Could not position timer overlay")
            else:
                self.win.geometry(f"{width}x{height}+{max(0,left)}+{max(0,top)}")
                if not self.visible:self.win.deiconify()
            self.position=position;self.visible=True
        self.canvas.delete("all")
        for (x,y,d),(ds,endurance) in zip(centres,values):
            draw_slot(self.canvas,x-left,y-top,d,ds,endurance,scale)

    def hide(self):
        if self.visible:self.win.withdraw();self.visible=False

    def destroy(self):
        try:self.win.destroy()
        except tk.TclError:pass
