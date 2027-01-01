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

## Production candidate (0.17.7)

Install the official Windows installer and use the DBD Tracker (Qt) Start menu shortcut. Alternatively, launch the candidate using `python tracker.py --qt-ui` (or installed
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

## Migration coverage and remaining acceptance checks

The Qt release includes the existing personal statistics, character usage, map
results, play sessions, killer matchups, heatmap and encounter graph through
the same domain calculators, plus backup/restore, ZIP transfer, reference and
artwork import, corrections, recognition queue attachment and timeline feedback.
The old GUI remains supported as an explicit fallback. The new interface does
not add gameplay events or new overlay types.

Automated Windows verification exercises a temporary real SQLite profile, all
nine workspaces, secondary analytical workspaces, review edits and undo, archive
round-trip, synthetic rendering of the three overlay kinds, filtered paging over
50,000 matches, 150% and 200% offscreen scaling, and the frozen installer.

For live acceptance, run both lobby roles, a complete match in each role, F9,
automatic capture, map confirmation, actual hook transitions and Twitch position
tracking. Check DPI on each monitor, 100/150/200%, foreground loss and recovery,
and long-running capture. Record recognition failures rather than masking them.
Do not declare the migration complete or remove the old GUI based on offscreen
tests alone.
