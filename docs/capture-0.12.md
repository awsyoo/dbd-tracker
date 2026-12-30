# Capture architecture: 0.12.x

The migration is incremental. Keep `main` and existing releases working until
the Windows acceptance gates pass. The application currently has a demand-driven
`CaptureBroker`, a persistent GDI worker and a separate one-shot WGC path for
background Twitch scans. F9 and the automatic scoreboard monitor bypass the
broker. No recognition algorithms or history schema are to change.

## Milestones

| Target | Scope |
| --- | --- |
| 0.12.0 | Independent window selection, immutable frame model, bounded latest-frame buffer, capture supervisor, replay and unit tests |
| 0.12.1 | Persistent exact-HWND Windows Graphics Capture, native child isolation, measured fallback policy |
| 0.12.2 | Switch F9, auto-record and maps, preserving important snapshots |
| 0.12.3 | Switch timers, timeline, Twitch and phase detection |
| 0.12.4 | Watchdog, diagnostics/settings, performance tuning |
| 0.12.5 | Windows regression and eight-hour soak; remove legacy paths |

The version number describes the target milestone, not a released build.

## 0.12.0 contracts

- `WindowManager` returns a verified window snapshot with HWND, process ID,
  client bounds and availability. A minimized or unverified window cannot
  produce frames; background access is explicit. Screen coordinates can be
  negative. Geometry/identity changes invalidate the old generation.
- `CaptureBackend` opens one target, returns fresh RGB pixels (or no frame)
  within the requested timeout, and closes within a bounded time. Native
  implementations must isolate potentially hanging operations in a child
  process. No game memory, injection or arbitrary desktop capture.
- `CaptureService` runs outside Tk and OCR. It polls for the selected target,
  maintains one backend session, enforces freshness, drops outdated frames,
  and retries errors with backoff. The initial capture frequency is 12 FPS.
- `FrameBuffer` holds at most three immutable frames, with an additional byte
  budget. Consumers request the latest frame after their last sequence and
  can retain an immutable reference for an important screenshot. No per-module
  capture, work queue, disk writes, or global capture lock in the new core.
- Timestamp both monotonic nanoseconds (freshness, ordering) and UTC epoch
  nanoseconds (diagnostics); do not infer liveness from image contents.
- A stop or target change immediately invalidates the buffer. Consumers
  cannot receive frames from the previous target or a stale session.
- Replay uses generated test pixels, and never captures a real window.

## Integration and acceptance

The development branch routes the GUI consumers through one CaptureService and
CaptureAdapter: F9, automatic scoreboard capture, maps, timers, timeline, phase
detection and Twitch. Legacy standalone helpers remain available for compatibility
until the Windows acceptance gate; the GUI does not call them for capture.
The capture settings use the existing configuration format with new optional
fields, and the match database schema is unchanged. The selected candidate is
WGC, with background capture disabled by default; enable it explicitly as needed.
F9 pins a fresh immutable snapshot at the key event or requests the next frame
from the same verified target, and never waits behind recognition. A bounded
manual inbox refuses new requests when full rather than silently discarding
already accepted snapshots. The independent watchdog interrupts an overdue
native worker; only the supervisor reopens sessions. The new path additionally requires a verified game
executable and process identity; access denied is not a reason to capture
another window.

Validate tests for bounded buffering, freshness, target changes, idle/minimized
windows, recovery after read failure and clean shutdown. Native Windows tests
must cover fullscreen/borderless, two monitors, negative coordinates, Alt+Tab,
minimize/restore, resized and recreated windows, process crash and forced hang,
plus a stationary lobby. Compare capture FPS, p50/p95 latency, memory, CPU and
child process count with 0.11.11 before selecting a default backend. Existing
configuration and database must remain untouched. Run the eight-hour soak after
all consumers are migrated. Do not publish a stable release before acceptance.

## Experimental WGC backend (0.12.1 candidate)

The development branch has a persistent `WindowsCapture` session scoped to
one exact HWND, isolated in a spawned child. The parent requests small metadata
messages and reads a single bounded shared memory slot; the child never waits
on interprocess locks. An unresponsive process is terminated before another
session can start. Callback timestamps are monotonic and epoch nanoseconds.
Only callback delivery, not differences between pixels, determines freshness.

The explicit GDI candidate uses foreground-only PrintWindow on the verified
client window, isolated in a child process; it rejects blank results and
checks window identity and geometry before and after capture. It does not
read the desktop. PrintWindow may return blank content for a DirectX game;
its real reliability must be measured before enabling automatic fallback.
Desktop Duplication captures the complete desktop output, not a specific
window, and a screen-region ImageGrab can include unrelated windows. Neither
is accepted as a fallback under the window-isolation requirement. See the
[Desktop Duplication API documentation](https://learn.microsoft.com/en-us/windows/win32/direct3ddxgi/desktop-dup-api)
and [PrintWindow documentation](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-printwindow).

### Developer probe

From the project's root with the existing Python environment:

```powershell
python -m dbd_tracker.capture.diagnostics --backend wgc --seconds 60
python -m dbd_tracker.capture.diagnostics --backend wgc --seconds 60 --background
python -m dbd_tracker.capture.diagnostics --backend gdi --seconds 60
```

Start the first command, switch to DBD, move or resize it, Alt+Tab, minimize and
restore it; repeat with background capture explicitly enabled. The JSON output
reports status, actual recent FPS, capture-to-publication p50/p95 latency from
a bounded 240-frame sample, buffer bytes, supervisor-rejected frames and
recovery attempts. These are not actual native dropped-frame counts, overall
application FPS or full process memory. No screenshots or database files are
created by the probe. Ctrl+C stops it. An exit code of 1 indicates no published
frames or unsuccessful cleanup. To check core behavior on a non-Windows machine:

```bash
python -m unittest discover -s tests -p "test_capture*.py" -v
python -m dbd_tracker.capture.diagnostics --replay --seconds 3
```

Synthetic replay and mocked WGC callbacks do not validate real WGC driver
behavior. Even if CI passes, measure actual WGC availability with this probe
on the target PC before merging the integrated branch. Compare against the same
window/resolution using the old path and measure process CPU/RSS separately.
For an eight-hour capture-only soak use --seconds 28800; also run the full GUI
with all modules enabled for eight hours. Record memory, CPU, child count,
frame freshness, F9 and auto-record outcomes, and recovery after terminating
the capture child. Inspect settings and health logs for missed or refused
requests; exercise window close/reopen, minimize/restore, resolution changes
and Alt+Tab. Verify the existing match database and settings on a test copy.
Synthetic unit tests cannot substitute for this acceptance test.

No release version was incremented: merging into main triggers release
automation. Milestones 0.12.0 through 0.12.4 have implementation in this branch;
0.12.5 is blocked on real Windows/game acceptance and measurements. Do not
remove compatibility paths or publish the branch as stable until then.
