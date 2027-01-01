"""Retirement of hook-stage timers and strict shared HUD regression tests."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PIL import Image, ImageDraw

from dbd_tracker.calibration import CalibrationStore
from dbd_tracker.hook_timers import TimerController, TimerSettings, calibrated_hud_profile, core_box, Slot
from dbd_tracker.hook_timer_window import draw_slot
from dbd_tracker.recognition.detectors.portraits import PortraitDetector
from dbd_tracker.recognition.observations import PortraitReading
from dbd_tracker.timeline import Observation
from dbd_tracker.timeline_capture import read_observation, text_snapshot
from dbd_tracker.timeline_hud import calibrated_objectives


class CalibratedHUDTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.store=CalibrationStore(self.path/"calibration.json")
        self.size=(1920,1080)
        self.rect=(100,50,2020,1130)
        self.portraits=(80,490,150,790)
        self.game=SimpleNamespace(bbox=self.rect)

    def save(self,**boxes):
        self.store.save(self.size,{key:{"box":list(box)} for key,box in boxes.items()})

    def test_legacy_settings_are_migrated_and_hook_state_retained(self):
        path=self.path/"old.json"
        path.write_text(json.dumps({"hook_stage":True,"ds":True}))
        cfg=TimerSettings.load(path)
        self.assertTrue(cfg.enabled)
        self.assertFalse(hasattr(cfg,"hook_stage"))
        cfg.save(path)
        self.assertNotIn("hook_stage",json.loads(path.read_text()))
        slot=Slot()
        for t in (1.,1.2,1.4):slot.observe("hooked",t,0.)
        self.assertEqual(slot.stable,"hooked")
        self.assertFalse(hasattr(slot,"hook_clock"))
        for t in (2.,2.2,2.4):slot.observe("injured",t,0.)
        self.assertGreater(slot.ds_start,0)
        canvas=Mock()
        draw_slot(canvas,100,100,76,None,None)
        canvas.create_text.assert_not_called()

    def test_unconfigured_and_resolution_mismatch_do_not_capture(self):
        detector=PortraitDetector()
        capture=Mock(side_effect=AssertionError("uncalibrated capture"))
        o,p,_=read_observation(10,self.rect,capture,None,[],calibration=self.store,portrait_detector=detector)
        self.assertIsNone(p);self.assertFalse(o.valid);capture.assert_not_called()
        self.save(**{"hud.portraits":self.portraits})
        self.assertIsNone(calibrated_hud_profile(self.store,(0,0,1280,720)))
        broker=Mock()
        c=TimerController(Mock(),self.path,lambda:self.game,capture_broker=broker)
        c.calibration=CalibrationStore(self.path/"empty.json")
        c._scan(c.generation,self.game,{})
        broker.capture.assert_not_called()

    def test_both_roles_use_identical_geometry_and_four_exact_slot_crops(self):
        self.save(**{"hud.portraits":self.portraits})
        p=calibrated_hud_profile(self.store,self.rect)
        c=TimerController(Mock(),self.path,lambda:self.game,capture_broker=Mock())
        c.calibration=self.store;c.last_game=self.game
        c.active="killer";a=c._profiles()["killer"]
        c.active="survivor";b=c._profiles()["survivor"]
        self.assertEqual(a,b);self.assertEqual(a,p)
        c.portrait_detector=PortraitDetector()
        c.capture_broker.capture.side_effect=lambda game,kind,region,valid,**kw:(
            Image.new("RGB",(region[2]-region[0],region[3]-region[1])),False,10.)
        with patch("dbd_tracker.timeline_hud.classify_state",return_value=("free",.95)):
            c._scan(c.generation,self.game,c._profiles())
        _,result,error,at=c.results.get_nowait()
        self.assertEqual(error,"")
        self.assertEqual(len(result["survivor"]),4)
        self.assertEqual(c.capture_broker.capture.call_count,1)
        region=c.capture_broker.capture.call_args.args[2]
        self.assertGreaterEqual(region[0],self.rect[0]+self.portraits[0])
        self.assertLessEqual(region[2],self.rect[0]+self.portraits[2])

    def test_timeline_reads_only_approved_regions_no_bar_or_stage(self):
        approved=(90,490,146,562)
        self.save(**{"hud.portraits":self.portraits,"hud.chase.1":approved})
        boxes=[]
        def capture(box):
            boxes.append(box)
            im=Image.new("RGB",(box[2]-box[0],box[3]-box[1]))
            ImageDraw.Draw(im).line((0,0,im.width-1,im.height-1),fill=(255,255,0),width=3)
            return im
        with patch("dbd_tracker.timeline_capture.classify_state",return_value=("free",.94)),patch(
                "dbd_tracker.timeline_capture.chase_marker",return_value=True):
            o,p,diag=read_observation(10,self.rect,capture,None,[],recording=True,
                read_names=False,read_end=False,read_banner=False,read_scores=False,
                calibration=self.store,sampled={"chase"})
        self.assertTrue(o.valid)
        self.assertEqual(o.chases,(True,None,None,None))
        self.assertFalse(hasattr(o,"deep_wounds"));self.assertFalse(hasattr(o,"hook_counts"))
        self.assertNotIn("deep_wound",diag);self.assertNotIn("hook_counts",diag)
        self.assertEqual(boxes,[(180,540,250,840),(190,540,246,612)])
        image=Image.new("RGB",self.size)
        self.assertEqual(text_snapshot(image,self.rect,p,"name0",calibration=self.store),())
        self.assertEqual(text_snapshot(image,self.rect,p,"scores",calibration=self.store),())
        self.assertEqual(text_snapshot(image,self.rect,p,"counter",calibration=self.store),())

    def test_bad_objective_calibration_never_expands_crop(self):
        self.save(**{"hud.portraits":self.portraits,"hud.killer.objective":(0,0,20,20)})
        p=calibrated_hud_profile(self.store,self.rect)
        def capture(box):
            self.assertEqual(box,(100,50,120,70))
            return Image.new("RGB",(20,20))
        with patch("dbd_tracker.timeline_hud.objective",return_value=None) as exact:
            self.assertEqual(calibrated_objectives(self.store,self.rect,capture,p),(None,None,None))
        exact.assert_called_once()


if __name__=="__main__":unittest.main()
