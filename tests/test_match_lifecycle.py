"""Regression cases for session acquisition, F9 and HUD expiration."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from dbd_tracker.hook_timers import TimerController, suggested_profile
from dbd_tracker.timeline import Observation, Recorder, TimelineStore
from dbd_tracker.map_overlay import OverlayController
from dbd_tracker.timeline_capture import TimelineController, read_observation
from dbd_tracker.tracker import Store, demo_match


class LifecycleTests(unittest.TestCase):
    def controller(self,d):
        return TimelineController(Mock(),Store(Path(d)/"db.sqlite").path,Path(d),lambda:None,
                                  lambda:False,lambda:True,lambda:[],lambda:"en")

    def test_generator_icon_without_digit_starts_timeline(self):
        rect=(0,0,1920,1080)
        capture=lambda box:Image.new("RGB",(round(box[2]-box[0]),round(box[3]-box[1])))
        ocr=Mock()
        with patch("dbd_tracker.timeline_capture.classify_state",return_value=("free",.9)),patch(
                "dbd_tracker.timeline_capture.hud_objectives",return_value=("generator",None,"survivor")):
            r=Recorder()
            for now in (10,12):
                o,_,diag=read_observation(now,rect,capture,ocr,[suggested_profile()],read_end=False,
                    read_banner=False,read_counter=False)
                self.assertTrue(o.valid);self.assertIsNone(o.generators);self.assertTrue(diag["objective_verified"])
                r.observe(o)
        self.assertEqual(r.status,"recording")
        self.assertIsNone(r.gen)

    def test_map_starts_before_hud_and_loading_does_not_end_recording(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.controller(d);c.phase=lambda:"loading";c.map_hint=lambda:"bloodlodge"
            with patch("dbd_tracker.timeline_capture.time.monotonic",return_value=10):
                c.tick()
            sid=c.recorder.id
            self.assertTrue(sid)
            self.assertTrue(c.recorder.awaiting_hud)
            self.assertEqual(c.store.live(sid)["events"][0]["payload"]["map"],"bloodlodge")
            with patch("dbd_tracker.timeline_capture.time.monotonic",return_value=18):
                c.tick()
            self.assertEqual(c.recorder.id,sid)
            self.assertFalse(c.recorder.gap)
            c.recorder.observe(Observation(19,True,("free",)*4,5))
            self.assertFalse(c.recorder.awaiting_hud)
            self.assertFalse(c.recorder.gap)
            self.assertFalse(c.recorder.partial)
            c.phase=lambda:"results"
            with patch("dbd_tracker.timeline_capture.time.monotonic",return_value=20):
                c.tick()
            self.assertEqual(c.store.live(sid)["status"],"finished")

    def test_automatic_overlay_detection_starts_timeline_even_before_phase(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.controller(d);overlay=OverlayController(Mock(),d,lambda:None)
            overlay.on_map_detected=c.begin_from_map
            overlay.set_manual("bloodlodge")
            self.assertIsNone(c.recorder.id)
            g=overlay.generation
            for now in (10,11):
                overlay.results.put((g,"bloodlodge",False,""))
                with patch("dbd_tracker.map_overlay.time.monotonic",return_value=now):
                    overlay.tick()
            self.assertTrue(c.recorder.id)
            self.assertEqual(c.recorder.started,11)

    def test_f9_reservation_uses_capture_time_not_ocr_finish(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.controller(d);c.recorder.begin(10,"map")
            c.recorder.last=30;sid=c.recorder.id
            with patch("dbd_tracker.timeline_capture.time.monotonic",return_value=200):
                self.assertEqual(c.freeze(35),sid)
            self.assertEqual(c.store.live(sid)["status"],"finished")

    def test_unmatched_names_keep_events_without_claiming_identity(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(Path(d)/"db.sqlite");ts=TimelineStore(store.path)
            r=Recorder();r.begin(10,"map");r.names={"0":"unreadable1","1":"unreadable2"}
            r.finish(12,True);ts.flush(r)
            rows=demo_match("Tester")
            self.assertTrue(store.add(rows,"Tester",r.id))
            data=ts.load(1)
            self.assertEqual(data["participants"],{})
            self.assertTrue(data["partial"])
            self.assertEqual([e["type"] for e in data["events"]],["start","end"])
            # Existing history may gain a chronology on a repeat capture,
            # but a different timeline never overwrites an existing link.
            newer=Recorder();newer.begin(13,"map");newer.finish(15,True);ts.flush(newer)
            self.assertTrue(store.add(rows,"Tester",newer.id))
            self.assertIsNotNone(ts.load(2))
            self.assertTrue(ts.load(1)["partial"])

    def test_long_tab_or_settings_pause_preserves_same_session(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.controller(d);c.phase=lambda:"unknown"
            c.recorder.begin(10,"map")
            c.recorder.observe(Observation(11,True,("free",)*4,5))
            sid=c.recorder.id
            for now in (15,60,150,240):
                c.results.put((c.generation,Observation(now),"",None,{}))
                with patch("dbd_tracker.timeline_capture.time.monotonic",return_value=now):
                    c.tick()
                self.assertEqual(c.recorder.id,sid)
                self.assertEqual(c.recorder.status,"recording")
            self.assertTrue(c.recorder.gap)
            c.results.put((c.generation,Observation(242,True,("free",)*4,3),"",suggested_profile(),{}))
            with patch("dbd_tracker.timeline_capture.time.monotonic",return_value=242):
                c.tick()
            self.assertEqual(c.recorder.id,sid)
            self.assertFalse(c.recorder.gap)
            events=c.store.live(sid)["events"]
            self.assertEqual(sum(e["type"]=="gap" for e in events),1)
            self.assertEqual(sum(e["type"]=="resume" for e in events),1)
            self.assertEqual(sum(e["type"]=="start" for e in events),1)
            self.assertEqual(sum(e["type"]=="end" for e in events),0)

    def test_minimized_window_does_not_end_but_closed_window_does(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.controller(d);c.recorder.begin(10,"map");sid=c.recorder.id
            c.session_window=123;c.window_alive=lambda hwnd:True
            with patch("dbd_tracker.timeline_capture.time.monotonic",return_value=200):c.tick()
            self.assertEqual(c.recorder.status,"recording")
            c.window_alive=lambda hwnd:False
            with patch("dbd_tracker.timeline_capture.time.monotonic",return_value=201):c.tick()
            self.assertEqual(c.store.live(sid)["status"],"interrupted")

    def test_same_map_in_match_details_does_not_split_session(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.controller(d);c.phase=lambda:"loading"
            c.begin_from_map("bloodlodge",10);sid=c.recorder.id
            c.recorder.observe(Observation(11,True,("free",)*4,5))
            c.recorder.observe(Observation(20))
            c.begin_from_map("bloodlodge",30)
            self.assertEqual(c.recorder.id,sid)
            c.begin_from_map("coaltower",40)
            self.assertNotEqual(c.recorder.id,sid)
            self.assertEqual(c.store.live(sid)["status"],"interrupted")

    def test_continue_in_settings_is_not_end_of_match(self):
        rect=(0,0,1920,1080)
        capture=lambda box:Image.new("RGB",(round(box[2]-box[0]),round(box[3]-box[1])))
        ocr=Mock()
        with patch("dbd_tracker.timeline_capture.classify_state",return_value=(None,0)):
            ocr.read.side_effect=[[("CONTINUE",.98)],[("SETTINGS",.98)]]
            obs,_,_=read_observation(10,rect,capture,ocr,[suggested_profile()],True,False,True,False,False)
            self.assertFalse(obs.end);self.assertFalse(obs.valid)
            ocr.read.side_effect=[[("CONTINUE",.98)],[("MATCH",.98),("SCOREBOARD",.98)]]
            obs,_,_=read_observation(11,rect,capture,ocr,[suggested_profile()],True,False,True,False,False)
            self.assertTrue(obs.end)

    def test_f9_after_long_hidden_hud_can_still_save(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.controller(d);c.recorder.begin(10,"map")
            c.recorder.observe(Observation(15,True,("free",)*4,5))
            c.recorder.observe(Observation(200));sid=c.recorder.id
            with patch("dbd_tracker.timeline_capture.time.monotonic",return_value=215):
                self.assertEqual(c.freeze(205),sid)
            self.assertEqual(c.store.live(sid)["status"],"finished")

    def test_hud_loss_clears_all_timers_and_invalidates_old_work(self):
        with tempfile.TemporaryDirectory() as d:
            c=TimerController(Mock(),Path(d),lambda:None)
            c.settings.ds=c.settings.endurance=True;c.settings.profiles["killer"]=suggested_profile()
            c.active="killer";c.hud_last_seen=10
            c.slots["killer"][0].ds_start=c.slots["killer"][0].end_start=10
            c.window=Mock()
            old=c.generation
            # One stray icon is not enough to extend a HUD lease.
            with patch("dbd_tracker.hook_timers.classify_observation",side_effect=[("free",.9),(None,0),(None,0),(None,0)]):
                c._observe({"killer":[np.zeros(128)]*4},11)
            c.expire_missing_hud(12)
            self.assertEqual(c.generation,old)
            c.expire_missing_hud(13)
            self.assertGreater(c.generation,old)
            self.assertIsNone(c.active);c.window.hide.assert_called()
            self.assertEqual(c.slots["killer"][0].values(13,c.settings),(0,0))

    def test_confirmed_results_reject_queued_timer_observations(self):
        with tempfile.TemporaryDirectory() as d:
            c=TimerController(Mock(),Path(d),lambda:None)
            c.phase=lambda:"results";c.active="killer"
            c.results.put((c.generation,{"killer":[None]*4},"",10.))
            with patch.object(c,"_observe") as observer:
                c.tick()
                observer.assert_not_called()
            self.assertIsNone(c.active)
