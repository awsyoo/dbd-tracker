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
    def __init__(self,find,async_refresh=False):
        self.find=find
        self.game=None
        self.checked=-1e9
        self.lock=threading.Lock()
        self.async_refresh=async_refresh
        self.worker=None

    def _refresh(self):
        # Never hold the selection lock while querying native window metadata.
        old=self.game
        selected=old
        try:
            selected=self.find()
            from ctypes import wintypes
            u=ctypes.windll.user32
            u.IsIconic.argtypes=[wintypes.HWND]
            if old and old.hwnd==selected.hwnd and u.IsIconic(selected.hwnd):
                selected=old
        except RuntimeError:
            from ctypes import wintypes
            u=ctypes.windll.user32
            u.IsWindow.argtypes=u.IsIconic.argtypes=[wintypes.HWND]
            if not old or not u.IsWindow(old.hwnd) or not u.IsIconic(old.hwnd):
                selected=None
        except Exception:
            selected=None
        with self.lock:self.game=selected

    def __call__(self):
        with self.lock:
            now=time.monotonic()
            if now-self.checked<.75 or (self.worker and self.worker.is_alive()):
                return self.game
            self.checked=now
            if self.async_refresh:
                self.worker=threading.Thread(target=self._refresh,daemon=True)
                self.worker.start()
                return self.game
        self._refresh()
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


def _capture_native(game,valid,timeout=1.4):
    """Return one fresh window frame, or report no frame without reading the desktop."""
    from windows_capture import WindowsCapture
    from PIL import Image
    ready=threading.Event()
    result=[]
    capture=WindowsCapture(window_hwnd=game.hwnd,cursor_capture=False,draw_border=False)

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


def _capture_child(game,connection,timeout):
    """Run any native start/stop or driver stall outside the Tk process."""
    try:
        image,at=_capture_native(game,lambda:True,timeout)
        connection.send((image.size,image.tobytes(),at))
    except Exception:
        try:connection.send(None)
        except (OSError,EOFError):pass
    finally:connection.close()


def capture_window(game,valid,timeout=3.5):
    """Bounded, isolated Windows capture. Never block Tk on native code."""
    import multiprocessing
    from PIL import Image
    if not valid():raise FrameUnavailable("Window capture cancelled")
    context=multiprocessing.get_context("spawn")
    receiver,sender=context.Pipe(duplex=False)
    worker=context.Process(target=_capture_child,args=(game,sender,min(1.5,timeout)),daemon=True)
    started=False
    try:
        worker.start();started=True;sender.close()
        deadline=time.monotonic()+timeout
        while valid() and time.monotonic()<deadline:
            if receiver.poll(.05):
                try:result=receiver.recv()
                except EOFError:break
                if result is not None and valid():
                    size,pixels,at=result
                    return Image.frombytes("RGB",size,pixels),at
                break
            if not worker.is_alive():break
        raise FrameUnavailable("No fresh DBD frame")
    finally:
        receiver.close();sender.close()
        if started:
            worker.join(.05)
            if worker.is_alive():
                worker.terminate();worker.join(.25)
            if worker.is_alive():
                worker.kill();worker.join(.25)
            if not worker.is_alive():worker.close()
