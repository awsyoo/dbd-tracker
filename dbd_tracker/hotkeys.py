"""Global Windows shortcuts. Register independently; no game input injection."""
from contextlib import contextmanager

CAPTURE_ID=1
OVERLAYS_ID=2
MAP_ID=3
CALIBRATION_ID=4
MAP_FALLBACK_ID=5
CALIBRATION_SHORTCUT="Ctrl+Alt+C"
MAP_SHORTCUT="Ctrl+Alt+M"
MAP_FALLBACK_SHORTCUT="Ctrl+Alt+F11"
OVERLAYS_SHORTCUT="F10"
SHORTCUTS=((CAPTURE_ID,0x4000,0x78), (OVERLAYS_ID,0x4000,0x79),
           (MAP_ID,0x4000|0x0002|0x0001,0x4D))  # MOD_NOREPEAT | CONTROL | ALT


@contextmanager
def registered_hotkeys(user32,*,calibration=False):
    registered=set()
    try:
        shortcuts=SHORTCUTS+((CALIBRATION_ID,0x4000|0x0002|0x0001,0x43),) if calibration else SHORTCUTS
        for ident, modifiers, key in shortcuts:
            if user32.RegisterHotKey(None,ident,modifiers,key):
                registered.add(ident)
        if MAP_ID not in registered and user32.RegisterHotKey(None,MAP_FALLBACK_ID,0x4003,0x7A):
            registered.add(MAP_FALLBACK_ID)
        yield frozenset(registered)
    finally:
        for ident in sorted(registered):
            user32.UnregisterHotKey(None,ident)


def active_map_shortcut(registered):
    if MAP_ID in registered:
        return MAP_SHORTCUT
    if MAP_FALLBACK_ID in registered:
        return MAP_FALLBACK_SHORTCUT
    return ""


def map_hint(language, map_available=True, all_available=False):
    parts=[]
    if map_available:
        key=MAP_SHORTCUT if map_available is True else map_available
        action="Скрыть / показать" if language=="ru" else "Show / hide"
        parts.append(f"{key} · {action}")
    if all_available:
        action="Все оверлеи" if language=="ru" else "All overlays"
        parts.append(f"{OVERLAYS_SHORTCUT} · {action}")
    return "  |  ".join(parts)
