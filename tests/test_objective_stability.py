import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from PIL import Image,ImageDraw
from dbd_tracker.digit_counter import recognize_counter_resampled
from dbd_tracker.hook_timers import suggested_profile
from dbd_tracker.timeline_hud import fractional_crop,hud_objectives
from dbd_tracker.timeline_capture import read_observation,TimelineController
from dbd_tracker.timeline import Observation,Recorder
from dbd_tracker.tracker import Store


class ObjectiveStabilityTests(unittest.TestCase):
    def test_fractional_crop_and_counter_agreement(self):
        im=Image.new("L",(12,12),0)
        ImageDraw.Draw(im).rectangle((3,0,7,11),fill=255)
        a=fractional_crop(im,(2.25,1.,7.25,10.))
        b=fractional_crop(im,(2.75,1.,7.75,10.))
        self.assertEqual(a.size,(5,9))
        self.assertNotEqual(a.tobytes(),b.tobytes())
        with patch("dbd_tracker.digit_counter.rank",return_value=[(.48,5),(.43,3)]),patch("dbd_tracker.digit_counter.recognize_counter_robust",return_value=5):
            self.assertEqual(recognize_counter_resampled(im,a),5)
        with patch("dbd_tracker.digit_counter.rank",return_value=[(.48,5),(.43,3)]),patch("dbd_tracker.digit_counter.recognize_counter_robust",return_value=3):
            self.assertIsNone(recognize_counter_resampled(im,a))

    def test_rounded_detection_stays_primary_and_does_not_scan_hatch_while_generators_remain(self):
        crop=Mock(return_value=Image.new("RGB",(20,20)))
        alternate=Mock(return_value=Image.new("RGB",(20,20)))
        # killer exit, killer generator, survivor exit, survivor generator.
        with patch("dbd_tracker.timeline_hud.score_bank",side_effect=[.30,.93,.30,.40]):
            self.assertEqual(hud_objectives(crop,100,100,55,True,read_digit=False,alternate_crop=alternate),("generator",None,"killer"))
        self.assertEqual(crop.call_count,4)
        alternate.assert_not_called()

    def test_retry_requires_same_role_and_objective_family(self):
        crop=Mock(return_value=Image.new("RGB",(20,20)))
        alternate=Mock(return_value=Image.new("RGB",(20,20)))
        # Primary is almost a killer generator; the alternative improves it.
        with patch("dbd_tracker.timeline_hud.score_bank",side_effect=[.35,.75,.30,.40,.35,.92,.30,.40]):
            self.assertEqual(hud_objectives(crop,100,100,55,True,read_digit=False,alternate_crop=alternate),("generator",None,"killer"))
        # The alternative instead reads a survivor generator. Reject it.
        with patch("dbd_tracker.timeline_hud.score_bank",side_effect=[.35,.75,.30,.40,.35,.45,.30,.92]):
            self.assertEqual(hud_objectives(crop,100,100,55,True,read_digit=False,alternate_crop=alternate),(None,None,None))

    def test_no_collapse_scan_during_generators_and_partial_terminal_hud(self):
        p=suggested_profile()
        rect=(0,0,1280,720)
        def capture(box):return Image.new("RGB",(max(1,round(box[2]-box[0])),max(1,round(box[3]-box[1]))))
        with patch("dbd_tracker.timeline_capture.classify_state",return_value=("free",.9)),patch("dbd_tracker.timeline_capture.hud_objectives",return_value=("generator",4,"killer")),patch("dbd_tracker.timeline_capture.collapse_bar") as bar:
            o,_,_=read_observation(1,rect,capture,Mock(),[p],True,False,False,False,False)
            self.assertTrue(o.valid);self.assertFalse(o.collapse)
            bar.assert_not_called()
        with patch("dbd_tracker.timeline_capture.classify_state",side_effect=[("free",.9),("escaped",.9),(None,0),(None,0)]),patch("dbd_tracker.timeline_capture.hud_objectives",return_value=("exit",None,"killer")),patch("dbd_tracker.timeline_capture.collapse_bar",return_value=True):
            o,_,_=read_observation(1,rect,capture,Mock(),[p],True,False,False,False,False)
            self.assertTrue(o.valid);self.assertTrue(o.collapse)

    def test_missing_collapse_observation_does_not_claim_last_generator(self):
        r=Recorder();r.begin(1)
        for t in (2,3):r.observe(Observation(t,True,("free",)*4,1))
        for t in (4,5):r.observe(Observation(t,True,("free",)*4,exit_ready=True,hatch_open=False))
        self.assertEqual(r.gen,1)
        self.assertNotIn("generators_complete",[e.type for e in r.events])
        for t in (6,7):r.observe(Observation(t,True,("free",)*4,exit_ready=True,hatch_open=False,collapse=False))
        self.assertEqual(r.gen,0)

    def test_hatch_is_not_opened_twice_after_a_recording_gap(self):
        r=Recorder();r.begin(1)
        for t in (2,3):r.observe(Observation(t,True,("free",)*4,exit_ready=True,hatch_open=True,collapse=False))
        r.observe(Observation(7))
        for t in (8,9):r.observe(Observation(t,True,("free",)*4,exit_ready=True,hatch_open=True,collapse=False))
        for t in (10,11):r.observe(Observation(t,True,("free",)*4,exit_ready=True,hatch_open=False,collapse=True))
        kinds=[e.type for e in r.events]
        self.assertEqual(kinds.count("hatch_open"),1)
        self.assertEqual(kinds.count("hatch_closed"),1)

    def test_objective_confirmation_expires_after_stale_samples(self):
        r=Recorder();r.begin(1)
        r.observe(Observation(2,True,("free",)*4,exit_ready=True,hatch_open=True,collapse=True))
        r.observe(Observation(6,True,("free",)*4,exit_ready=True,hatch_open=True,collapse=True))
        self.assertNotIn("hatch_open",[e.type for e in r.events])
        self.assertNotIn("gate_open",[e.type for e in r.events])
        r.observe(Observation(7,True,("free",)*4,exit_ready=True,hatch_open=True,collapse=True))
        self.assertIn("hatch_open",[e.type for e in r.events])
        self.assertIn("gate_open",[e.type for e in r.events])

    def test_live_objectives_remain_between_samples_and_expire(self):
        with tempfile.TemporaryDirectory() as d:
            c=TimelineController(Mock(),Store(Path(d)/"db.sqlite").path,Path(d),Mock(),lambda:False,lambda:True,lambda:[],lambda:"en")
            c.last_game=object();c.recorder.begin(1)
            o=Observation(4,True,("free",)*4,4,exit_ready=False,collapse=False)
            c.last_observation=o;c.last_observation_at=4
            c.remember_objectives(o,{"generator_source":"shape"})
            c.remember_objectives(Observation(4.2,True,("free",)*4,sampled=frozenset({"chase"})),{})
            self.assertEqual(c.live_status(4.3)["objectives"]["generators"],4)
            self.assertIsNone(c.live_status(8)["objectives"])
            c.remember_objectives(Observation(4.4),{})
            self.assertIsNone(c.live_status(4.4)["objectives"])

    def test_lightweight_live_status_skips_expensive_diagnostics(self):
        with tempfile.TemporaryDirectory() as d:
            c=TimelineController(Mock(),Store(Path(d)/"db.sqlite").path,Path(d),Mock(),lambda:False,lambda:True,lambda:[],lambda:"en")
            with patch("dbd_tracker.timeline_capture.performance_summary",return_value={"samples":1}) as summary:
                light=c.live_status(4,diagnostics=False)
                summary.assert_not_called()
                full=c.live_status(4)
                self.assertEqual(summary.call_count,2)
            self.assertEqual(light["performance"],{});self.assertEqual(full["performance"],{"samples":1})
            self.assertEqual(light["states"],full["states"])

    def test_valid_layout_not_suppressed_by_ambiguous_higher_similarity(self):
        crop=Mock(return_value=Image.new("RGB",(20,20)))
        # Killer exit and generator are nearly identical, survivor generator wins.
        with patch("dbd_tracker.timeline_hud.score_bank",side_effect=[.92,.91,.20,.88]):
            self.assertEqual(hud_objectives(crop,100,100,55,True,read_digit=False),("generator",None,"survivor"))
        with patch("dbd_tracker.timeline_hud.score_bank",side_effect=[.20,.91,.20,.90]):
            self.assertEqual(hud_objectives(crop,100,100,55,True,read_digit=False),(None,None,None))

    def test_role_conflict_cannot_change_counter_mid_match(self):
        p=suggested_profile()
        rect=(0,0,1280,720)
        def capture(box):return Image.new("RGB",(max(1,round(box[2]-box[0])),max(1,round(box[3]-box[1]))))
        history={("role",p):"killer"}
        with patch("dbd_tracker.timeline_capture.classify_state",return_value=("free",.9)),patch("dbd_tracker.timeline_capture.hud_objectives",return_value=("generator",2,"survivor")),patch("dbd_tracker.timeline_capture.objective") as broad:
            o,_,_=read_observation(1,rect,capture,Mock(),[p],True,False,False,False,False,chase_history=history)
            self.assertIsNone(o.generators);self.assertEqual(history[("role",p)],"killer")
            broad.assert_not_called()

    def test_stale_activity_and_chase_candidates_do_not_confirm(self):
        r=Recorder();r.begin(0)
        states=("free",)*4
        for t in (.1,.2):
            r.observe(Observation(t,True,states))
        r.observe(Observation(.3,True,states,chases=(True,None,None,None),activities=("repair",None,None,None)))
        # Valid HUD samples continue, but the optional groups aren't sampled.
        for t in (1,2,3):
            r.observe(Observation(t,True,states,sampled=frozenset()))
        r.observe(Observation(4,True,states,chases=(True,None,None,None),activities=("repair",None,None,None)))
        self.assertNotIn("chase_start",[e.type for e in r.events])
        self.assertNotIn("repair_start",[e.type for e in r.events])
        r.observe(Observation(4.5,True,states,chases=(True,None,None,None),activities=("repair",None,None,None)))
        self.assertIn("chase_start",[e.type for e in r.events])
        self.assertIn("repair_start",[e.type for e in r.events])
        # Three spaced negative observations still end a chase at 0.5 FPS.
        for t in (6.5,8.5,10.5):
            r.observe(Observation(t,True,states,chases=(False,None,None,None)))
        self.assertIn("chase_end",[e.type for e in r.events])

    def test_initial_role_guess_can_be_corrected_by_sustained_evidence(self):
        p=suggested_profile()
        rect=(0,0,1280,720)
        def capture(box):return Image.new("RGB",(max(1,round(box[2]-box[0])),max(1,round(box[3]-box[1]))))
        history={("role",p):"killer"}
        with patch("dbd_tracker.timeline_capture.classify_state",return_value=("free",.9)),patch("dbd_tracker.timeline_capture.hud_objectives",return_value=("generator",2,"survivor")),patch("dbd_tracker.timeline_capture.activity",return_value="repair"):
            for time in (1,1.5):
                o,_,_=read_observation(time,rect,capture,Mock(),[p],True,False,False,False,False,chase_history=history)
                self.assertIsNone(o.generators)
                self.assertEqual(o.activities,(None,)*4)
            o,_,_=read_observation(2,rect,capture,Mock(),[p],True,False,False,False,False,chase_history=history)
            self.assertEqual(o.generators,2)
            self.assertEqual(o.activities,("repair",)*4)
            self.assertEqual(history[("role",p)],"survivor")
