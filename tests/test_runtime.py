import tempfile
import threading
import time
import unittest
from pathlib import Path

from dbd_tracker.runtime_scheduler import RuntimeScheduler
from dbd_tracker.overlay_portal import OverlayPortal


class SchedulerTests(unittest.TestCase):
    def test_owner_timer_and_failure(self):
        owner = RuntimeScheduler(lambda: (1200, 800))
        try:
            self.assertNotEqual(owner.submit(threading.get_ident).result(2), threading.get_ident())
            self.assertEqual(owner.submit(owner.winfo_screenwidth).result(2),1200)
            token=owner.after(10000,lambda: self.fail("Cancelled timer ran"))
            owner.after_cancel(token)
            self.assertEqual(owner.submit(lambda: 42).result(2),42)
            def fail():
                raise ValueError("intentional")
            with self.assertRaises(ValueError):
                owner.submit(fail).result(2)
            self.assertEqual(owner.submit(lambda: 43).result(2),43)
        finally:
            self.assertTrue(owner.close())

    def test_coalescing_and_generation(self):
        portal=OverlayPortal()
        first=portal.window("timers")
        first.show(1)
        first.show(2)
        pending=portal.take()["timers"]
        self.assertEqual(pending[-1],(2,))
        portal.ack("timers",first.epoch,3,False)
        self.assertEqual(first.presented_count,3)
        first.hide()
        first.destroy()
        newer=portal.window("timers")
        self.assertFalse(portal.current("timers",first.epoch))
        portal.ack("timers",first.epoch,8,True)
        self.assertEqual(newer.presented_count,0)
        self.assertFalse(newer.last_error)

    def test_runtime_lifecycle_without_game(self):
        from dbd_tracker import tracker
        from dbd_tracker.runtime import CoreRuntime
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            store=tracker.Store(root/"dbd.sqlite")
            cfg={**tracker.DEFAULT_CONFIG,"my_nickname":"SmokeTest","auto_check_updates":False,
                 "auto_check_catalog":False,"auto_sync_google":False,"timeline_enabled":False}
            runtime=CoreRuntime(cfg,store,root,root/"config.json",register_hotkeys=False)
            try:
                runtime.start()
                self.assertIn("capture",runtime.snapshot())
                self.assertIn("maps",runtime.snapshot()["overlays"])
                self.assertIn("timers",runtime.settings())
                runtime.apply_config({"map_tracking_enabled":False})
                self.assertFalse(runtime.settings()["config"]["map_tracking_enabled"])
                runtime.apply_overlay("maps",{"x":0.5,"y":0.2})
                self.assertAlmostEqual(runtime.settings()["maps"]["x"],.5)
            finally:
                runtime.close()
            self.assertTrue(runtime.stop.is_set())
            self.assertFalse(any(w.is_alive() for w in runtime._workers if w.name in ("dbd-maintenance","dbd-export-csv")))


if __name__=="__main__":
    unittest.main()
