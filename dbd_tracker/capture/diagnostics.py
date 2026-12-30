"""Offline developer probe. No database, screenshots, OCR or overlay changes.

Run from the repository root:
  python -m dbd_tracker.capture.diagnostics --seconds 60
  python -m dbd_tracker.capture.diagnostics --seconds 60 --background
  python -m dbd_tracker.capture.diagnostics --replay --seconds 3
"""
import argparse
import ctypes
from dataclasses import asdict
import json
import math
import multiprocessing
import sys
import time

from dbd_tracker.capture.backends.wgc import WGCBackend
from dbd_tracker.capture.backends.gdi import GDIBackend
from dbd_tracker.capture.frame import WindowTarget
from dbd_tracker.capture.replay import ReplayBackend
from dbd_tracker.capture.resources import ResourceSampler
from dbd_tracker.capture.service import CaptureService, CaptureStatus
from dbd_tracker.capture.window_manager import Selection, WindowManager, WindowStatus


def report(service, elapsed, *, final=False, resources=None):
    metrics = asdict(service.metrics())
    frame = service.buffer.latest()
    result = {
        "elapsed_seconds": round(elapsed, 2),
        "final": final,
        "status": service.status.value,
        "resolution": list(frame.resolution) if frame else None,
        "buffer_frames": service.buffer.size,
        "buffer_bytes": service.buffer.bytes_retained,
        **metrics,
        **(resources or {}),
    }
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Experimental capture diagnostics (no image files)")
    parser.add_argument("--seconds", type=float, default=60.)
    parser.add_argument("--fps", type=float, default=12.)
    parser.add_argument("--backend", choices=("wgc", "gdi", "legacy-wgc"), default="wgc")
    parser.add_argument("--background", action="store_true", help="Allow capture of the verified non-minimized game window")
    parser.add_argument("--fault-after", type=float, help="Terminate only this probe's native capture child after N seconds; verify recovery")
    parser.add_argument("--replay", action="store_true", help="Synthetic pixels; not an OS capture or performance benchmark")
    args = parser.parse_args(argv)
    if not math.isfinite(args.seconds) or not 1 <= args.seconds <= 28800:
        parser.error("--seconds must be between 1 and 28800")
    if not math.isfinite(args.fps) or not 1 <= args.fps <= 30:
        parser.error("--fps must be between 1 and 30")
    if args.fault_after is not None and (args.replay or args.backend=="legacy-wgc" or not math.isfinite(args.fault_after)
            or not 1 <= args.fault_after <= args.seconds-5):
        parser.error("--fault-after requires a persistent native backend and at least five seconds for recovery")
    if args.replay:
        target = WindowTarget(1, 1, (0, 0, 1920, 1080))
        selected = Selection(WindowStatus.AVAILABLE, target)
        manager = WindowManager(lambda: selected, lambda _: selected)
        rgb = bytes([120]) * target.byte_count
        factory = lambda: ReplayBackend([rgb], repeat=True)
    else:
        if sys.platform != "win32":
            parser.error("WGC requires Windows; use --replay for a synthetic test")
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            pass
        if args.backend == "gdi" and args.background:
            parser.error("The GDI fallback is foreground-only")
        manager = WindowManager(allow_background=args.background)
        if args.backend == "legacy-wgc":
            from dbd_tracker.capture.legacy_probe import LegacyWGCProbe
            factory = lambda: LegacyWGCProbe(background=args.background)
        else:
            backend = WGCBackend if args.backend == "wgc" else GDIBackend
            factory = lambda: backend(fps=args.fps)

    print(json.dumps({"backend": "replay" if args.replay else args.backend}), flush=True)
    service = CaptureService(manager, factory, fps=args.fps)
    started = time.monotonic()
    result = None
    closed = False
    sampler = ResourceSampler()
    resources = sampler.sample()
    service.start()
    fault = None
    recovered = None
    try:
        next_report = started
        while time.monotonic() - started < args.seconds:
            now = time.monotonic()
            resources = sampler.sample()
            if args.fault_after is not None and fault is None and now-started >= args.fault_after and service.status==CaptureStatus.RUNNING:
                # These are children launched by this exact diagnostic process.
                # Never inspect or terminate the DBD process or arbitrary PIDs.
                for child in multiprocessing.active_children():
                    if child.name != "dbd-"+args.backend:
                        continue
                    try:
                        pid=child.pid
                        count=service.metrics().captured_frames
                        child.terminate()
                        fault=(pid,count,now)
                        print(json.dumps({"fault_injected":True,"worker_pid":pid,"frames_before":count}),flush=True)
                    except (OSError, ValueError, AssertionError):
                        continue
                    break
            if fault and recovered is None and service.status==CaptureStatus.RUNNING and service.metrics().captured_frames>fault[1] and service.metrics().recoveries:
                for child in multiprocessing.active_children():
                    if child.name=="dbd-"+args.backend and child.pid!=fault[0]:
                        recovered=now-fault[2]
                        print(json.dumps({"fault_recovered":True,"new_worker_pid":child.pid,"recovery_seconds":round(recovered,3)}),flush=True)
                        break
            if now >= next_report:
                report(service, now - started, resources=resources)
                next_report = now + 5.
            if service.status == CaptureStatus.FAILED:
                break
            time.sleep(.1)
    except KeyboardInterrupt:
        pass
    finally:
        result = report(service, time.monotonic() - started, final=True, resources=sampler.sample())
        closed = service.close()
        remaining = sampler.sample()["child_processes"]
        print(json.dumps({"clean_shutdown": closed, "remaining_child_processes": remaining}), flush=True)
    if args.fault_after is not None and recovered is None:
        print(json.dumps({"fault_recovered":False,"fault_injected":fault is not None}),flush=True)
    return 0 if closed and not remaining and result["captured_frames"] > 0 and (args.fault_after is None or recovered is not None) else 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
