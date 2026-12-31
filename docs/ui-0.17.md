# 0.17.0 technology gate: Qt Widgets

This is an experimental interface, not the replacement of the production UI.
It deliberately does not start capture, OCR, Twitch, overlays, SQL, Google
Sheets, or load a real profile. The production entry point is unchanged.

Run with Python 3.12:

    python -m pip install -r requirements.txt -r requirements-qt.txt
    python tracker.py --qt-preview

The Windows installer should also accept:

    DBDTracker.exe --qt-preview
    DBDTracker.exe --qt-self-test

Current scope: original dark theme, sidebar, overview, paged QAbstractTableModel,
isolated service contract, synthetic 50,000-row history, role/query filters,
bounded worker queue and stale-result rejection, language switch, keyboard
navigation, and collapsible sidebar. No gameplay events are generated.

Gate before continuing:
- Windows tests, Qt smoke checks and frozen executable smoke pass.
- Manually compare real Windows at 100%, 150% and 200% DPI, verify responsiveness,
  keyboard focus, tray/overlay interaction later, and measure package size.
- Existing runtime and profile remain unchanged.
- Production services must be separated from the legacy Tk UI before replacing
  it; no dual Tk/Qt event loops and no duplicate capture/timers.
- Do not claim 0.17 migration complete until feature parity, actual games,
  edit protection, persistence, updates and notification integration are checked.

## Production candidate (unmerged)

Launch the candidate using `python tracker.py --qt-ui` (or installed
`DBDTracker.exe --qt-ui`). The prior Tk interface is still the default;
`--legacy-ui` explicitly selects it. Only one instance owns the profile and
the hotkeys. The new core scheduler is independent of Qt and sends native
presentation frames through a bounded, coalescing portal.

The nine Qt workspaces now use the real application-services adapter. Retained
review drafts preserve expected revisions and original perk crops, history
edits use the existing baseline-aware Store, live and historical events come
only from persisted timeline data, and the same three overlay components make
decisions using the common game state. Test mode never writes matches.

A production candidate is not yet a full parity certification. Validate
the Windows installer, native physical/DPI alignment, both DBD lobby roles,
F9 and game-state/recovery behavior, the existing legacy advanced views,
full real-profile migration and performance before making Qt the default.
