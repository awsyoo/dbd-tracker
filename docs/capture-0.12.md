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

Existing GUI callers are left on their current path until the native backend
has been validated on Windows. The new package contains independent discovery adapted from the existing
selector; the legacy application entry points remain unchanged while the new
backend is tested. The new path additionally requires a verified game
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

