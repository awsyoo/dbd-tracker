"""Global Windows shortcuts. Register independently; no game input injection."""
from contextlib import contextmanager

CAPTURE_ID=1
OVERLAYS_ID=2
MAP_ID=3
CALIBRATION_ID=4
CALIBRATION_SHORTCUT="Ctrl+Alt+C"
MAP_SHORTCUT="Ctrl+Alt+M"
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
        yield frozenset(registered)
    finally:
        for ident in sorted(registered):
            user32.UnregisterHotKey(None,ident)


def map_hint(language, map_available=True, all_available=False):
    if map_available:
        action="Скрыть / показать" if language=="ru" else "Show / hide"
        return f"{MAP_SHORTCUT} · {action}"
    if all_available:
        action="Все оверлеи" if language=="ru" else "All overlays"
        return f"{OVERLAYS_SHORTCUT} · {action}"
    return ""
