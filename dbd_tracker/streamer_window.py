"""Click-through, non-activating native badges positioned beside floating names."""
import ctypes
import sys
import tkinter as tk
from dbd_tracker.overlay_window import native_window, KEY
from dbd_tracker.twitch_api import advertises, unverified_advertisement

LABELS={"live_dbd":("TV","#ad2439"),"live":("TV","#ad2439"),
        "offline":("TV","#4a4a50"),"ambiguous":("?","#765a2c"),
        "channel_unknown":("?","#765a2c"),
        "live_cached":("TV~","#ad2439"),"live_dbd_cached":("TV~","#ad2439"),
        "no_channel":("×","#38383d"),"unknown":("?","#765a2c"),"error":("!","#765a2c"),
        "anonymous":("–","#38383d"),"self":("ME","#38383d"),"unsupported":("?","#38383d"),
        "ambiguous_ocr":("?","#765a2c"),"interrupted":("?","#765a2c")}
PENDING={"recognizing","queued","checking","unreadable"}



def badge_anchor(rect,box,offset_x=0.,offset_y=0.):
    l,t,r,b=rect;w=r-l;h=b-t
    return l+round(((box[0]+box[2])/2+offset_x)*w),t+round((box[1]+offset_y)*h)-6


class Badge:
    def __init__(self,root):
        self.win=tk.Toplevel(root)
        self.win.withdraw();self.win.overrideredirect(True)
        self.win.attributes("-topmost",True)
        # Tk initializes the layered window attributes; setting the Win32
        # LAYERED style alone can leave an otherwise visible window unpainted.
        if sys.platform=="win32":self.win.attributes("-transparentcolor",KEY)
        self.label=tk.Label(self.win,font=("Segoe UI",9,"bold"),fg="white",padx=5,pady=1,bd=0)
        self.label.pack(fill="both",expand=True)
        self.visible=False
        self.position=None;self.render_key=None;self.size=None

    def show(self,text,color,x,y,right,*,left=None,top=None,bottom=None,scale=100):
        key=(text,color,scale)
        if key!=self.render_key:
            self.label.configure(text=text,bg=color,font=("Segoe UI",max(6,round(9*scale/100)),"bold"),padx=max(2,round(5*scale/100)))
            self.win.update_idletasks()
            self.size=(self.label.winfo_reqwidth(),self.label.winfo_reqheight());self.render_key=key
        w,h=self.size
        x=min(x-w//2,right-w);y-=h
        if left is not None:x=max(left,x)
        if top is not None:y=max(top,y)
        if bottom is not None:y=min(y,bottom-h)
        pos=(x,y,w,h)
        if self.visible and self.position==pos:return
        if sys.platform=="win32":
            self.win.geometry(f"{w}x{h}")
            self.win.update_idletasks()
            u,hwnd=native_window(self.win)
            if not self.visible:
                self.win.deiconify();self.win.update_idletasks();u,hwnd=native_window(self.win)
            # Exclude only our own overlay from screen captures when supported.
            try:
                u.SetWindowDisplayAffinity.argtypes=[ctypes.c_void_p,ctypes.c_uint]
                u.SetWindowDisplayAffinity(hwnd,0x11)
            except (AttributeError,OSError):
                pass
            if not u.SetWindowPos(hwnd,ctypes.c_void_p(-1),x,y,w,h,0x0010|0x0040):
                raise OSError("Could not position streamer badge")
            u.IsWindowVisible.argtypes=[ctypes.c_void_p]
            u.IsWindowVisible.restype=ctypes.c_int
            if not u.IsWindowVisible(hwnd):raise OSError("Streamer badge not visible")
        else:
            self.win.geometry(f"{w}x{h}+{max(0,x)}+{max(0,y)}");self.win.deiconify()
        self.position=pos;self.visible=True

    def hide(self):
        self.win.withdraw()
        self.visible=False

    def destroy(self):
        self.win.destroy()


class StreamerWindow:
    def __init__(self,root):
        self.root=root
        self.badges={};self.last_error=False

    def show(self,rect,players,statuses,offline,meetings=None,settings=None):
        meetings=meetings or {}
        l,t,r,b=rect;w=r-l;h=b-t
        used=set()
        self.last_error=False
        shown=0
        for nick,player in players.items():
            kind,login=statuses.get(nick,("recognizing",""))
            if kind not in LABELS and kind not in PENDING:kind="recognizing"
            used.add(nick)
            try:
                if nick not in self.badges:self.badges[nick]=Badge(self.root)
            except (OSError,RuntimeError,tk.TclError):
                self.last_error=True;continue
            box=players[nick].box
            if kind in PENDING:
                text="…";color="#38383d"
            else:text,color=LABELS[kind]
            if kind in ("live","live_dbd","live_cached","live_dbd_cached") and not advertises(nick):text+="?"
            if unverified_advertisement(nick,kind):text="TV?"
            if kind=="offline" and not offline:text="·"
            if meetings.get(nick) is not None:
                text=(text+" " if text else "")+f"({meetings[nick]})"
            # Badge bottom midpoint is above the calibrated nickname top midpoint.
            x,y=badge_anchor(rect,box)
            try:
                self.badges[nick].show(text,color,x,y,r,left=l,top=t,bottom=b,scale=getattr(settings,"badge_scale",100))
                shown+=1
            except (OSError,RuntimeError,tk.TclError):
                # Recreate only the failed badge on the next presentation
                # attempt. All other players retain their existing windows.
                self.last_error=True
                failed=self.badges.pop(nick,None)
                if failed is not None:
                    try:failed.destroy()
                    except (OSError,RuntimeError,tk.TclError):pass
        for nick in set(self.badges)-used:
            try:self.badges.pop(nick).destroy()
            except (OSError,RuntimeError,tk.TclError):pass
        return shown

    def hide(self):
        for badge in self.badges.values():
            try:badge.hide()
            except (OSError,RuntimeError,tk.TclError):pass

    def destroy(self):
        for badge in self.badges.values():
            try:badge.destroy()
            except (OSError,RuntimeError,tk.TclError):pass
        self.badges.clear()
