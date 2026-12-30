import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock
from dbd_tracker.capture_rates import RATES,normalize_rates,parse_rate,interval,poll_delay
from dbd_tracker.hook_timers import TimerController
from dbd_tracker.timeline_capture import TimelineController
from dbd_tracker.tracker import config,save_config,validate_settings,Store,CHARACTERS
from dbd_tracker.map_overlay import OverlayController
from dbd_tracker.lobby_streamers import StreamerController
from dbd_tracker.game_phase import PhaseController

class CaptureRatesTests(unittest.TestCase):
    def test_legacy_invalid_and_numeric_config(self):
        defaults=normalize_rates()
        self.assertEqual(set(defaults),set(RATES))
        self.assertEqual(normalize_rates({"phase":float("nan"),"maps":0,"timers":True,"streamers":"2,5","timeline":100}),
                         {**defaults,"streamers":2.5})
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"config.json"
            save_config({"my_nickname":"test","capture_fps":{"maps":2.5}},p)
            cfg=config(p)
            self.assertEqual(cfg["capture_fps"],{**defaults,"maps":2.5})
            self.assertAlmostEqual(interval(cfg,"maps"),.4)
            self.assertEqual(validate_settings(cfg)["capture_fps"],cfg["capture_fps"])
            save_config(cfg,p)
            self.assertEqual(config(p)["capture_fps"],cfg["capture_fps"])
        for v in ("", "nan","inf",0,100,True):
            with self.subTest(v=v),self.assertRaises((ValueError,TypeError)):
                parse_rate(v,RATES["timeline"])

    def test_live_rates_respect_adaptive_backoff(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);cfg={"capture_fps":{"timers":2,"timeline":2}}
            timer=TimerController(Mock(),home,Mock())
            timeline=TimelineController(Mock(),Store(home/"db.sqlite").path,home,Mock(),lambda:False,lambda:True,lambda:[],lambda:"en")
            timer.capture_interval=lambda:interval(cfg,"timers")
            timeline.capture_interval=lambda:interval(cfg,"timeline")
            timeline.recorder.begin(1,"map")
            self.assertEqual(timer.scan_interval(10),.5)
            self.assertEqual(timeline.scan_interval(),.5)
            cfg["capture_fps"].update(timers=1,timeline=1)
            timer.hud_misses=3
            self.assertEqual(timer.scan_interval(10),1.)
            self.assertEqual(timeline.scan_interval(),1.)
            timeline.error="failure"
            self.assertEqual(timeline.scan_interval(),2.)

    def test_other_modules_follow_distinct_limits(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);cfg={"capture_fps":{"maps":.2,"streamers":2,"phase":.5}}
            maps=OverlayController(Mock(),home,Mock())
            twitch=StreamerController(Mock(),home,Mock(),lambda:False,CHARACTERS,lambda:"me")
            phases=PhaseController(Mock(),home,Mock(),lambda:False,lambda:True,lambda:[],lambda:"en",Mock())
            for key,controller in (("maps",maps),("streamers",twitch),("phase",phases)):
                controller.capture_interval=lambda key=key:interval(cfg,key)
            self.assertEqual(maps.scan_interval(True),5)
            self.assertEqual(maps.scan_interval(False),5)
            self.assertEqual(twitch.scan_interval(),.5)
            twitch.phase=lambda:"lobby"
            self.assertEqual(twitch.scan_interval(),.5)
            self.assertEqual(phases.scan_interval(),2)
            phases.current=lambda:"menu"
            self.assertEqual(phases.scan_interval(),2)
            cfg["capture_fps"].update(maps=4,streamers=.2,phase=4)
            self.assertEqual(maps.scan_interval(True),.25)
            self.assertEqual(twitch.scan_interval(),5)
            phases.current=lambda:"unknown"
            self.assertEqual(phases.scan_interval(),.25)
        self.assertIn(poll_delay(100,10,.25,10.2),(50,51))
        self.assertEqual(poll_delay(100,10,.25,11),100)

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires a desktop display")
    def test_linked_input_and_slider(self):
        import tkinter as tk
        from dbd_tracker.capture_rate_view import CaptureRateView
        root=tk.Tk()
        try:
            panel=CaptureRateView(root,{},"ru");panel.pack()
            panel.fields["timeline"].set("2,5")
            self.assertEqual(panel.values()["timeline"],2.5)
            self.assertEqual(panel.sliders["timeline"].get(),2.5)
            panel.fields["timeline"].set("0")
            with self.assertRaises(ValueError):panel.values()
            panel.reset()
            self.assertEqual(panel.values(),normalize_rates())
        finally:root.destroy()
