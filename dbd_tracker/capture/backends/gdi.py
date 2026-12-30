"""Explicit experimental PrintWindow fallback (never desktop/BitBlt capture).

PrintWindow may fail or return a blank frame for hardware-rendered games.
It runs in a disposable native worker and is restricted to a verified,
foreground HWND. Native success alone is not proof of valid game pixels.
"""
import ctypes
from ctypes import wintypes
import time

from dbd_tracker.capture.backends.process import CaptureBackendError, IsolatedCaptureBackend, run_native_session
from dbd_tracker.capture.frame import CapturedPixels
from dbd_tracker.capture.window_manager import WindowStatus, probe_native


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 1)]


class PrintWindowSession:
    def __init__(self, target, fps):
        self.target = target
        self.dc = self.bitmap = self.previous = None
        self.bits = ctypes.c_void_p()

    def open(self):
        u, g = ctypes.windll.user32, ctypes.windll.gdi32
        u.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
        u.PrintWindow.restype = wintypes.BOOL
        g.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g.CreateCompatibleDC.restype = wintypes.HDC
        g.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BITMAPINFO),
                                       wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       wintypes.HANDLE, wintypes.DWORD]
        g.CreateDIBSection.restype = wintypes.HBITMAP
        g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g.SelectObject.restype = wintypes.HGDIOBJ
        g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        g.DeleteObject.restype = wintypes.BOOL
        g.DeleteDC.argtypes = [wintypes.HDC]
        g.DeleteDC.restype = wintypes.BOOL
        g.GdiFlush.restype = wintypes.BOOL
        try:
            self.dc = g.CreateCompatibleDC(None)
            if not self.dc:
                raise CaptureBackendError("Cannot create private GDI context")
            info = BITMAPINFO()
            info.bmiHeader = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER),
                self.target.width, -self.target.height, 1, 32, 0,
                self.target.width * self.target.height * 4, 0, 0, 0, 0)
            self.bitmap = g.CreateDIBSection(self.dc, ctypes.byref(info), 0,
                                             ctypes.byref(self.bits), None, 0)
            if not self.bitmap or not self.bits.value:
                raise CaptureBackendError("Cannot create private GDI bitmap")
            previous = g.SelectObject(self.dc, self.bitmap)
            if not previous or previous == ctypes.c_void_p(-1).value:
                raise CaptureBackendError("Cannot select GDI bitmap")
            self.previous = previous
        except Exception:
            self.close()
            raise

    def read(self, timeout):
        from PIL import Image
        before = probe_native(self.target)
        if before.status != WindowStatus.AVAILABLE or before.target != self.target:
            return None
        # Clear the private bitmap first. Failed/blank renders must not return
        # pixels left over from an earlier request.
        n = self.target.width * self.target.height * 4
        ctypes.memset(self.bits, 0, n)
        u, g = ctypes.windll.user32, ctypes.windll.gdi32
        if not u.PrintWindow(self.target.hwnd, self.dc, 1):  # PW_CLIENTONLY
            return None
        at, utc, legacy = time.perf_counter_ns(), time.time_ns(), time.monotonic_ns()
        if not g.GdiFlush():
            return None
        after = probe_native(self.target)
        if after.status != WindowStatus.AVAILABLE or after.target != self.target:
            return None
        image = Image.frombytes("RGB", (self.target.width, self.target.height),
                                ctypes.string_at(self.bits, n), "raw", "BGRX")
        if max(high for low, high in image.getextrema()) < 20:
            return None
        return CapturedPixels(image.tobytes(), at, utc, legacy)

    def close(self):
        if self.dc is None:
            return
        g = ctypes.windll.gdi32
        dc, bitmap, previous = self.dc, self.bitmap, self.previous
        self.dc = self.bitmap = self.previous = None
        self.bits = ctypes.c_void_p()
        if previous:
            g.SelectObject(dc, previous)
        if bitmap:
            g.DeleteObject(bitmap)
        g.DeleteDC(dc)


def _gdi_worker(connection, buffer, target, fps):
    run_native_session(connection, buffer, target, fps, PrintWindowSession, allow_background=False)


class GDIBackend(IsolatedCaptureBackend):
    def __init__(self, fps=12, *, startup_timeout=4., ipc_slack=.25,
                 worker_target=_gdi_worker):
        super().__init__(fps, startup_timeout=startup_timeout, ipc_slack=ipc_slack,
                         worker_target=worker_target, name="gdi")
