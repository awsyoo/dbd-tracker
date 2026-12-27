"""Original circular countdown visuals; transparent, non-activating desktop window."""
import math
import time
import sys
import ctypes
import tkinter as tk
from dbd_tracker.overlay_window import KEY,native_window

from dbd_tracker.hook_timers import TimerFace, DS_SECONDS, ENDURANCE_SECONDS

PURPLE="#c193ff"
YELLOW="#f4c84d"
INK="#111216"
EDGE="#08090b"
TRACK="#36373e"

def circle(canvas,x,y,r,**kw):
    return canvas.create_oval(x-r,y-r,x+r,y+r,**kw)

def arc(canvas,x,y,r,fraction,color,width,**kw):
    if fraction<=0:return
    if fraction>=.999:circle(canvas,x,y,r,outline=color,width=width,**kw)
    else:canvas.create_arc(x-r,y-r,x+r,y+r,start=90,extent=-360*fraction,
                           style="arc",outline=color,width=width,**kw)

def _face(value):
    if isinstance(value,TimerFace):return value if value.opacity>0 else None
    return TimerFace(value) if value is not None and value>0 else None

def _stipple(face,outline=False):
    # A Tk canvas has no per-primitive alpha. Density steps approximate the
    # short fade without changing the configured opacity of other timers.
    if face.opacity>=.88:return {}
    pattern="gray75" if face.opacity>=.62 else "gray50" if face.opacity>=.37 else "gray25"
    return {"outlinestipple" if outline else "stipple":pattern}

def _pulse(color,remaining,now):
    if not 0<remaining<=3:return color
    # Subtle luminance modulation, not flashing or a change in geometry.
    amount=.18*(1+math.sin(now*math.tau*1.25))/2
    channels=[int(color[i:i+2],16) for i in (1,3,5)]
    return "#"+"".join(f"{round(c+(255-c)*amount):02x}" for c in channels)

def slot_geometry(x,y,d,scale=100,min_x=0):
    """Visual elements stay outside the square sampled by core_box()."""
    s=d*max(.7,min(1.3,scale/100))
    width=max(1,round(s*.045))
    radius=max(d*.5+max(0,(s-d)*.035),math.sqrt(2)*d*.31+(width+2)/2+.75)
    badge=max(3.5,s*.16)
    # Right-bottom corner, away from the core and the next portrait.
    bx=x+max(d*.51,d*.31+badge+1.5);by=y+d*.34
    shield=max(3.5,s*.245)
    sx=x-d*.34-shield-1.5
    # At the left screen edge shrink instead of pushing onto the central HUD.
    available=(x-d*.34-min_x-3)/2
    shield=min(shield,max(0,available))
    sx=x-d*.34-shield-1.5
    return radius,width,bx,by,badge,sx,shield

def hook_badge_geometry(x,y,d,hook,scale=100):
    """Place the compact label outside the native sacrifice-bar capture."""
    if d<=0:return None
    scale=max(.7,min(1.3,scale/100))
    size=max(8,round(d*scale*.17))
    height=size+max(6,round(size*.46))
    text=("‖ " if hook.paused else "")+"~"+str(math.ceil(hook.remaining))
    padding=max(3,round(size*.30))
    width=max(height+2,math.ceil(size*.78*len(text))+2*padding)
    # The sampled bar spans up to x+2.12d. Never draw inside that crop.
    left=math.ceil(x+d*2.12)+max(3,round(d*.04))
    cy=y+d*.36
    return left,cy,width,height,size,text

def draw_slot(canvas,x,y,d,ds,endurance,scale=100,min_x=0,now=0.,hook=None,max_x=float("inf")):
    """Draw thin DS progress with a round badge; shield overlaps the left edge."""
    radius,width,bx,by,badge,cx,r=slot_geometry(x,y,d,scale,min_x)
    ds,endurance=_face(ds),_face(endurance)
    if ds:
        outlines=_stipple(ds,True)
        circle(canvas,x,y,radius,outline=EDGE,width=width+2,**outlines)
        circle(canvas,x,y,radius,outline=TRACK,width=width,**outlines)
        arc(canvas,x,y,radius,ds.remaining/DS_SECONDS,_pulse(PURPLE,ds.remaining,now),width,**outlines)
        circle(canvas,bx,by,badge,fill=INK,outline=EDGE,width=1,**_stipple(ds),**outlines)
        # Negative Tk font sizes are physical pixels, not DPI-scaled points.
        canvas.create_text(bx,by,text=str(math.ceil(ds.remaining)),
                           font=("Segoe UI",-max(5,round(badge*1.18)),"bold"),fill="#ffffff",**_stipple(ds))
    if endurance and r>=3.5:
        outlines=_stipple(endurance,True)
        circle(canvas,cx,y,r,fill=INK,outline=EDGE,width=2,**_stipple(endurance),**outlines)
        stroke=max(1,round(r*.14));ring=max(2,r-stroke-1)
        circle(canvas,cx,y,ring,outline=TRACK,width=stroke,**outlines)
        arc(canvas,cx,y,ring,endurance.remaining/ENDURANCE_SECONDS,
            _pulse(YELLOW,endurance.remaining,now),stroke,**outlines)
        # Thin white original shield outline; numeral is in its own lower area.
        z=r*.25;top=y-r*.53;bottom=top+z*1.9
        canvas.create_polygon(cx,top,cx+z,top+z*.30,cx+z,top+z,
                              cx,bottom,cx-z,top+z,cx-z,top+z*.30,
                              fill="",outline="#ffffff",width=max(1,round(r*.075)),**outlines)
        canvas.create_text(cx,y+r*.29,text=str(math.ceil(endurance.remaining)),
                           font=("Segoe UI",-max(5,round(r*.62)),"bold"),fill="#ffffff",**_stipple(endurance))

    if hook:
        left,cy,width,height,size,text=hook_badge_geometry(x,y,d,hook,scale)
        if left+width+1<=max_x:
            # One quiet, rounded capsule. It does not duplicate the native bar.
            x0=left+height/2;x1=left+width-height/2
            canvas.create_line(x0,cy,x1,cy,fill="#09090b",width=height+2,capstyle="round")
            canvas.create_line(x0,cy,x1,cy,fill="#202126",width=height,capstyle="round")
            color=YELLOW if hook.paused else "#ed7777" if hook.remaining<=10 else "#f5f5f6"
            canvas.create_text(left+width/2,cy,text=text,font=("Segoe UI",-size,"bold"),fill=color)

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
        right=math.ceil(max(x+d*.95 for x,y,d in centres))
        for (x,y,d),row in zip(centres,values):
            if len(row)>2 and row[2]:
                bx,_,bw,_,_,_=hook_badge_geometry(x,y,d,row[2],scale)
                right=max(right,math.ceil(bx+bw+2))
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
        now=time.monotonic()
        for (x,y,d),row in zip(centres,values):
            ds,endurance=row[:2]
            draw_slot(self.canvas,x-left,y-top,d,ds,endurance,scale,now=now,hook=row[2] if len(row)>2 else None,max_x=width)

    def hide(self):
        if self.visible:self.win.withdraw();self.visible=False

    def destroy(self):
        try:self.win.destroy()
        except tk.TclError:pass
