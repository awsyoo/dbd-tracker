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
        self.tokens={}
        owner.bind("<Destroy>",self._destroy,add="+")

    def _destroy(self,event):
        if event.widget is self.owner:self.cancel_all()

    def allowed(self):
        try:
            return bool(self.enabled() and self.owner.winfo_viewable() and self.owner.focus_displayof() is not None and system_motion_allowed())
        except (tk.TclError,KeyError):
            return False

    def cancel(self,key):
        self.tokens.pop(key,None)
        job=self.jobs.pop(key,None)
        if job is not None:
            try:self.owner.after_cancel(job)
            except tk.TclError:pass

    def cancel_all(self):
        for key in tuple(self.tokens):self.cancel(key)

    def animate(self,key,draw,duration=0.14):
        self.cancel(key)
        if not self.allowed() or duration<=0:
            draw(1.0)
            return
        start=self.clock()
        token=object();self.tokens[key]=token
        def schedule():
            if self.tokens.get(key) is token:
                self.jobs[key]=self.owner.after(16,tick)
        def tick():
            if self.tokens.get(key) is not token:return
            self.jobs.pop(key,None)
            try:
                p=(self.clock()-start)/duration if self.allowed() else 1.0
                draw(ease_out(p))
                if p<1:schedule()
                elif self.tokens.get(key) is token:self.tokens.pop(key,None)
            except tk.TclError:
                self.cancel(key)
        draw(0.0)
        schedule()



# Shared timings: feedback should complete before the next deliberate action.
HOVER_SECONDS = .12
SECTION_SECONDS = .20
PANEL_SECONDS = .16


def blend(start, end, progress):
    """Interpolate two palette colors, preserving the exact endpoints."""
    p = max(0., min(1., progress))
    if p == 0:return start
    if p == 1:return end
    return "#" + "".join(f"{round(int(start[i:i+2], 16)*(1-p)+int(end[i:i+2], 16)*p):02x}"
                         for i in (1, 3, 5))


def preference(widget):
    """Resolve the workspace preference even inside a native child dialog."""
    while widget is not None:
        workspace = getattr(widget, "_workspace", None)
        if workspace is not None:
            return workspace.animations()
        widget = getattr(widget, "master", None)
    return True


class ButtonMotion:
    """One transient hover animation, with native button behavior retained.

    Styles are bounded and reusable. External style changes (e.g. selecting a
    different tab) always win; no geometry, bindings on individual pages or
    per-widget styles are created.
    """
    STYLES = frozenset(("TButton", "Toolbar.TButton", "Picker.TButton",
                        "Accent.TButton", "Danger.TButton", "Nav.TButton",
                        "NavActive.TButton", "Tab.TButton", "TabActive.TButton"))
    STEPS = 6

    def __init__(self, root, motion):
        from tkinter import ttk
        self.motion = motion
        self.style = ttk.Style(root)
        self.current = None
        self.level = 0.
        self.frames = {}
        for sequence, handler in (("<Enter>", self.enter), ("<Leave>", self.leave),
                                  ("<ButtonPress-1>", self.interrupt),
                                  ("<Unmap>", self.unmap)):
            root.bind(sequence, handler, add="+")

    def settle(self):
        self.motion.cancel("button-hover")
        if self.current:
            button, original, expected = self.current
            self.current = None
            try:
                if button.winfo_exists() and button.cget("style") == expected:
                    button.configure(style=original)
            except tk.TclError:
                pass

    def interrupt(self, event):
        self.settle()

    def unmap(self, event):
        try:
            if self.current and (event.widget is self.current[0] or
                                 not self.current[0].winfo_viewable()):
                self.settle()
        except tk.TclError:
            self.settle()

    def enter(self, event):
        from tkinter import ttk
        button = event.widget
        if not isinstance(button, ttk.Button):
            return
        start = self.level if self.current and self.current[0] is button else 0.
        self.settle()
        original = button.cget("style")
        base = original or "TButton"
        if base not in self.STYLES or button.instate(("disabled",)) or not self.motion.allowed():
            return
        self._run(button, original, base, start=start, end=1.)

    def leave(self, event):
        from tkinter import ttk
        button = event.widget
        if not isinstance(button, ttk.Button):
            return
        start = self.level if self.current and self.current[0] is button else 1.
        self.settle()
        original = button.cget("style")
        base = original or "TButton"
        if base not in self.STYLES or button.instate(("disabled",)) or button.instate(("pressed",)) or not self.motion.allowed():
            return
        self._run(button, original, base, start=start, end=0.)

    def _frames(self, base):
        if base in self.frames:
            return self.frames[base]
        normal = self.style.lookup(base, "background")
        hover = self.style.lookup(base, "background", ("active",))
        frames = []
        for step in range(self.STEPS+1):
            name = f"MotionHover{step}.{base}"
            bg = blend(normal, hover, step/self.STEPS)
            # Keep pressed, disabled and focus feedback in their original
            # semantic states. The inherited foreground/border maps stay intact.
            self.style.configure(name, background=bg)
            for option in ("background", "lightcolor", "darkcolor"):
                self.style.map(name, **{option: [
                    ("disabled", self.style.lookup(base, option, ("disabled",))),
                    ("pressed", self.style.lookup(base, option, ("pressed", "active"))),
                    ("active", bg), ("!active", bg)]})
            frames.append(name)
        self.frames[base] = frames
        return frames

    def _run(self, button, original, base, *, start, end):
        names = self._frames(base)
        self.current = (button, original, original)
        def draw(progress):
            if not self.current or self.current[0] is not button:
                return
            if not button.winfo_exists() or button.cget("style") != self.current[2]:
                self.current = None
                self.motion.cancel("button-hover")
                return
            if progress >= 1 or button.instate(("disabled",)) or button.instate(("pressed",)):
                self.settle()
                return
            self.level = start+(end-start)*progress
            frame = names[round(self.level*self.STEPS)]
            button.configure(style=frame)
            self.current = (button, original, frame)
        self.motion.animate("button-hover", draw, HOVER_SECONDS*abs(end-start))
