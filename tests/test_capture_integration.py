import inspect
import json
from pathlib import Path
import tempfile
import unittest

from dbd_tracker.capture.config import normalize_capture
from dbd_tracker import tracker


class CaptureIntegrationTests(unittest.TestCase):
    def test_runtime_has_one_frame_source_for_all_modules(self):
        source=inspect.getsource(tracker.run_gui)
        self.assertEqual(source.count("CaptureService("),1)
        self.assertEqual(source.count("CaptureAdapter("),1)
        for old in ("ScreenCapture(", "CaptureBroker(", "capture_game(", "GameTarget(", "ImageGrab", "window_capture=capture_window"):
            self.assertNotIn(old,source)
        for new in ("captures.begin_key()", "captures.key_frame(request)",
                    'captures.watch("scoreboard_watch")', 'captures.watch("map_watch"',
                    "window_capture=captures.background_capture", "captures.start()"):
            self.assertIn(new,source)
        for module in ("OverlayController","TimerController","StreamerController","TimelineController","PhaseController"):
            self.assertIn(module,source)

    def test_old_config_preserves_module_rates_and_new_settings_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"config.json"
            tracker.save_config({"my_nickname":"test","capture_fps":{"phase":1.2,"timers":6.7}},path)
            cfg=tracker.config(path)
            self.assertEqual(cfg["capture"],normalize_capture(None))
            self.assertEqual(cfg["capture_fps"]["phase"],1.2)
            self.assertEqual(cfg["capture_fps"]["timers"],6.7)
            cfg["capture"]={"backend":"gdi","fps":15,"background":True}
            tracker.save_config(tracker.validate_settings(cfg),path)
            self.assertEqual(tracker.config(path)["capture"],cfg["capture"])
            self.assertEqual(normalize_capture({"backend":"desktop","fps":"nan","background":"true"}),normalize_capture(None))

    def test_no_desktop_grabs_remain_in_production_python(self):
        for path in Path(tracker.__file__).parent.rglob("*.py"):
            with self.subTest(path=path.name):
                self.assertNotIn("ImageGrab",path.read_text(encoding="utf-8"))

    def test_diagnostics_replay_reports_resources_and_clean_shutdown(self):
        import subprocess
        import sys
        result=subprocess.run([sys.executable,"-m","dbd_tracker.capture.diagnostics","--replay","--seconds","1"],
                              cwd=Path(tracker.__file__).parents[1],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        rows=[json.loads(line) for line in result.stdout.splitlines()]
        final=next(row for row in rows if row.get("final"))
        self.assertGreater(final["captured_frames"],0)
        self.assertLessEqual(final["buffer_frames"],3)
        self.assertGreater(final["tree_rss_bytes"],0)
        self.assertIsNotNone(final["read_p95_ms"])
        self.assertEqual(rows[-1],{"clean_shutdown":True,"remaining_child_processes":0})
