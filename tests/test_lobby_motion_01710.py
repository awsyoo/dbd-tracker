"""Regressions for moving names and the missing role caption in custom lobbies."""
import json
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from PIL import Image,ImageDraw,ImageFont
from dbd_tracker.lobby_streamers import Characters,LobbyOCR,Line
from dbd_tracker.streamer_journal import Observation

CAT=Characters(json.loads((Path(__file__).resolve().parents[1]/"assets"/"characters.json").read_text(encoding="utf-8")))
def pair(char,nick,x,y):
    return [Line(char,.99,(x-.037,y,x+.037,y+.010)),
            Line(nick,.99,(x-.037,y+.012,x+.037,y+.023))]

class LobbyMotionTests(unittest.TestCase):
    def test_custom_killer_visible_labels_when_role_caption_is_missing(self):
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.read_control=Mock(side_effect=["READY","","BACK"])
        lines=sum((pair(c,n,x,y) for c,n,x,y in [
            ("JEFF JOHANSEN","Jeff Johansen_01",.48,.39),
            ("JANE ROMERO","Jane Romero_03",.39,.40),
            ("ELEVEN","Eleven_04",.35,.46),
            ("SIENNA SHAW","Sienna Shaw_02",.44,.47)]),[])
        # The upper-right lists of a custom lobby can look like a survivor
        # label. They are not floating campsite names.
        def read_zone(im,zone,**kwargs):
            return lines if zone[1]>.3 else pair("MEG THOMAS","Other",.86,.18)
        ocr.read_zone=Mock(side_effect=read_zone)
        audit=[]
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=True):
            lobby,players=ocr.scan(Image.new("RGB",(1280,720)),CAT,"awsyoo",audit)
        self.assertTrue(lobby)
        self.assertEqual(len(audit),4)
        self.assertTrue(all(o.state=="anonymous" for o in audit))
        self.assertEqual(players,[])
        self.assertEqual(ocr.read_zone.call_count,1)

    def test_missing_lower_line_recovered_in_killer_lobby(self):
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.read_control=Mock(side_effect=["READY","BACK"])
        lines=pair("JANE ROMERO","Jane Romero_03",.395,.4)
        missed=pair("ELEVEN","Eleven_04",.35,.47)
        ocr.read_zone=Mock(side_effect=[lines+missed[:1],missed[1:]])
        a=[]
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=True):
            lobby,players=ocr.scan(Image.new("RGB",(1280,720)),CAT,"",a)
        self.assertTrue(lobby)
        self.assertEqual({o.nickname for o in a},{"Jane Romero_03","Eleven_04"})
        self.assertEqual(players,[])

    def test_gray_custom_lobby_ignores_sidebar_like_labels(self):
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.read_control=Mock(side_effect=["READY","","BACK",""])
        ocr.read_zone=Mock(side_effect=[pair("MEG THOMAS","Other",.86,.18),
            pair("JEFF JOHANSEN","JeffJohansen_01",.48,.39)+
            pair("JANE ROMERO","JaneRomero_03",.39,.40)])
        audit=[]
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=False):
            lobby,players=ocr.scan(Image.new("RGB",(1280,720)),CAT,"awsyoo",audit)
        self.assertTrue(lobby);self.assertEqual(players,[])
        self.assertEqual({o.nickname for o in audit},{"Jeff Johansen_01","Jane Romero_03"})

    def test_successful_compact_scan_does_not_switch_to_wide_pass(self):
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.read_control=Mock(side_effect=["READY","BACK"]*5)
        ocr.read_zone=Mock(return_value=pair("JEFF JOHANSEN","JeffJohansen_01",.48,.39)+
            pair("JANE ROMERO","JaneRomero_03",.39,.40)+pair("ELEVEN","Eleven_04",.35,.46)+
            pair("SIENNA SHAW","SiennaShaw_02",.44,.47))
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=True):
            for _ in range(5):
                audit=[];ocr.scan(Image.new("RGB",(1280,720)),CAT,"",audit)
                self.assertEqual(len(audit),4)
        self.assertTrue(all(call.args[1]==(.29,.34,.56,.55) for call in ocr.read_zone.call_args_list))

    def test_tracks_both_lines_and_rejects_replaced_identity(self):
        from dbd_tracker.lobby_streamers import track_slot
        w,h=1280,720
        font=ImageFont.load_default(size=16)
        def frame(dx=0,dy=0,nick="PlayerTTV",header="YUI KIMURA"):
            im=Image.new("RGB",(w,h),"#303438");d=ImageDraw.Draw(im)
            d.text((530+dx,280+dy),header,fill="white",font=font)
            d.text((530+dx,302+dy),nick,fill="#c0c0c0",font=font)
            return im
        obs=Observation("PlayerTTV","YUI KIMURA","candidate",.98,(527/w,300/h,612/w,320/h),(527/w,278/h,630/w,298/h))
        old=frame();moved=track_slot(old,frame(8,-5),obs)
        self.assertIsNotNone(moved)
        self.assertAlmostEqual((moved.box[0]-obs.box[0])*w,8,delta=1)
        self.assertAlmostEqual((moved.box[1]-obs.box[1])*h,-5,delta=1)
        self.assertEqual(moved.nickname,obs.nickname)
        self.assertIsNone(track_slot(old,frame(8,-5,"Replacement"),obs))
        self.assertIsNone(track_slot(old,frame(8,-5,"PlayerTTX"),obs,strict=True))
        self.assertIsNone(track_slot(old,frame(8,-5,header="MEG THOMAS"),obs))
        self.assertIsNone(track_slot(old,Image.new("RGB",old.size),obs))

if __name__=="__main__":unittest.main()
