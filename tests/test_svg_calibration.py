import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from types import SimpleNamespace

from PIL import Image, ImageDraw

from dbd_tracker.template_calibration import TemplateCalibration, TEMPLATES, template, bounds, placement
from dbd_tracker.recognition.detectors.scoreboard import CalibratedScoreboard, template_scoreboard_confirmed


class TemplateTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"template-calibration.json"
        self.store=TemplateCalibration(self.path)
        self.size=(2560,1440)

    def test_all_six_approved_templates(self):
        self.assertEqual({k:len(template(k)) for k in TEMPLATES},
                         {"lobby-killer":4,"lobby-survivor":4,"scoreboard":39,
                          "match-hud":5,"map-intro":1,"map-tab":1})
        self.assertEqual(template("lobby-killer")[0].coords,(1131,597,192,35))
        self.assertEqual(template("lobby-survivor")[0].coords,(1966,201,276,72))
        self.assertEqual(template("match-hud")[0].coords,(154.470,686.645,52))
        self.assertEqual(template("map-intro")[0].coords,(99.36,1194.83,1179.87,107.07))

    def test_independent_absolute_template_placements_and_resolution(self):
        self.store.save_template("scoreboard",self.size,200,160,1.2)
        self.assertIsNone(self.store.box("map.intro",self.size))
        self.assertIsNone(self.store.box("lobby.killer.nick.1",self.size))
        self.store.save_template("lobby-killer",self.size,113,-21,.8)
        self.assertEqual(self.store.absolute("lobby.killer.nick.1",(-2560,50,0,1490)),
                         (-1542,507,-1389,534))
        old=self.store.frozen()
        self.store.save_template("lobby-killer",(1920,1080),0,0,1)
        self.assertIsNone(self.store.box("lobby.killer.nick.1",self.size))
        self.assertIsNotNone(old.box("lobby.killer.nick.1",self.size))
        snapshot=json.loads(self.path.read_text())
        self.assertEqual(len(snapshot["templates"]["scoreboard"]["regions"]),39)
        self.assertEqual(TemplateCalibration(self.path).box("scoreboard.identity.1",self.size),
                         self.store.box("scoreboard.identity.1",self.size))
        self.assertIsNone(CalibratedScoreboard.from_store(self.store,(1920,1080)))

    def test_reject_invalid_transaction_and_tampering(self):
        self.store.save_template("map-intro",self.size,0,0,1)
        original=self.path.read_bytes()
        for x,y,s in [(99999,0,1),(0,0,0),(0,0,float("nan"))]:
            with self.assertRaises(ValueError):self.store.save_template("map-intro",self.size,x,y,s)
        self.assertEqual(self.path.read_bytes(),original)
        raw=json.loads(original);raw["templates"]["map-intro"]["regions"]["map.intro"]=[0,0,100,100]
        self.path.write_text(json.dumps(raw))
        loaded=TemplateCalibration(self.path)
        self.assertTrue(loaded.error);self.assertIsNone(loaded.box("map.intro",self.size))

    def test_template_shape_proportions_and_diamond_mask(self):
        self.store.save_template("scoreboard",self.size,200,160,1.25)
        shapes=placement("scoreboard",self.size,200,160,1.25)
        for old,new in zip(template("scoreboard"),shapes):
            a,b,c,d=old.bounds;x,y,r,t=new.bounds
            self.assertAlmostEqual(r-x,(c-a)*1.25)
            self.assertAlmostEqual(t-y,(d-b)*1.25)
        image=Image.new("RGB",self.size,"white")
        crop=self.store.crop("scoreboard.perk.1.1",image)
        self.assertEqual(crop.getpixel((0,0)),(0,0,0))
        self.assertEqual(crop.getpixel((crop.width//2,crop.height//2)),(255,255,255))

    def test_scoreboard_without_title_reads_only_scores(self):
        self.store.save_template("scoreboard",self.size,100,100,1)
        regions=CalibratedScoreboard.from_store(self.store,self.size)
        self.assertIsNone(regions.title)
        im=Image.new("RGB",self.size,"black");d=ImageDraw.Draw(im)
        for row in regions.rows:
            for l,t,r,b in (row.identity,row.score):
                for x in range(l+4,r-4,9):d.rectangle((x,t+4,x+2,b-5),fill="white")
        expected=[im.crop(r.score).tobytes() for r in regions.rows]
        read=Mock(side_effect=lambda crop: [("12000",.99)] if crop.tobytes() in expected else self.fail("Outside exact score ROI"))
        self.assertTrue(template_scoreboard_confirmed(im,regions,read))
        self.assertEqual(read.call_count,5)
        self.assertFalse(template_scoreboard_confirmed(im,regions,lambda _: [("unrelated",.99)]))
        self.assertFalse(template_scoreboard_confirmed(Image.new("RGB",self.size),regions,Mock(side_effect=AssertionError("blank frame"))))

    def test_hud_has_shared_geometry_and_only_approved_counter(self):
        from dbd_tracker.hook_timers import calibrated_hud_profile,core_box
        from dbd_tracker.timeline_hud import calibrated_objectives
        from dbd_tracker.timeline_capture import text_snapshot
        self.store.save_template("match-hud",self.size,0,0,1)
        rect=(-300,60,2260,1500)
        p=calibrated_hud_profile(self.store,rect)
        for i,centre in enumerate(p.centres(rect),1):
            roi=self.store.absolute(f"hud.portrait.{i}",rect)
            x,y,r,b=core_box(centre)
            self.assertTrue(roi[0]<=x<r<=roi[2] and roi[1]<=y<b<=roi[3])
        self.assertEqual(self.store.box("hud.collapse",self.size),(442,23,2103,93))
        self.assertEqual(self.store.box("hud.scores",self.size),(1552,101,2499,419))
        self.assertIsNone(self.store.box("hud.chase.1",self.size))
        approved=self.store.absolute("hud.generators",rect)
        capture=Mock(return_value=Image.new("RGB",(49,71)))
        with patch("dbd_tracker.timeline_hud.recognize_counter_robust",return_value=3):
            self.assertEqual(calibrated_objectives(self.store,rect,capture,p,read_digit=True),("generator",3,None))
        capture.assert_called_once_with(approved)
        image=Image.new("RGB",self.size)
        self.assertEqual(len(text_snapshot(image,rect,p,"counter",calibration=self.store)),1)
        self.assertEqual(text_snapshot(image,rect,p,"name0",calibration=self.store),())

    def test_lobby_ocr_only_selected_nick_slots_and_cache(self):
        from dbd_tracker.lobby_streamers import LobbyOCR,Line,Characters,_normalized_box
        self.store.save_template("lobby-survivor",self.size,0,0,1)
        ocr=LobbyOCR.__new__(LobbyOCR);ocr.calibration=self.store;ocr.language="en"
        ocr.read_control=Mock(side_effect=AssertionError("No control OCR"))
        ocr.on_controls=Mock()
        slots=self.store.boxes([f"lobby.survivor.nick.{i}" for i in range(1,5)],self.size)
        image=Image.new("RGB",self.size,"black");d=ImageDraw.Draw(image)
        for l,t,r,b in slots:
            for x in range(l+4,r-5,9):d.rectangle((x,t+8,x+2,b-8),fill="white")
        regions=[_normalized_box(b,self.size) for b in slots]
        def read_zone(im,region,**kw):
            self.assertIn(region,regions)
            slot=regions.index(region)
            return [Line(("Me","PeerOne","PeerTwo","PeerThree")[slot],.99,region)]
        ocr.read_zone=Mock(side_effect=read_zone)
        audit=[]
        ok,players=ocr.scan(image,Characters({}),"Me",audit)
        self.assertTrue(ok)
        self.assertEqual(ocr.lobby_role,"survivor")
        self.assertEqual({p.nickname for p in players},{"PeerOne","PeerTwo","PeerThree"})
        self.assertEqual(ocr.read_zone.call_count,4)
        self.assertTrue(ocr.scan(image,Characters({}),"Me")[0])
        self.assertEqual(ocr.read_zone.call_count,4)
        ocr.read_control.assert_not_called()
        self.assertFalse(ocr.scan(image,Characters({}),"Wrong")[0])

    def test_new_calibrations_disable_missing_features(self):
        from dbd_tracker.lobby_streamers import calibrated_lobby_regions
        from dbd_tracker.hook_timers import calibrated_hud_profile
        self.assertEqual(calibrated_lobby_regions(self.store,self.size),(None,{}))
        self.assertIsNone(calibrated_hud_profile(self.store,(0,0,*self.size)))
        self.assertIsNone(self.store.box("hud.scores",self.size))
        self.assertIsNone(CalibratedScoreboard.from_store(self.store,self.size))


if __name__=="__main__":unittest.main()
