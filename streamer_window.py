"""Click-through, non-activating native badges positioned beside floating names."""
import ctypes
import sys
import tkinter as tk
from overlay_window import native_window
from twitch_api import advertises

LABELS={"live_dbd":("LIVE · DBD","#ad2439"),"live":("LIVE","#ad2439"),
        "offline":("TWITCH","#6542a6"),"ambiguous":("TWITCH ?","#765a2c"),
        "channel_unknown":("TWITCH ?","#765a2c"),
        "live_cached":("LIVE ~","#ad2439"),"live_dbd_cached":("LIVE ~ · DBD","#ad2439")}


class Badge:
    def __init__(self,root):
        self.win=tk.Toplevel(root)
        self.win.withdraw();self.win.overrideredirect(True)
        self.win.attributes("-topmost",True)
        self.label=tk.Label(self.win,font=("Segoe UI",9,"bold"),fg="white",padx=5,pady=1,bd=0)
        self.label.pack(fill="both",expand=True)
        self.visible=False
        self.position=None

    def show(self,text,color,x,y,right):
        self.label.configure(text=text,bg=color)
        self.win.update_idletasks()
        w,h=self.label.winfo_reqwidth(),self.label.winfo_reqheight()
        x=min(x,right-w);y-=h//2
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
            u.SetWindowPos(hwnd,ctypes.c_void_p(-1),x,y,w,h,0x0010|0x0040)
        else:
            self.win.geometry(f"{w}x{h}+{max(0,x)}+{max(0,y)}");self.win.deiconify()
        self.position=pos;self.visible=True

    def hide(self):
        if self.visible:self.win.withdraw()
        self.visible=False

    def destroy(self):
        self.win.destroy()


class StreamerWindow:
    def __init__(self,root):
        self.root=root
        self.badges={}

    def show(self,rect,players,statuses,offline):
        l,t,r,b=rect;w=r-l;h=b-t
        used=set()
        for nick,(kind,login) in statuses.items():
            if nick not in players or (kind=="offline" and not offline):continue
            if kind not in LABELS:continue
            used.add(nick)
            if nick not in self.badges:self.badges[nick]=Badge(self.root)
            box=players[nick].box
            text,color=LABELS[kind]
            if kind not in ("ambiguous","channel_unknown") and not advertises(nick):text+=" ?"
            # Tiny gap and vertical alignment, no overlay over the nickname.
            self.badges[nick].show(text,color,l+round(box[2]*w)+8,t+round((box[1]+box[3])*h/2),r)
        for nick in set(self.badges)-used:
            self.badges.pop(nick).destroy()

    def hide(self):
        for badge in self.badges.values():badge.hide()

    def destroy(self):
        for badge in self.badges.values():badge.destroy()
        self.badges.clear()
