"""Short, cancellable desktop-only transitions; no permanent animation loop."""
import ctypes
import sys
import time
import tkinter as tk


def ease_out(progress):
    p=max(0.0,min(1.0,progress))
    return 1-(1-p)**3


def system_motion_allowed():
    if sys.platform != "win32":
        return True
    try:
        enabled=ctypes.c_int()
        if not ctypes.windll.user32.SystemParametersInfoW(0x1042,0,ctypes.byref(enabled),0):
            return False
        from dbd_tracker.desktop_theme import _high_contrast
        return bool(enabled.value) and not _high_contrast(ctypes.windll.user32)
    except (AttributeError,OSError,ValueError):
        return False


class Motion:
    def __init__(self, owner, enabled=lambda:True, clock=time.monotonic):
        self.owner,self.enabled,self.clock=owner,enabled,clock
        self.jobs={}
        owner.bind("<Destroy>",self._destroy,add="+")

    def _destroy(self,event):
        if event.widget is self.owner:self.cancel_all()

    def allowed(self):
        try:
            return bool(self.enabled() and self.owner.winfo_viewable() and self.owner.focus_displayof() is not None and system_motion_allowed())
        except (tk.TclError,KeyError):
            return False

    def cancel(self,key):
        job=self.jobs.pop(key,None)
        if job is not None:
            try:self.owner.after_cancel(job)
            except tk.TclError:pass

    def cancel_all(self):
        for key in tuple(self.jobs):self.cancel(key)

    def animate(self,key,draw,duration=0.14):
        self.cancel(key)
        if not self.allowed() or duration<=0:
            draw(1.0)
            return
        start=self.clock()
        def tick():
            self.jobs.pop(key,None)
            try:
                p=(self.clock()-start)/duration if self.allowed() else 1.0
                draw(ease_out(p))
                if p<1:
                    self.jobs[key]=self.owner.after(20,tick)
            except tk.TclError:
                self.cancel(key)
        draw(0.0)
        self.jobs[key]=self.owner.after(20,tick)


def fade_palette(window,enabled):
    motion=Motion(window,enabled)
    def draw(p):
        try:window.attributes("-alpha",.90+.10*p)
        except tk.TclError:pass
    motion.animate("open",draw,.12)
    # Keep the owner referenced until its destruction and cancel the callback.
    window._opening_motion=motion
