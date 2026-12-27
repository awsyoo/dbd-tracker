import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from PIL import Image,ImageDraw
from digit_counter import recognize_counter_resampled
from hook_timers import suggested_profile
from timeline_hud import fractional_crop,hud_objectives
from timeline_capture import read_observation,TimelineController
from timeline import Observation,Recorder
from tracker import Store


class ObjectiveStabilityTests(unittest.TestCase):
    def test_fractional_crop_and_counter_agreement(self):
        im=Image.new("L",(12,12),0)
        ImageDraw.Draw(im).rectangle((3,0,7,11),fill=255)
        a=fractional_crop(im,(2.25,1.,7.25,10.))
        b=fractional_crop(im,(2.75,1.,7.75,10.))
        self.assertEqual(a.size,(5,9))
        self.assertNotEqual(a.tobytes(),b.tobytes())
        with patch("digit_counter.rank",return_value=[(.48,5),(.43,3)]),patch("digit_counter.recognize_counter_robust",return_value=5):
            self.assertEqual(recognize_counter_resampled(im,a),5)
        with patch("digit_counter.rank",return_value=[(.48,5),(.43,3)]),patch("digit_counter.recognize_counter_robust",return_value=3):
            self.assertIsNone(recognize_counter_resampled(im,a))

    def test_rounded_detection_stays_primary_and_does_not_scan_hatch_while_generators_remain(self):
        crop=Mock(return_value=Image.new("RGB",(20,20)))
        alternate=Mock(return_value=Image.new("RGB",(20,20)))
        # killer exit, killer generator, survivor exit, survivor generator.
        with patch("timeline_hud.score_bank",side_effect=[.30,.93,.30,.40]):
            self.assertEqual(hud_objectives(crop,100,100,55,True,read_digit=False,alternate_crop=alternate),("generator",None,"killer"))
        self.assertEqual(crop.call_count,4)
        alternate.assert_not_called()

    def test_retry_requires_same_role_and_objective_family(self):
        crop=Mock(return_value=Image.new("RGB",(20,20)))
        alternate=Mock(return_value=Image.new("RGB",(20,20)))
        # Primary is almost a killer generator; the alternative improves it.
        with patch("timeline_hud.score_bank",side_effect=[.35,.75,.30,.40,.35,.92,.30,.40]):
            self.assertEqual(hud_objectives(crop,100,100,55,True,read_digit=False,alternate_crop=alternate),("generator",None,"killer"))
        # The alternative instead reads a survivor generator. Reject it.
        with patch("timeline_hud.score_bank",side_effect=[.35,.75,.30,.40,.35,.45,.30,.92]):
            self.assertEqual(hud_objectives(crop,100,100,55,True,read_digit=False,alternate_crop=alternate),(None,None,None))

    def test_no_collapse_scan_during_generators_and_partial_terminal_hud(self):
        p=suggested_profile()
        rect=(0,0,1280,720)
        def capture(box):return Image.new("RGB",(max(1,round(box[2]-box[0])),max(1,round(box[3]-box[1]))))
        with patch("timeline_capture.classify_state",return_value=("free",.9)),patch("timeline_capture.hud_objectives",return_value=("generator",4,"killer")),patch("timeline_capture.collapse_bar") as bar:
            o,_,_=read_observation(1,rect,capture,Mock(),[p],True,False,False,False,False)
            self.assertTrue(o.valid);self.assertFalse(o.collapse)
            bar.assert_not_called()
        with patch("timeline_capture.classify_state",side_effect=[("free",.9),("escaped",.9),(None,0),(None,0)]),patch("timeline_capture.hud_objectives",return_value=("exit",None,"killer")),patch("timeline_capture.collapse_bar",return_value=True):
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
