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
                          "match-hud":9,"map-intro":1,"map-tab":1})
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
        self.assertEqual(text_snapshot(image,rect,p,"name0",calibration=self.store)[0].size,image.crop(self.store.box("hud.nick.1",self.size)).size)

    def test_generator_selection_moves_only_digit_and_persists(self):
        from dbd_tracker.template_calibration_view import CalibrationPage
        from dbd_tracker.hook_timers import calibrated_hud_profile
        from dbd_tracker.timeline_hud import calibrated_objectives
        from dbd_tracker.timeline_capture import text_snapshot
        transform=(12.3,34.1,.9286)
        offsets={"hud.exit":(13,-6),"hud.hatch":(-7,8)}
        self.store.save_template("match-hud",self.size,*transform,offsets)
        keys=[s.key for s in template("match-hud")]+["hud.exit","hud.hatch","hud.nick.1"]
        before={k:self.store.box(k,self.size) for k in keys}
        frozen=self.store.frozen()

        # Exercise the same selection and drag handlers as the Tk page.
        page=CalibrationPage.__new__(CalibrationPage)
        page.name="match-hud";page.image=Image.new("RGB",self.size)
        page.transform=transform;page.offsets=dict(offsets);page.draw_scale=.5
        page.hud_control=SimpleNamespace(current=lambda:3);page.redraw=Mock()
        self.assertEqual(page.hud_selected(),"hud.generators")
        page.press(SimpleNamespace(x=100,y=100))
        page.move(SimpleNamespace(x=60,y=104))
        self.assertEqual(page.transform,transform)
        self.assertEqual(page.offsets["hud.exit"],offsets["hud.exit"])
        self.assertEqual(page.offsets["hud.hatch"],offsets["hud.hatch"])
        self.store.save_template("match-hud",self.size,*page.transform,page.offsets)
        after={k:self.store.box(k,self.size) for k in keys}
        self.assertEqual(after["hud.generators"],tuple(v+(-80 if i%2==0 else 8)
                         for i,v in enumerate(before["hud.generators"])))
        self.assertEqual({k:v for k,v in before.items() if k!="hud.generators"},
                         {k:v for k,v in after.items() if k!="hud.generators"})
        self.assertEqual(frozen.box("hud.generators",self.size),before["hud.generators"])
        restored=TemplateCalibration(self.path)
        self.assertFalse(restored.error)
        self.assertEqual({k:restored.box(k,self.size) for k in keys},after)
        self.assertEqual(restored.offsets("match-hud",self.size),page.offsets)
        # Both visual and OCR paths read only the new digit box.
        rect=(0,0,*self.size)
        profile=calibrated_hud_profile(restored,rect)
        capture=Mock(return_value=Image.new("RGB",(49,71)))
        with patch("dbd_tracker.timeline_hud.recognize_counter_robust",return_value=5):
            self.assertEqual(calibrated_objectives(restored,rect,capture,profile,read_digit=True),("generator",5,None))
        capture.assert_called_once_with(after["hud.generators"])
        frame=Image.new("RGB",self.size)
        ImageDraw.Draw(frame).rectangle(after["hud.generators"],fill="white")
        self.assertEqual(text_snapshot(frame,rect,profile,"counter",calibration=restored)[0].tobytes(),
                         frame.crop(after["hud.generators"]).tobytes())
        # Reject a move out of the frame without destroying the previous save.
        saved=self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.store.save_template("match-hud",self.size,*transform,{"hud.generators":(-9999,0)})
        self.assertEqual(self.path.read_bytes(),saved)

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
        ocr.read_zone=Mock(side_effect=AssertionError("No general detector"))
        ocr.read_template_lines=Mock(side_effect=lambda im,boxes,cat:[read_zone(im,_normalized_box(b,self.size)) for b in boxes])
        audit=[]
        ok,players=ocr.scan(image,Characters({}),"Me",audit)
        self.assertTrue(ok)
        self.assertEqual(ocr.lobby_role,"survivor")
        self.assertEqual({p.nickname for p in players},{"PeerOne","PeerTwo","PeerThree"})
        self.assertEqual(ocr.read_template_lines.call_count,1)
        self.assertTrue(ocr.scan(image,Characters({}),"Me")[0])
        self.assertEqual(ocr.read_template_lines.call_count,1)
        ocr.read_control.assert_not_called()
        self.assertFalse(ocr.scan(image,Characters({}),"Wrong")[0])

    def test_individual_lobby_offsets_roundtrip_and_freeze(self):
        self.store.save_template("lobby-killer",self.size,0,0,1)
        original=self.store.box("lobby.killer.nick.1",self.size)
        frozen=self.store.frozen()
        second=self.store.box("lobby.killer.nick.2",self.size)
        key="lobby.killer.nick.1"
        self.store.save_template("lobby-killer",self.size,0,0,1,{key:(12,-8)})
        self.assertEqual(self.store.box(key,self.size),tuple(v+(12 if i%2==0 else -8) for i,v in enumerate(original)))
        self.assertEqual(second,self.store.box("lobby.killer.nick.2",self.size))
        self.assertEqual(frozen.box(key,self.size),original)
        self.assertEqual(TemplateCalibration(self.path).offsets("lobby-killer",self.size),{key:(12,-8)})
        with self.assertRaises(ValueError):self.store.save_template("lobby-killer",self.size,0,0,1,{key:(10000,0)})
        with self.assertRaises(ValueError):self.store.save_template("match-hud",self.size,0,0,1,{key:(12,8)})
        self.assertEqual(TemplateCalibration(self.path).box(key,self.size),self.store.box(key,self.size))

    def test_existing_v1_calibration_and_derived_nicknames(self):
        self.store.save_template("match-hud",self.size,0,0,1)
        raw=json.loads(self.path.read_text())
        raw["templates"]["match-hud"].pop("offsets")
        self.path.write_text(json.dumps(raw))
        loaded=TemplateCalibration(self.path)
        self.assertFalse(loaded.error)
        for i in range(1,5):
            nick=loaded.box(f"hud.nick.{i}",self.size)
            portrait=loaded.box(f"hud.portrait.{i}",self.size)
            self.assertGreater(nick[0],portrait[2])
            self.assertLessEqual(nick[3],portrait[3])
        self.assertIsNone(loaded.box("hud.nick.1",(1920,1080)))

    def test_tab_realm_article_and_adjoining_title(self):
        from dbd_tracker.recognition.detectors.maps import read_tab_banner,read_live_banner
        im=Image.new("RGB",(400,30))
        read=lambda _: [("THEMACMILLANESTATE-GROANINGSTOREHOUSE",.994)]
        self.assertEqual(read_tab_banner(read,im),("groaningstorehouse",False,True))
        self.assertEqual(read_live_banner(read,im),("groaningstorehouse",True,True))
        self.assertEqual(read_tab_banner(lambda _: [("THEMACMILLANESTATE",.99)],im),(None,False,False))

    def test_collapse_short_bar_and_no_scenery_false_positive(self):
        from dbd_tracker.timeline_hud import collapse_bar
        im=Image.new("RGB",(1328,56),(30,44,49));d=ImageDraw.Draw(im)
        d.rectangle((123,9,1200,24),fill=(15,16,18))
        d.rectangle((123,10,515,18),fill=(220,109,12))
        self.assertTrue(collapse_bar(im))
        self.assertFalse(collapse_bar(Image.new("RGB",im.size,(30,44,49))))
        scenery=Image.new("RGB",im.size,(120,60,20))
        self.assertFalse(collapse_bar(scenery))

    def test_nickname_bot_badge_and_actual_glyph_initialization(self):
        from dbd_tracker.timeline_capture import read_name
        from dbd_tracker.timeline import Recorder,Observation
        ocr=Mock();ocr.read.return_value=[("Some Player BOT",.97)]
        self.assertEqual(read_name(ocr,Image.new("RGB",(200,20))),("Some Player",True))
        r=Recorder();r.begin(1.,"map")
        states=("free","downed","escaped","free");tiles=tuple(bytes([n])*(40*42*3) for n in range(1,5))
        for now in (1.2,1.4,1.6,1.8):
            r.observe(Observation(now,True,states,confidence=(.95,)*4,names=("One","Two","Three","Four"),portrait_tiles=tiles))
        self.assertEqual(tuple(r.stable),states)
        self.assertEqual(r.portrait_tiles,list(tiles))
        self.assertEqual(r.names["1"],"Two")

    def test_exit_icon_confirms_last_generator_not_missing_digit_or_hatch(self):
        from dbd_tracker.hook_timers import calibrated_hud_profile
        from dbd_tracker.timeline_hud import calibrated_objectives
        from dbd_tracker.timeline import Recorder,Observation
        self.store.save_template("match-hud",self.size,0,0,1)
        rect=(0,0,*self.size);profile=calibrated_hud_profile(self.store,rect)
        image=Image.new("RGB",self.size)
        capture=Mock(side_effect=image.crop)
        with patch("dbd_tracker.timeline_hud.recognize_counter_robust",return_value=None),patch("dbd_tracker.timeline_hud.template_objective_icon",return_value=False):
            self.assertEqual(calibrated_objectives(self.store,rect,capture,profile),(None,None,None))
        self.assertEqual([c.args[0] for c in capture.call_args_list],[self.store.box("hud.generators",self.size),self.store.box("hud.exit",self.size)])
        capture.reset_mock()
        with patch("dbd_tracker.timeline_hud.recognize_counter_robust",return_value=None),patch("dbd_tracker.timeline_hud.template_objective_icon",side_effect=lambda im,kind:kind=="exit"):
            self.assertEqual(calibrated_objectives(self.store,rect,capture,profile),("exit",None,None))
        self.assertEqual(capture.call_args_list[-1].args[0],self.store.box("hud.hatch",self.size))
        r=Recorder();r.begin(1.,"map")
        def feed(now,gen=None,**kw):
            r.observe(Observation(now,True,("free",)*4,generators=gen,confidence=(.95,)*4,**kw))
        feed(1.2,1);feed(1.5,1)
        feed(1.8);feed(2.1)
        self.assertEqual(r.gen,1)
        feed(2.4,exit_ready=True,hatch_open=False,collapse=False)
        feed(2.7,exit_ready=True,hatch_open=False,collapse=False)
        self.assertEqual(r.gen,0)
        self.assertEqual(sum(e.type=="generators_complete" for e in r.events),1)
        self.assertEqual(sum(e.type=="gate_open" for e in r.events),0)

    def test_score_line_guard_rejects_texture(self):
        from dbd_tracker.recognition.detectors.scoreboard import score_line_candidate
        im=Image.new("RGB",(140,44),"#222222");d=ImageDraw.Draw(im)
        for x in range(20,90,11):d.rectangle((x,14,x+3,29),fill="white")
        self.assertTrue(score_line_candidate(im))
        textured=Image.new("RGB",(140,44),"#222222");d=ImageDraw.Draw(textured)
        for y in range(1,43,4):
            for x in range(0,140,8):d.rectangle((x,y,x+2,y+1),fill="white")
        self.assertFalse(score_line_candidate(textured))

    def test_fast_scoreboard_ocr_skips_general_detection_on_readable_scores(self):
        self.store.save_template("scoreboard",self.size,100,100,1)
        regs=CalibratedScoreboard.from_store(self.store,self.size)
        im=Image.new("RGB",self.size,"black");d=ImageDraw.Draw(im)
        for row in regs.rows:
            for l,t,r,b in (row.identity,row.score):
                for x in range(l+4,r-4,9):d.rectangle((x,t+4,x+2,b-5),fill="white")
        slow=Mock(side_effect=AssertionError("No general detection required"))
        fast=Mock(return_value=[("12 345",.96)])
        self.assertTrue(template_scoreboard_confirmed(im,regs,slow,fast_read=fast))
        self.assertEqual(fast.call_count,5)
        slow.assert_not_called()

    def test_new_calibrations_disable_missing_features(self):
        from dbd_tracker.lobby_streamers import calibrated_lobby_regions
        from dbd_tracker.hook_timers import calibrated_hud_profile
        self.assertEqual(calibrated_lobby_regions(self.store,self.size),(None,{}))
        self.assertIsNone(calibrated_hud_profile(self.store,(0,0,*self.size)))
        self.assertIsNone(self.store.box("hud.scores",self.size))
        self.assertIsNone(CalibratedScoreboard.from_store(self.store,self.size))


if __name__=="__main__":unittest.main()
