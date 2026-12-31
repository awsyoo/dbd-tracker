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
