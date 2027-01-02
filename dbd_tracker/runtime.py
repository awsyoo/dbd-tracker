"""Own the existing capture, state, recognition, storage and overlay pipeline.

The presentation frontend supplies only a presentation boundary and consumes serializable
snapshots. No page, dialog or Tk interpreter owns these workers.
"""
from dataclasses import asdict, replace
from datetime import datetime
import ctypes
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import queue
import sqlite3
import sys
import threading
import time

from dbd_tracker import tracker as domain
from dbd_tracker.runtime_scheduler import RuntimeScheduler
from dbd_tracker.overlay_portal import OverlayPortal
from dbd_tracker.capture.adapter import CaptureAdapter
from dbd_tracker.capture.service import CaptureService
from dbd_tracker.capture.window_manager import WindowManager
from dbd_tracker.capture.backends.wgc import WGCBackend
from dbd_tracker.capture.backends.gdi import GDIBackend
from dbd_tracker.recognition.pipeline import RecognitionPipeline
from dbd_tracker.game_state.engine import GameStateEngine
from dbd_tracker.game_state.adapters import StateBridge
from dbd_tracker.game_state import events as state_events
from dbd_tracker.game_state.models import RecognitionStatus, SaveStatus
from dbd_tracker.game_state.observations import FrameStamp, FrameTime
from dbd_tracker.map_overlay import OverlayController, region
from dbd_tracker.hook_timers import TimerController, HudProfile
from dbd_tracker.lobby_streamers import StreamerController
from dbd_tracker.timeline_capture import TimelineController
from dbd_tracker.game_phase import PhaseController
from dbd_tracker.overlays import OverlayManager
from dbd_tracker.overlays.components.map_overlay import MapComponent
from dbd_tracker.overlays.components.hook_timers import TimerComponent
from dbd_tracker.overlays.components.twitch_overlay import TwitchComponent
from dbd_tracker.auto_record import MatchScreenMonitor, ScoreboardSnapshot
from dbd_tracker.storage.recognition_queue import PersistentInbox, encode_image, decode_image, bind_live
from dbd_tracker.storage.export_queue import ExportQueue
from dbd_tracker.storage.backup import daily
from dbd_tracker.notifications import Notifications
from dbd_tracker.calibration import CalibrationStore

LOG = logging.getLogger("dbd_tracker.runtime")


class CoreRuntime:
    def __init__(self, cfg, store, data, config_path, *, portal=None, screen_size=lambda: (1920, 1080),
                 register_hotkeys=True):
        self.cfg = dict(cfg)
        self.store, self.data, self.config_path = store, Path(data), Path(config_path)
        self.calibration=CalibrationStore(self.data/"calibration.json")
        self._calibration_lock=threading.Lock()
        self._calibration_frame=None
        self.portal = portal or OverlayPortal()
        self.stop = threading.Event()
        self.events = queue.Queue()
        self.map_updates = queue.Queue()
        self.ui_events = queue.Queue()
        self.manual_lock = threading.Lock()
        self.recognition_reset = threading.Event()
        self.jobs = store.capture_queue()
        self.exports = ExportQueue(store.path)
        self.register_hotkeys = register_hotkeys
        self._workers = []
        self._controllers = []
        self._started = False
        self._closed = False
        self._close_lock=threading.Lock()
        self._close_done=threading.Event()
        self._capture_thread=None
        self.status = "starting"
        self.revision = 0
        self.last_error = ""
        self._snapshot_lock = threading.Lock()
        self._snapshot = {"status": "starting", "revision": 0}
        self._last_health = 0.
        self._last_rejected = 0
        self.catalog_status="idle"
        self.catalog_request=threading.Event()
        self.notices = Notifications(self.data / "notifications.json")
        self.scheduler = RuntimeScheduler(screen_size)

    def start(self):
        try:
            self.scheduler.submit(self._start).result(timeout=45)
        except Exception:
            self.close()
            raise

    def _own(self, controller):
        self._controllers.append(controller)
        return controller

    def _start(self):
        if self._started or self.stop.is_set():
            return
        self.data.mkdir(parents=True, exist_ok=True)
        if not LOG.handlers and self.register_hotkeys:
            handler = RotatingFileHandler(self.data / "runtime.log", maxBytes=512*1024,
                                          backupCount=2, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            LOG.addHandler(handler)
            LOG.setLevel(logging.INFO)
            LOG.propagate = False
        self.jobs.recover()
        self.exports.recover()
        cfg, root, data = self.cfg, self.scheduler, self.data
        capture_settings = domain.normalize_capture(cfg.get("capture"))
        self.capture_settings = capture_settings
        backend = WGCBackend if capture_settings["backend"] == "wgc" else GDIBackend
        def background_allowed():
            return capture_settings["backend"] == "wgc" and (
                domain.normalize_capture(cfg.get("capture"))["background"] or
                (self.streamers.settings.enabled and self.streamers.settings.background_capture))
        manager = WindowManager(allow_background=background_allowed)
        self.capture = CaptureService(manager, lambda: backend(fps=capture_settings["fps"]), fps=capture_settings["fps"])
        self.recognition = self._own(RecognitionPipeline())
        self.captures = self._own(CaptureAdapter(self.capture, processor=self.recognition.frames))
        self.engine = GameStateEngine()
        self.bridge = StateBridge(self.engine)
        pool = self.recognition.live_ocr
        blocked = self.stop.is_set
        self.overlay = self._own(OverlayController(root, data, self.foreground, blocked, self.captures, pool))
        self.timers = self._own(TimerController(root, data, self.foreground, blocked, self.captures))
        self.timers.portrait_detector = self.recognition.portraits
        # State templates are shipped by the application, not captured from
        # arbitrary user portraits during calibration.
        self.recognition.portraits.set_references({})
        self.streamers = self._own(StreamerController(root, data,
            lambda: self.captures.find_window(require_foreground=False), blocked, domain.CHARACTERS,
            lambda: cfg.get("my_nickname", ""), self.store.encounter_counts, self.store.remember_twitch,
            self.captures, ocr_pool=pool, window_capture=self.captures.background_capture,
            foreground=self.captures.is_foreground))
        self.timeline = self._own(TimelineController(root, self.store.path, data/"overlays"/"models",
            self.foreground, blocked, lambda: cfg.get("timeline_enabled", False),
            lambda: list(self.timers._profiles().values()), lambda: self.overlay.settings.game_language,
            self.captures, pool))
        self.timeline.portrait_detector = self.recognition.portraits
        self.timeline.trusted_profile = lambda: self.timers._profiles().get(self.timers.active)
        self.phases = self._own(PhaseController(root, data/"overlays"/"models",
            self.foreground, blocked, lambda: True, lambda: list(self.timers._profiles().values()),
            lambda: self.overlay.settings.game_language, self.captures, self.recognition.phase_ocr, bridge=self.bridge))
        self.phases.portrait_detector = self.recognition.portraits
        self.phases.map_detector = self.recognition.maps
        self.phases.scoreboard_detector = self.recognition.scoreboard
        for controller in (self.timers,self.timeline,self.streamers,self.phases):
            controller.calibration=self.calibration
        self.recognition.scoreboard.calibration=self.calibration
        for controller in (self.overlay, self.timers, self.timeline, self.streamers):
            controller.state_bridge = self.bridge
            controller.phase = self.bridge.current
        for name, controller in (("maps", self.overlay), ("timers", self.timers),
                ("streamers", self.streamers), ("timeline", self.timeline), ("phase", self.phases)):
            controller.capture_interval = lambda name=name: domain.capture_interval(cfg, name)
        self.overlay.map_hint = self.timeline.map_hint = self.bridge.map_hint
        self.phases.track_maps = lambda: cfg.get("map_tracking_enabled", True)
        self.timers.portrait_tracking = lambda: self.timers.settings.enabled or self.timeline.enabled()
        def persist_map(event):
            if isinstance(event, state_events.MapConfirmed) and event.match_id:
                session = self.engine.session(event.match_id)
                if session and session.map_id:
                    self.map_updates.put((session.match_id, session.map_id))
        self.engine.bus.subscribe(persist_map)
        self.manager = self._own(OverlayManager(root, self.engine, self.foreground, blocked))
        for name, component in (("maps", MapComponent(self.overlay,lambda:domain.language_of(cfg))),
                                ("timers", TimerComponent(self.timers)),
                                ("streamers", TwitchComponent(self.streamers))):
            self.manager.register(name, component, lambda _, name=name: self.portal.window(name))
        self.timers.overlay_managed = self.streamers.overlay_managed = True
        self.engine.bus.subscribe(self.manager.handle_event)
        self.engine.bus.subscribe(lambda event: self.timeline.sync_core_session()
            if isinstance(event, (state_events.MatchStarted, state_events.MatchEnded,
                                  state_events.MapConfirmed, state_events.GameStateChanged)) else None)
        self.engine.bus.subscribe(lambda event: self.timeline.apply_portraits(event)
            if isinstance(event, state_events.PortraitsConfirmed) else None)
        from dbd_tracker.map_overlay import TabRetry,DEFAULT_TAB_REGION
        tab_retry=TabRetry()
        def tab_active():return tab_retry.active(time.monotonic(),self.bridge.current()=="match" and self.foreground() is not None)
        def map_needed():
            if not cfg.get("map_tracking_enabled",True) or self.bridge.map_hint():return False
            target=self.foreground()
            if target is None:return False
            if tab_active():return self.calibration.absolute("map.tab",target.bbox) is not None
            phase=self.bridge.current();snap=self.engine.snapshot()
            if phase not in ("unknown","search","lobby","loading","match"):return False
            if phase=="match" and snap.session and time.monotonic()-snap.session.started_at>15:return False
            return self.calibration.absolute("map.intro",target.bbox) is not None
        def map_capture(key):
            from dbd_tracker.capture_broker import CaptureCancelled
            def crop(rect):
                box=self.calibration.absolute(key,rect)
                if box is None:raise CaptureCancelled("Map area not calibrated for this resolution")
                return box
            return self.captures.watch("map_watch",crop)
        self.monitor = self._own(MatchScreenMonitor(lambda: self.captures.watch("scoreboard_watch"),
            data/"overlays"/"models", lambda: self.overlay.settings.game_language,
            lambda: cfg.get("auto_record_matches", True),
            map_needed,
            lambda map_id, at, verified, exact: self.events.put(("map_evidence", map_id, at, verified, exact)),
            lambda at: self.bridge.map_for(at) if cfg.get("map_tracking_enabled", True) else "",
            self.stop, self.captures.monitor,
            capture_banner=lambda:map_capture("map.intro"),
            capture_tab=lambda:map_capture("map.tab"),
            tab_active=tab_active,
            tab_wide=lambda:False,
            tab_callback=lambda map_id,at,verified,exact:self.events.put(("map_evidence",map_id,at,verified,exact,"map_tab")),
            on_scoreboard=lambda at: self.events.put(("scoreboard_seen", at)),
            session_id=self.bridge.match_for, always_detect=True,
            ocr_pool=self.recognition.banner_ocr, title_ocr_pool=self.recognition.title_ocr))
        self.monitor.inbox = PersistentInbox(self.jobs, lambda snap: bool(
            (e := self.session_evidence(snap.at)) and e[0] == snap.match_id and e[2]))
        self.monitor.map_detector = self.recognition.maps
        self.monitor.scoreboard_detector = self.recognition.scoreboard
        self.monitor.calibration=self.calibration
        self.monitor.map_interval=lambda:domain.capture_interval(cfg,"maps")
        self.monitor.scoreboard_phase=lambda:self.bridge.current() if time.monotonic()-self.engine.snapshot().phase_at<15 else "unknown"
        def scoreboard_ready():
            from dbd_tracker.recognition.detectors.scoreboard import CalibratedScoreboard
            target=self.foreground()
            if target is None:return False
            l,t,r,b=target.bbox
            return CalibratedScoreboard.from_store(self.calibration,(r-l,b-t)) is not None
        self.monitor.scoreboard_ready=scoreboard_ready
        self._started = True
        self.exports.request("csv")
        if cfg.get("auto_sync_google") and cfg.get("spreadsheet_id"):
            self.exports.request("google")
        self.captures.start()
        self._spawn(self._recognition, "recognition")
        self._spawn(self._maintenance, "maintenance")
        self._spawn(self._catalog_worker, "catalog")
        for kind in ("csv", "google"):
            self._spawn(lambda kind=kind: self._export(kind), "export-"+kind)
        if self.register_hotkeys and sys.platform == "win32":
            self._spawn(self._hotkeys, "hotkeys")
        for component in (self.phases, self.timers, self.streamers, self.timeline, self.monitor, self.manager):
            component.start()
        self.status = "ready"
        self._publish()
        root.after(100, self._pump)

    def _spawn(self, callback, name):
        worker = threading.Thread(target=callback, name="dbd-"+name, daemon=True)
        self._workers.append(worker)
        worker.start()

    def foreground(self):
        target = self.captures.find_window(require_foreground=False)
        return target if target is not None and self.captures.is_foreground(target) else None

    def session_evidence(self, at):
        session = self.engine.at_capture(at)
        if session is None:
            return None
        verified = session.ended_sequence is None or session.start_sequence != session.ended_sequence
        return session.match_id, session.map_id, verified

    def _recognition(self):
        reader = None
        while not self.stop.is_set():
            job = None
            try:
                job = self.jobs.claim()
                if job is None:
                    self.stop.wait(.2)
                    continue
                started = time.perf_counter()
                if reader is None or self.recognition_reset.is_set():
                    self.recognition_reset.clear()
                    reader = domain.Reader(dict(self.cfg),calibration=self.calibration)
                self.store.load_references(reader.references)
                image = decode_image(self.jobs.image(job.id))
                rows = self.recognition.run_retained(lambda: reader.read(image))
                preview = encode_image(reader.review_image) if reader.review_image is not None else None
                reader.review_image = None
                payload = json.dumps([asdict(r) for r in rows], ensure_ascii=False, default=lambda v: v.item())
                actual = self.jobs.get(job.id)
                ready = actual.automatic and actual.verified and domain.auto_record_ready(
                    rows, self.cfg["my_nickname"], reader.layout_verified)
                self.jobs.record_result(job.id, payload, reader.layout_verified, preview, auto_commit=ready)
                if ready:
                    self.save_capture(job.id, rows)
                else:
                    self.events.put(("queue_review", job.id, actual.automatic, actual.session_id))
                self.captures.monitor.scan("scoreboard", (time.perf_counter()-started)*1000)
            except Exception as exc:
                LOG.exception("Recognition job failed")
                if job:
                    try:
                        self.jobs.fail(job.id, str(exc))
                    except sqlite3.Error:
                        LOG.exception("Could not persist recognition failure")
                    self.events.put(("queue_failed", job.id, str(exc)[:200], job.session_id))
                reader = None
                self.stop.wait(.25)

    def save_capture(self, job_id, rows, *, map_id=None, map_manual=False, manual=False, expected=None, learning=()):
        try:
            mid, added = self.store.save_capture(job_id, rows, self.cfg["my_nickname"], map_id=map_id,
                manual=manual, map_manual=map_manual, google=self.cfg.get("auto_sync_google", False),
                learning=learning, expected=expected)
            job = self.jobs.get(job_id)
            self.events.put(("queue_saved", job_id, job.session_id, mid, added))
            try:
                self.store.remember_twitch(self.streamers.recent_candidates())
            except (sqlite3.Error, ValueError):
                LOG.warning("Could not retain Twitch candidates")
            return mid, added
        except Exception as exc:
            if not manual:
                try:
                    self.jobs.fail(job_id, str(exc))
                except sqlite3.Error:
                    LOG.exception("Could not persist save failure")
            self.events.put(("queue_save_failed", job_id, str(exc)[:200]))
            if manual:
                raise
            return None

    def _maintenance(self):
        imported = False
        last_daily = None
        while not self.stop.is_set():
            try:
                bind_live(self.jobs, self.session_evidence)
                self.store.link_finished_timelines(self.cfg["my_nickname"])
                while True:
                    try:
                        session_id, map_id = self.map_updates.get_nowait()
                    except queue.Empty:
                        break
                    try:
                        _, changed = self.store.fill_detected_map(domain.session_fingerprint(session_id), map_id)
                        if changed:
                            if self.cfg.get("auto_sync_google", False):
                                self.exports.request("google")
                            self.events.put(("storage_changed",))
                    except Exception:
                        self.map_updates.put((session_id, map_id))
                        raise
                if not imported:
                    self.store.add_references(domain.PerkReferences())
                    imported = True
                today = datetime.now().astimezone().date()
                if last_daily != today:
                    daily(self.store.path, self.store.storage_setting("backup_keep", 7))
                    self.jobs.prune(self.store.storage_setting("capture_days", 7))
                    last_daily = today
            except Exception:
                LOG.exception("Storage maintenance failed")
                self.stop.wait(2)
            self.stop.wait(.5)

    def _catalog_worker(self):
        next_check = 0.
        while not self.stop.is_set():
            manual=self.catalog_request.is_set()
            now=time.monotonic()
            if manual or (self.cfg.get("auto_check_catalog",True) and now>=next_check):
                self.catalog_request.clear()
                next_check=now+6*60*60
                self.events.put(("catalog_status","checking"))
                try:
                    document,changed=domain.catalog_updates.check(domain.CATALOG_PATH,domain.CATALOG_CACHE,domain.CATALOG)
                    self.events.put(("catalog_status",("restart_required: " if changed else "current: ")+str(document["revision"])))
                except Exception as exc:
                    self.events.put(("catalog_status","error: "+str(exc)[:120]))
            self.stop.wait(.5)

    def check_catalog(self):
        self.catalog_request.set()

    def _export(self, kind):
        while not self.stop.is_set():
            try:
                revision = self.exports.claim(kind)
                if revision is None:
                    self.stop.wait(.5)
                    continue
                try:
                    if kind == "csv":
                        self.store.export(self.data, domain.language_of(self.cfg))
                    else:
                        domain.sync_google(self.store, dict(self.cfg))
                    self.exports.finish(kind, revision)
                    self.events.put(("export_done", kind, "", True))
                except Exception as exc:
                    self.exports.finish(kind, revision, exc)
                    self.events.put(("export_done", kind, str(exc)[:200], False))
            except Exception:
                LOG.exception("Export failed")
                self.stop.wait(2)

    def _hotkeys(self):
        from ctypes import wintypes
        u = ctypes.windll.user32
        from dbd_tracker.hotkeys import registered_hotkeys, active_map_shortcut, CAPTURE_ID, OVERLAYS_ID, MAP_ID, MAP_FALLBACK_ID, CALIBRATION_ID
        with registered_hotkeys(u,calibration=True) as registered:
            if CAPTURE_ID not in registered:
                self.events.put(("error", "F9 unavailable"))
            if OVERLAYS_ID not in registered:
                self.events.put(("error", "F10 unavailable"))
            self.events.put(("map_hotkeys", active_map_shortcut(registered), OVERLAYS_ID in registered))
            for msg in domain.hotkey_messages(u, self.stop, wintypes.MSG()):
                if msg.message != 0x0312 or msg.wParam not in registered:
                    continue
                if msg.wParam == CAPTURE_ID:
                    if not self.manual_lock.acquire(blocking=False):
                        self.events.put(("error", "F9 capture already in progress"))
                        continue
                    try:
                        request = self.captures.begin_key()
                        self._capture_thread=threading.Thread(target=self._capture_key,args=(request,),daemon=True,
                                                              name="dbd-f9-capture")
                        self._capture_thread.start()
                    except Exception as exc:
                        self.manual_lock.release()
                        self.events.put(("error", str(exc)))
                elif msg.wParam == OVERLAYS_ID:
                    self.events.put(("overlay_toggle",))
                elif msg.wParam in (MAP_ID, MAP_FALLBACK_ID):
                    self.events.put(("map_toggle",))
                elif msg.wParam == CALIBRATION_ID:
                    try:
                        image=self.captures.calibration_image(self.foreground())
                        with self._calibration_lock:self._calibration_frame=image.copy()
                        self.events.put(("calibration_captured",))
                    except Exception as exc:self.events.put(("error",str(exc)))

    def _capture_key(self, request):
        try:
            if self.stop.is_set():
                return
            started = time.perf_counter()
            frame = self.captures.key_frame(request)
            at = FrameTime(FrameStamp.from_frame(frame))
            image = frame.image()
            from dbd_tracker.recognition.detectors.scoreboard import CalibratedScoreboard
            if CalibratedScoreboard.from_store(self.calibration,image.size) is None:
                raise ValueError("Сначала настройте итоговую таблицу в Калибровке / Calibrate the scoreboard first.")
            self.captures.monitor.capture("scoreboard", False, (time.perf_counter()-started)*1000)
            map_id = self.bridge.map_for(at) if self.cfg.get("map_tracking_enabled", True) else ""
            if not self.monitor.inbox.offer_manual(ScoreboardSnapshot(image, at, map_id, self.bridge.match_for(at))):
                raise RuntimeError("Capture could not be committed")
            self.events.put(("manual_captured",))
        except Exception as exc:
            self.events.put(("error", str(exc)))
        finally:
            self.manual_lock.release()

    def _notify(self, code, **params):
        try:
            self.notices.post(code, **params)
        except ValueError:
            pass

    def _dispatch(self, event):
        kind, *args = event
        if kind == "map_evidence":
            if self.cfg.get("map_tracking_enabled", True):
                self.bridge.map_observation(args[0], args[1], args[2], args[4] if len(args)>4 else "map_watch", args[3])
        elif kind == "scoreboard_seen":
            self.bridge.scoreboard(args[0])
        elif kind == "overlay_toggle":
            self.manager.toggle_visibility()
        elif kind == "map_toggle":
            self.manager.toggle_map_visibility()
        elif kind == "map_hotkeys":
            self.manager.set_map_hotkeys(*args)
            if not args[0]:self._notify("map_hotkey_error")
        elif kind == "queue_review":
            job, automatic, session = args
            self.engine.update_session(session, recognition=RecognitionStatus.COMPLETE, save=SaveStatus.REVIEW)
            self.status = "review"
            if not automatic:
                self.ui_events.put(("review", job))
            self.revision += 1
        elif kind == "queue_saved":
            job, session, mid, added = args
            self.engine.update_session(session, recognition=RecognitionStatus.COMPLETE, save=SaveStatus.SAVED)
            self._notify("match_saved" if added else "match_duplicate")
            self.status = "saved"
            self.revision += 1
        elif kind == "queue_failed":
            self.engine.update_session(args[2], recognition=RecognitionStatus.ERROR)
            self._notify("recognition_error")
            self.status = "error"
            self.last_error = args[1]
            self.revision += 1
        elif kind in ("error", "queue_save_failed"):
            self.status = "error"
            self.last_error = str(args[-1])
            self.revision += 1
        elif kind == "catalog_status":
            self.catalog_status=args[0]
            self.revision+=1
        elif kind == "storage_changed":
            self.revision += 1
        elif kind == "manual_captured":
            self.status = "captured"
        elif kind == "calibration_captured":
            self.ui_events.put(("calibration_captured",None))
        elif kind == "export_done":
            if not args[2]:
                self.last_error = args[1]
                self._notify("csv_error" if args[0] == "csv" else "sync_error")
            elif args[0] == "google":
                self._notify("sync_success")

    def _pump(self):
        if self.stop.is_set():
            return
        try:
            self.captures.prune()
            self.bridge.capture_status(self.capture)
            deadline = time.monotonic() + .025
            for _ in range(64):
                if time.monotonic() >= deadline:
                    break
                try:
                    event = self.events.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._dispatch(event)
                except Exception:
                    LOG.exception("Core event failed: %s", event[0])
            self._publish()
            if time.monotonic() - self._last_health > 30:
                self._last_health = time.monotonic()
                LOG.info("heartbeat phase=%s status=%s queue=%s capture=%s",
                    self.bridge.current(), self.status, self.events.qsize(), self.capture.status.value)
        except Exception as exc:
            LOG.exception("Core pump failed")
            self.last_error = str(exc)[:180]
        finally:
            if not self.stop.is_set():
                self.scheduler.after(100, self._pump)

    def _publish(self):
        snap = self.engine.snapshot()
        session = snap.session
        rows = [asdict(row) for row in self.streamers.journal.rows]
        data = {"status": self.status, "revision": self.revision, "phase": self.bridge.current(),
                "map_id": session.map_id if session else "", "capture": self.capture.status.value,
                "capture_metrics": asdict(self.capture.metrics()), "recognition": self.recognition.stats(), "portrait_validation": self.engine.portrait_stats(),
                "phase_error": self.phases.error, "map_ocr_error": self.monitor.map_error,
                "map_capture_error":self.monitor.map_capture_error,"map_last_read":self.monitor.last_map_read,
                "overlays": self.manager.diagnostics(), "timers_status": self.timers.status,
                "twitch_status": self.streamers.status, "twitch_rows": rows,
                "twitch_lobby_role": self.streamers.journal.role if self.streamers.journal.active and snap.phase.value=="lobby" and snap.pending.value in ("unknown","lobby") and self.streamers.lobby_epoch==snap.lobby_epoch else "",
                "twitch_lobby_reason": self.streamers.journal.reason,
                "timeline_status": self.timeline.live_status(diagnostics=False)["status"],
                "timeline_session": self.timeline.live_status(diagnostics=False)["session_id"],
                "error": self.last_error, "catalog":self.catalog_status, "notifications": self.notices.unread}
        with self._snapshot_lock:
            self._snapshot = data

    def snapshot(self):
        from copy import deepcopy
        with self._snapshot_lock:
            return deepcopy(self._snapshot)

    def settings(self):
        return self.scheduler.submit(lambda: {
            "config": dict(self.cfg), "maps": asdict(self.overlay.settings),
            "timers": asdict(self.timers.settings), "streamers": asdict(self.streamers.settings)
        }).result(timeout=8)

    def apply_config(self, values):
        def apply():
            updated = {**self.cfg, **values}
            updated = domain.validate_settings(updated, home=self.config_path.parent)
            domain.save_config(updated, self.config_path)
            self.cfg.clear()
            self.cfg.update(updated)
            self.timeline.sync_enabled()
            self.recognition_reset.set()
            self.revision += 1
            self._notify("settings_saved")
            if updated.get("auto_sync_google"):
                self.exports.request("google")
            return True
        return self.scheduler.submit(apply).result(timeout=8)

    def apply_overlay(self, name, values):
        def apply():
            controller = {"maps": self.overlay, "timers": self.timers, "streamers": self.streamers}[name]
            allowed = {
                "maps": {"enabled","automatic","opacity","size","x","y","monitor","selected","game_language","intro_region","tab_region"},
                "timers": {"ds","endurance","revive_endurance","delay","scale","opacity"},
                "streamers": {"enabled","show_offline","language","provider","badge_scale","background_capture","client_id","nickname_tolerance"},
            }[name]
            if not set(values) <= allowed:
                raise ValueError("Invalid overlay setting")
            # Validate the UI's typed values at the storage boundary too.
            old = controller.settings
            proposed = replace(old, **values)
            if name == "maps":
                if not 0 <= proposed.x <= 1 or not 0 <= proposed.y <= 1 or not 10 <= proposed.size <= 65 or not 15 <= proposed.opacity <= 100:
                    raise ValueError("Invalid map layout")
                from dbd_tracker.map_overlay import valid_map_region
                if not valid_map_region(proposed.intro_region) or not valid_map_region(proposed.tab_region):
                    raise ValueError("Invalid map recognition region")
                proposed=replace(proposed,intro_region=tuple(proposed.intro_region),tab_region=tuple(proposed.tab_region))
            elif name == "timers":
                if not 70 <= proposed.scale <= 130 or not 30 <= proposed.opacity <= 100 or not -2 <= proposed.delay <= 4:
                    raise ValueError("Invalid timer layout")
            elif not 70 <= proposed.badge_scale <= 150 or type(proposed.nickname_tolerance) is not int or not 0<=proposed.nickname_tolerance<=3:
                raise ValueError("Invalid streamer setting")
            controller.settings = proposed
            try:
                if name == "maps":
                    controller.changed(reset=True)
                elif name == "timers":
                    controller.save(reset=True)
                else:
                    if any(getattr(proposed,k)!=getattr(old,k) for k in ("enabled","client_id","language","provider")):
                        controller.changed()
                    else:
                        controller.settings.save(controller.path);controller.notify()
            except Exception:
                controller.settings = old
                raise
            self.revision += 1
            return True
        return self.scheduler.submit(apply).result(timeout=8)

    def choose_map(self, map_id):
        def apply():
            self.overlay.set_manual(map_id)
            self.revision += 1
        return self.scheduler.submit(apply).result(timeout=8)

    def calibrate(self, role, box, width, height):
        return self.save_calibration((width,height),{"hud.portraits":{"box":list(box),"expected":""}})

    def _reset_calibration_workers(self):
        for controller in (self.phases,self.timers,self.timeline,self.streamers):
            controller.generation+=1
        self.streamers.clear("calibration_required")
        self.timeline.text_epoch+=1
        self.engine._portraits.interrupt()
        for frames in (self.monitor.frames,self.monitor.tab_frames):
            with frames.lock:frames.items.clear();frames.seen.clear()
        self.monitor.last_title=None;self.monitor.last_heading=None
        self.recognition_reset.set();self.revision+=1

    def save_calibration(self,size,entries):
        def apply():
            if "hud.portraits" in entries and entries["hud.portraits"] is not None:
                HudProfile.from_box(entries["hud.portraits"]["box"],*size)
            self.calibration.save(size,entries);self._reset_calibration_workers();return self.calibration.snapshot()
        return self.scheduler.submit(apply).result(timeout=8)

    def import_calibration(self,raw):
        def apply():
            self.calibration.import_profile(raw);self._reset_calibration_workers();return self.calibration.snapshot()
        return self.scheduler.submit(apply).result(timeout=8)

    def last_calibration_frame(self):
        with self._calibration_lock:
            return self._calibration_frame.copy() if self._calibration_frame is not None else None

    def preview_overlay(self, name, role="survivor"):
        def preview():
            if name == "maps":
                self.overlay.preview()
            elif name == "timers":
                self.timers.preview(0, role)
            else:
                raise ValueError("Twitch badges follow actual lobby labels")
        return self.scheduler.submit(preview).result(timeout=8)

    def close(self):
        # Idempotent and safe even if a second caller arrives while the first
        # is still closing the durable transactions.
        with self._close_lock:
            already=self._closed
            self._closed=True
        if already:
            self._close_done.wait()
            return
        self.stop.set()
        def shutdown():
            for component in reversed(self._controllers):
                try:
                    component.close()
                except Exception:
                    LOG.exception("Core component close failed")
        try:
            self.scheduler.submit(shutdown).result(timeout=12)
        finally:
            try:
                self.scheduler.close()
                # Stop the producer of new F9 workers before inspecting it.
                for worker in self._workers:
                    if worker.name=="dbd-hotkeys":
                        worker.join(timeout=2)
                if self._capture_thread is not None:
                    self._capture_thread.join(timeout=8)
                for worker in self._workers:
                    if worker.name in ("dbd-maintenance","dbd-export-csv"):
                        # SQLite backup and local atomic export own open files.
                        # Return only after their current transaction has exited.
                        worker.join()
                    elif worker.name!="dbd-hotkeys":
                        worker.join(timeout=2)
                        if worker.is_alive():
                            LOG.warning("Worker still stopping: %s",worker.name)
            finally:
                self._close_done.set()
