"""Window discovery and client-geometry tracking, without screen capture."""
import ctypes
import re
import sys
import time
from dataclasses import dataclass
from enum import Enum

from dbd_tracker.capture.frame import WindowTarget


@dataclass(frozen=True)
class GameWindow:
    hwnd: int
    title: str
    window_class: str
    executable: str
    bbox: tuple[int, int, int, int]
    pid: int = 0

def select_game_window(windows, foreground):
    candidates = []
    for window in windows:
        name = re.sub(r"[^a-z0-9]", "", window.title.casefold())
        executable = window.executable.replace("\\", "/").rsplit("/", 1)[-1].casefold()
        game_executable = (executable.startswith("deadbydaylight") and executable.endswith(".exe"))
        game_title = name.startswith("deadbydaylight")
        unreal_window = "unrealwindow" in window.window_class.casefold()
        x1,y1,x2,y2 = window.bbox
        width,height = x2-x1,y2-y1
        if width < 1000 or height < 600:
            continue
        # Prefer a verified DBD executable. If Windows denies its path, use the
        # game's Unreal window class and compact title as a fallback.
        if not game_executable and not (game_title and unreal_window):
            continue
        # Real game clients are either Unreal windows or have the game's title.
        # This avoids splash screens and the separate launcher when possible.
        rank = (int(game_executable and unreal_window),
                int(game_executable and game_title),
                int(game_executable),
                int(window.hwnd == foreground),
                int(game_title),
                width*height)
        candidates.append((rank, window))
    if not candidates:
        return None
    return max(candidates, key=lambda item: item[0])[1]

def find_game_window(require_foreground=False, include_minimized=False, *, verified_only=False):
    if sys.platform != "win32":
        raise RuntimeError("Захват окна работает только на Windows.")
    from ctypes import wintypes
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    # Explicit pointer-sized signatures are important on 64-bit Windows.
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.IsIconic.argtypes = [wintypes.HWND]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowThreadProcessId.restype = wintypes.DWORD
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    k.QueryFullProcessImageNameW.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    foreground = u.GetForegroundWindow()
    windows = []
    executable_cache = {}

    def get_process_name(hwnd):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return 0, ""
        if pid.value not in executable_cache:
            path = ""
            # PROCESS_QUERY_LIMITED_INFORMATION: only query executable path.
            # No memory access, injection, game-file access or process modification.
            handle = k.OpenProcess(0x1000, False, pid.value)
            if handle:
                try:
                    buffer = ctypes.create_unicode_buffer(32768)
                    length = wintypes.DWORD(len(buffer))
                    if k.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
                        path = buffer.value
                finally:
                    k.CloseHandle(handle)
            executable_cache[pid.value] = path
        return pid.value, executable_cache[pid.value]

    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def visit(hwnd, lparam):
        try:
            if not u.IsWindowVisible(hwnd) or (u.IsIconic(hwnd) and not include_minimized):
                return True
            title = ctypes.create_unicode_buffer(512)
            cls = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, title, len(title))
            u.GetClassNameW(hwnd, cls, len(cls))
            rect = wintypes.RECT()
            pt = wintypes.POINT(0, 0)
            if not u.GetClientRect(hwnd, ctypes.byref(rect)) or not u.ClientToScreen(hwnd, ctypes.byref(pt)):
                return True
            if rect.right < 1000 or rect.bottom < 600:
                return True
            # All candidate windows are inspected only as OS metadata; no
            # screenshot is taken until a specific DBD window has been selected.
            bbox = (pt.x, pt.y, pt.x+rect.right, pt.y+rect.bottom)
            pid, executable = get_process_name(hwnd)
            windows.append(GameWindow(hwnd, title.value, cls.value, executable, bbox, pid))
        except Exception:
            # One invalid/stale handle must not prevent checking other windows.
            pass
        return True

    if require_foreground:
        # For continuous overlays, only the foreground window can possibly
        # qualify. Never enumerate unrelated processes/windows on every poll.
        if not foreground:return None
        visit(foreground,0)
    else:
        u.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        u.EnumWindows.restype = wintypes.BOOL
        u.EnumWindows(visit, 0)
    if verified_only:
        windows = [window for window in windows if verified_game(window)]
    selected = select_game_window(windows, foreground)
    if require_foreground:
        return selected if selected is not None and selected.hwnd == foreground else None
    if selected is None:
        active = next((w.title for w in windows if w.hwnd == foreground), "(не определено)")
        raise RuntimeError("Не найдено видимое окно DBD. Не сворачивай игру. Активное окно: " + active[:100])
    return selected


def verified_game(window):
    executable = window.executable.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    title = re.sub(r"[^a-z0-9]", "", window.title.casefold())
    return bool(window.pid and executable.startswith("deadbydaylight") and executable.endswith(".exe")
                and "unrealwindow" in window.window_class.casefold()
                and title.startswith("deadbydaylight"))


class WindowStatus(str, Enum):
    AVAILABLE = "available"
    MISSING = "missing"
    MINIMIZED = "minimized"
    BACKGROUND = "background"
    UNVERIFIED = "unverified"


@dataclass(frozen=True, slots=True)
class Selection:
    status: WindowStatus
    target: WindowTarget | None = None
    foreground: bool | None = None

    def __post_init__(self):
        if self.status == WindowStatus.AVAILABLE and self.target is None:
            raise ValueError("An available window requires a target")

    @property
    def is_foreground(self):
        return self.status == WindowStatus.AVAILABLE and self.foreground is not False


def discover_native():
    """Use verified executable metadata, not just the window title."""
    try:
        game = find_game_window(include_minimized=True, verified_only=True)
    except RuntimeError:
        # Distinguish a missing game from a possible but unverified window.
        # The fallback is metadata-only and is never used as a capture target.
        try:
            find_game_window(include_minimized=True)
        except RuntimeError:
            return Selection(WindowStatus.MISSING)
        return Selection(WindowStatus.UNVERIFIED)
    if not verified_game(game):
        return Selection(WindowStatus.UNVERIFIED)
    return probe_native(WindowTarget(game.hwnd, game.pid, game.bbox, game.title))


def probe_native(target):
    """Check HWND ownership and current geometry without enumerating windows."""
    from ctypes import wintypes

    u = ctypes.windll.user32
    u.IsWindow.argtypes = u.IsWindowVisible.argtypes = u.IsIconic.argtypes = [wintypes.HWND]
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowThreadProcessId.restype = wintypes.DWORD
    u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    pid = wintypes.DWORD()
    if not u.IsWindow(target.hwnd) or not u.GetWindowThreadProcessId(target.hwnd, ctypes.byref(pid)):
        return Selection(WindowStatus.MISSING)
    if pid.value != target.pid:
        return Selection(WindowStatus.UNVERIFIED)
    if u.IsIconic(target.hwnd):
        return Selection(WindowStatus.MINIMIZED, target)
    if not u.IsWindowVisible(target.hwnd):
        return Selection(WindowStatus.MISSING)
    rect, point = wintypes.RECT(), wintypes.POINT(0, 0)
    if not u.GetClientRect(target.hwnd, ctypes.byref(rect)) or not u.ClientToScreen(target.hwnd, ctypes.byref(point)):
        return Selection(WindowStatus.MISSING)
    if rect.right < 1000 or rect.bottom < 600:
        return Selection(WindowStatus.MISSING)
    try:
        updated = WindowTarget(target.hwnd, target.pid,
                               (point.x, point.y, point.x + rect.right, point.y + rect.bottom),
                               target.title)
    except ValueError:
        return Selection(WindowStatus.UNVERIFIED)
    status = WindowStatus.AVAILABLE if u.GetForegroundWindow() == target.hwnd else WindowStatus.BACKGROUND
    return Selection(status, updated)


class WindowManager:
    """One service-owned selector; expensive discovery is throttled.

    The native probe is still called before and after each frame to reject
    changes in process identity, geometry, visibility or foreground state.
    """

    def __init__(self, discover=discover_native, probe=probe_native, *,
                 allow_background=False, refresh_interval=.5):
        if refresh_interval < 0:
            raise ValueError("Invalid window refresh interval")
        self.discover = discover
        self.probe = probe
        self.allow_background = allow_background
        self.refresh_interval = refresh_interval
        self._last_discovery = float("-inf")
        self._selection = Selection(WindowStatus.MISSING)

    def resolve(self):
        now = time.monotonic()
        if now - self._last_discovery >= self.refresh_interval:
            self._last_discovery = now
            self._selection = self.discover()
        if self._selection.target is not None:
            self._selection = self.probe(self._selection.target)
        result = self._selection
        if result.status == WindowStatus.BACKGROUND and (self.allow_background() if callable(self.allow_background) else self.allow_background):
            return Selection(WindowStatus.AVAILABLE, result.target, foreground=False)
        return result
