"""SVG -> approved crops -> detector -> real recorder, plus legacy migration."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from dbd_tracker.template_calibration import TemplateCalibration,template
from dbd_tracker.timeline_capture import read_calibrated_observation
from dbd_tracker.timeline import Recorder
from dbd_tracker.live_timeline_view import live_event_visible
from dbd_tracker.timeline_icons import icon_spec,sources

class CalibratedActivityTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"template-calibration.json"
        self.store=TemplateCalibration(self.path)
        self.size=(2560,1440);self.rect=(0,0,*self.size)
        self.store.save_template("match-hud",self.size,0,0,1)

    def test_legacy_calibration_and_same_transform(self):
        old=json.loads(self.path.read_text())
        old["templates"]["match-hud"]["regions"]={k:v for k,v in old["templates"]["match-hud"]["regions"].items() if not k.startswith("hud.activity.")}
        self.path.write_text(json.dumps(old))
        loaded=TemplateCalibration(self.path)
        self.assertTrue(loaded.configured("match-hud",self.size))
        self.assertFalse(loaded.error)
        for i in range(1,5):
            self.assertEqual(loaded.box(f"hud.activity.{i}",self.size),self.store.box(f"hud.activity.{i}",self.size))
            self.assertEqual(loaded.box(f"hud.portrait.{i}",self.size),self.store.box(f"hud.portrait.{i}",self.size))
        self.store.save_template("match-hud",self.size,10,20,.8)
        for i in range(1,5):
            expected=next(s for s in template("match-hud") if s.key==f"hud.activity.{i}").transformed(10,20,.8).box(self.size)
            self.assertEqual(self.store.box(f"hud.activity.{i}",self.size),expected)

    def test_real_crop_to_event_for_each_slot(self):
        boxes={self.store.absolute(f"hud.activity.{i}",self.rect):i for i in range(1,5)}
        actions=["repair","cleanse_totem","heal_other","open_chest"]
        state={"active":False}
        history={};calls=[]
        def capture(box):
            calls.append(box)
            return Image.new("RGB",(box[2]-box[0],box[3]-box[1]),(boxes.get(box,0),0,0))
        def detector(image):
            idx=image.getpixel((0,0))[0]
            self.assertIn(idx,range(1,5))
            return actions[idx-1] if state["active"] else "idle"
        r=Recorder();r.begin(100)
        with patch("dbd_tracker.timeline_hud.recognize_counter_robust",return_value=3),patch("dbd_tracker.timeline_capture.activity",side_effect=detector) as recognize:
            for t,active in [(100,False),(100.3,False),(100.6,True),(100.9,True),(101.2,True),(101.5,True),(101.8,False),(102.1,False)]:
                state["active"]=active
                o,_,diag=read_calibrated_observation(t,self.rect,capture,None,self.store,recording=True,chase_history=history,sampled={"activity","objectives"},state_reader=lambda im:("free",.99))
                r.observe(o)
            self.assertGreater(recognize.call_count,0)
        for i,action in enumerate(actions):
            for suffix in ("_start","_end","_interval"):
                self.assertTrue(any(e.type==action+suffix and e.participant_id==i for e in r.events),(action,suffix,[e.type for e in r.events]))
        self.assertTrue(set(boxes).issubset(calls))
        self.assertEqual(diag["hud_role"],"survivor")

    def test_known_killer_never_reads_action_zones(self):
        def capture(box):return Image.new("RGB",(box[2]-box[0],box[3]-box[1]))
        with patch("dbd_tracker.timeline_hud.recognize_counter_robust",return_value=3),patch("dbd_tracker.timeline_capture.activity") as detect:
            o,_,diag=read_calibrated_observation(100,self.rect,capture,None,self.store,recording=True,chase_history={},sampled={"activity","objectives"},state_reader=lambda im:("free",.99),role_hint="killer")
            detect.assert_not_called()
            self.assertEqual(o.activities,(None,)*4)
            self.assertEqual(diag["hud_role"],"killer")

    def test_initial_visible_action_and_catalog(self):
        self.assertTrue(live_event_visible({"type":"repair_start","payload":{"initial":True}}))
        for action in ("repair","cleanse_totem","heal_other","open_chest","self_heal","bless_totem","killer_interaction","open_exit","invocation"):
            self.assertIn(icon_spec({"type":action+"_start"}).filename,sources())
