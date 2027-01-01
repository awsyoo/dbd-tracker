"""A calibrated lobby never reads pixels outside the user's rectangles."""
import json
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

from PIL import Image

from dbd_tracker.lobby_streamers import (Characters, Line, LobbyOCR,
    calibrated_slot_observation,calibrated_slot_unchanged,calibrated_slot_vacant)


CAT = Characters(json.loads((Path(__file__).resolve().parents[1]/"assets"/"characters.json").read_text(encoding="utf-8")))
SIZE = (1000, 600)


class Calibration:
    def __init__(self):
        self.data = {
            "lobby.ready": (850, 510, 950, 540),
            "lobby.back": (50, 530, 150, 560),
            "lobby.killer.marker": (820, 550, 950, 580),
            "lobby.survivor.marker": (700, 30, 840, 60),
        }
        for role,y in (("killer",250),("survivor",100)):
            for n,x in enumerate((110,310,510,710),1):
                self.data[f"lobby.{role}.nick.{n}"]=(x,y,x+150,y+35)
        self.text={"lobby.killer.marker":"KILLER", "lobby.survivor.marker":"SURVIVOR"}

    def box(self,key,size):
        return self.data.get(key) if size==SIZE else None

    def boxes(self,keys,size):
        boxes=tuple(self.box(k,size) for k in keys)
        return boxes if all(boxes) else None

    def expected(self,key,size):
        return self.text.get(key) if size==SIZE else None

    def zone(self,key):
        return tuple(v/d for v,d in zip(self.data[key],SIZE*2))


def reader(role):
    ocr=LobbyOCR.__new__(LobbyOCR)
    cal=ocr.calibration=Calibration()
    controls={cal.zone("lobby.ready"):"READY",cal.zone("lobby.back"):"BACK",
              cal.zone("lobby.killer.marker"):"KILLER" if role=="killer" else "",
              cal.zone("lobby.survivor.marker"):"SURVIVOR" if role=="survivor" else ""}
    ocr.read_control=Mock(side_effect=lambda im,z:controls[z])
    names=("MyOwnName","RealViewer","STEVE HARRINGTON","AnotherViewer")
    def read(im,z,**kwargs):
        i=next(n for n in range(1,5) if z==cal.zone(f"lobby.{role}.nick.{n}"))
        l,t,r,b=z
        return [Line(names[i-1],.99,(l+.005,t+.005,r-.005,t+.025))]
    ocr.read_zone=Mock(side_effect=read)
    return ocr,cal


class LobbyCalibrationTests(unittest.TestCase):
    def test_exact_four_nickname_rectangles_and_full_client_positions(self):
        for role in ("killer","survivor"):
            with self.subTest(role=role):
                ocr,cal=reader(role)
                audit=[]
                lobby,players=ocr.scan(Image.new("RGB",SIZE),CAT,"MyOwnName",audit)
                self.assertTrue(lobby)
                self.assertEqual(ocr.lobby_role,role)
                self.assertEqual({p.nickname for p in players},{"RealViewer","AnotherViewer"})
                self.assertEqual({o.nickname for o in audit if o.state=="self"},{"MyOwnName"})
                self.assertEqual({o.nickname for o in audit if o.state=="anonymous"},{"STEVE HARRINGTON"})
                self.assertEqual([c.args[1] for c in ocr.read_zone.call_args_list],
                                 [cal.zone(f"lobby.{role}.nick.{n}") for n in range(1,5)])
                self.assertEqual(audit[0].box[0],cal.zone(f"lobby.{role}.nick.1")[0]+.005)

    def test_missing_controls_and_resolution_never_fall_back(self):
        ocr,cal=reader("killer")
        self.assertFalse(ocr.scan(Image.new("RGB",(1200,600)),CAT,"Own")[0])
        self.assertFalse(ocr.read_control.called)
        del cal.data["lobby.ready"]
        self.assertFalse(ocr.scan(Image.new("RGB",SIZE),CAT,"Own")[0])
        self.assertFalse(ocr.read_control.called)
        self.assertFalse(ocr.read_zone.called)

    def test_unfinished_role_does_not_read_a_partial_roster(self):
        ocr,cal=reader("killer")
        del cal.data["lobby.killer.nick.4"]
        self.assertFalse(ocr.scan(Image.new("RGB",SIZE),CAT,"Own")[0])
        self.assertFalse(ocr.read_zone.called)

    def test_exact_pixel_cache_reuses_only_same_approved_rectangles(self):
        ocr,_=reader("survivor")
        im=Image.new("RGB",SIZE)
        a=[];b=[]
        self.assertTrue(ocr.scan(im,CAT,"MyOwnName",a)[0])
        self.assertTrue(ocr.scan(im.copy(),CAT,"MyOwnName",b)[0])
        self.assertEqual(ocr.read_zone.call_count,4)
        self.assertEqual(a,b)

    def test_conflicting_role_markers_do_not_read_either_roster(self):
        ocr,cal=reader("survivor")
        controls={cal.zone("lobby.ready"):"READY",cal.zone("lobby.back"):"BACK",
                  cal.zone("lobby.killer.marker"):"KILLER",cal.zone("lobby.survivor.marker"):"SURVIVOR"}
        ocr.read_control=Mock(side_effect=lambda im,z:controls[z])
        self.assertFalse(ocr.scan(Image.new("RGB",SIZE),CAT,"MyOwnName")[0])
        self.assertFalse(ocr.read_zone.called)

    def test_two_line_region_and_bot_never_becomes_channel_candidate(self):
        region=(.1,.1,.27,.20)
        lines=[Line("STEVE HARRINGTON",.97,(.11,.11,.25,.135)),
               Line("OtherViewer",.99,(.13,.14,.23,.17))]
        result=calibrated_slot_observation(lines,CAT,"",region)
        self.assertEqual((result.character,result.nickname,result.state),("STEVE HARRINGTON","OtherViewer","candidate"))
        bot=calibrated_slot_observation([Line("BOT THE LEGION",.99,(.13,.14,.23,.17))],CAT,"",region)
        self.assertNotEqual(bot.state,"candidate")
        self.assertIsNone(calibrated_slot_observation([Line("OtherViewer",.99,(.0,.14,.23,.17))],CAT,"",region))

    def test_visual_verification_and_vacancy_only_receive_slot_crop(self):
        ocr,cal=reader("killer");image=Image.new("RGB",SIZE);audit=[]
        ocr.scan(image,CAT,"MyOwnName",audit)
        with patch("dbd_tracker.lobby_streamers.label_unchanged",return_value=True) as unchanged, \
             patch("dbd_tracker.lobby_streamers.label_blank",return_value=True) as blank:
            self.assertTrue(calibrated_slot_unchanged(cal,"killer",image,image,audit[1]))
            self.assertTrue(calibrated_slot_vacant(cal,"killer",image,audit[1]))
            self.assertEqual(unchanged.call_args.args[0].size,(150,35))
            self.assertEqual(blank.call_args.args[0].size,(150,35))


if __name__=="__main__":unittest.main()
