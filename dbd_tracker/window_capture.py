"""Capture the selected DBD client via the Windows Graphics Capture API.

No process memory, injection, desktop fallback or unrelated window capture.
"""
import ctypes
import threading
import time


class FrameUnavailable(RuntimeError):
    pass


def is_foreground(game):
    from ctypes import wintypes
    u=ctypes.windll.user32
    u.GetForegroundWindow.restype=wintypes.HWND
    u.IsIconic.argtypes=[wintypes.HWND]
    return u.GetForegroundWindow()==game.hwnd and not u.IsIconic(game.hwnd)


class GameTarget:
    """Automatically select a verified game window; retain its identity when minimized."""
    def __init__(self,find):
        self.find=find
        self.game=None
        self.checked=-1e9
        self.lock=threading.Lock()

    def __call__(self):
        with self.lock:
            now=time.monotonic()
            if now-self.checked<.75:return self.game
            self.checked=now
            try:
                selected=self.find()
                from ctypes import wintypes
                u=ctypes.windll.user32
                u.IsIconic.argtypes=[wintypes.HWND]
                if not (self.game and self.game.hwnd==selected.hwnd and u.IsIconic(selected.hwnd)):
                    self.game=selected
            except RuntimeError:
                from ctypes import wintypes
                u=ctypes.windll.user32
                u.IsWindow.argtypes=u.IsIconic.argtypes=[wintypes.HWND]
                if not self.game or not u.IsWindow(self.game.hwnd) or not u.IsIconic(self.game.hwnd):
                    self.game=None
            return self.game


def client_crop(image,game):
    """Translate WGC's whole-window pixels into the existing client coordinates."""
    if image.size==(game.bbox[2]-game.bbox[0],game.bbox[3]-game.bbox[1]):
        return image
    from ctypes import wintypes
    u=ctypes.windll.user32
    rect=wintypes.RECT()
    u.GetWindowRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
    bounds=[]
    try:
        dwm=ctypes.windll.dwmapi
        dwm.DwmGetWindowAttribute.argtypes=[wintypes.HWND,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD]
        if dwm.DwmGetWindowAttribute(game.hwnd,9,ctypes.byref(rect),ctypes.sizeof(rect))==0:
            bounds.append((rect.left,rect.top,rect.right,rect.bottom))
    except OSError:pass
    if u.GetWindowRect(game.hwnd,ctypes.byref(rect)):
        bounds.append((rect.left,rect.top,rect.right,rect.bottom))
    for l,t,r,b in bounds:
        if image.size!=(r-l,b-t):continue
        x,y,x2,y2=game.bbox
        if l<=x<x2<=r and t<=y<y2<=b:return image.crop((x-l,y-t,x2-l,y2-t))
    raise FrameUnavailable("Window geometry changed")


def capture_window(game,valid,timeout=1.4):
    """Return one fresh window frame, or report no frame without reading the desktop."""
    from windows_capture import WindowsCapture
    from PIL import Image
    ready=threading.Event()
    result=[]
    capture=WindowsCapture(window_hwnd=game.hwnd,cursor_capture=False,draw_border=None)

    @capture.event
    def on_frame_arrived(frame,control):
        if not ready.is_set():
            try:
                image=Image.fromarray(frame.convert_to_bgr().frame_buffer[:,:,::-1].copy(),"RGB")
                result.append((image,time.monotonic()))
            finally:ready.set()

    @capture.event
    def on_closed():
        ready.set()

    control=capture.start_free_threaded()
    try:
        end=time.monotonic()+timeout
        while valid() and not ready.wait(.05) and time.monotonic()<end:pass
    finally:
        if not control.is_finished():control.stop()
    if not valid() or not result:raise FrameUnavailable("No fresh DBD frame")
    image,at=result[0]
    image=client_crop(image,game)
    if max(image.convert("L").getextrema())<20:raise FrameUnavailable("Empty DBD frame")
    return image,at
