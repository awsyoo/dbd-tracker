"""Synthetic regression fixtures: no original match images or player data."""
import unittest
from unittest.mock import Mock,patch

from PIL import Image,ImageDraw,ImageFont
from dbd_tracker.auto_record import detect_scoreboard
from dbd_tracker import tracker as t
from dbd_tracker.lobby_streamers import LobbyOCR,Characters,Line,pair_labels


def scoreboard(*,grid=True,rows=5):
    image=Image.new("RGB",(2048,1148),"#22282d")
    draw=ImageDraw.Draw(image)
    font=ImageFont.load_default(size=22)
    for i in range(5):
        y=298+116*i
        if i<rows:
            draw.text((282,y-12),f"TEST CHARACTER Player{i}",font=font,fill="#e4e4e4")
            draw.text((765,y+43),f"12{i}45",font=font,fill="#e4e4e4")
        if grid:
            for j in range(4):
                x=242+57*j;cy=y+56
                draw.polygon([(x-24,cy),(x,cy-24),(x+24,cy),(x,cy+24)],fill="#9158aa")
    return image


class ScoreboardPipelineTests(unittest.TestCase):
    def reader(self):
        reader=t.Reader.__new__(t.Reader)
        reader.cfg={"my_nickname":"LocalPlayer"}
        reader.references=Mock()
        reader.references.suggest.return_value=("Bond",[])
        reader.cyrillic=lambda:None
        reader.direct=lambda crop:("12345",.99)
        reader.boxes=lambda crop,engine=None: ([(0,150,"MATCH SCOREBOARD",.99)] if crop.shape[0]>50 else
            [(6,150,"STEVE HARRINGTON",.99),(155,240,"SampleName",.98)])
        return reader
    def test_title_alone_never_confirms_results(self):
        image=Image.new("RGB",(2048,1148),"#22282d")
        self.assertFalse(detect_scoreboard(image,lambda _: [("MATCH SCOREBOARD",.99)]))

    def test_grid_and_aligned_rows_detect_unreadable_title(self):
        image=scoreboard().resize((1600,900))
        self.assertTrue(detect_scoreboard(image,lambda _: []))

    def test_grid_without_row_text_is_not_a_scoreboard(self):
        self.assertFalse(detect_scoreboard(scoreboard(rows=0),lambda _: [("MATCH SCOREBOARD",.99)]))

    def test_standard_rows_allow_custom_or_missing_perks_with_title(self):
        self.assertTrue(detect_scoreboard(scoreboard(grid=False),lambda _: [("MATCH SCOREBOARD",.99)]))
        self.assertFalse(detect_scoreboard(scoreboard(grid=False),lambda _: []))

    def test_wrong_heading_overrides_grid(self):
        self.assertFalse(detect_scoreboard(scoreboard(),lambda _: [("MATCH DETAILS",.99)]))

    def test_error_in_one_identity_does_not_abort_other_rows(self):
        import cv2
        reader=t.Reader.__new__(t.Reader)
        reader.cfg={"my_nickname":"LocalPlayer"}
        reader.references=Mock()
        reader.references.suggest.return_value=("Bond",[])
        reader.cyrillic=lambda:None
        def boxes(crop,engine=None):
            if crop.shape[0]>50:return [(0,150,"MATCH SCOREBOARD",.99)]
            return [(6,150,"STEVE HARRINGTON",.99),(155,240,"SampleName",.98)]
        calls=[0]
        def sometimes_fails(crop,engine=None):
            if crop.shape[0]<50:
                calls[0]+=1
                if calls[0]==4:raise RuntimeError("recognition backend failed on one crop")
            return boxes(crop,engine)
        reader.boxes=sometimes_fails
        reader.direct=lambda crop:("12345",.99)
        with patch.object(t,"cv2",cv2,create=True):
            rows=reader.read(scoreboard())
        self.assertEqual([r.slot for r in rows],[1,2,3,4,5])
        self.assertEqual([r.score for r in rows],[12345]*5)
        self.assertEqual(rows[2].nickname,"SampleName")

    def test_structural_frame_can_be_read_without_title(self):
        import cv2
        reader=self.reader();base=reader.boxes
        reader.boxes=lambda crop,engine=None: [] if crop.shape[0]>50 else base(crop,engine)
        with patch.object(t,"cv2",cv2,create=True):
            rows=reader.read(scoreboard())
        self.assertEqual(len(rows),5)

    def test_one_missing_score_and_perk_do_not_erase_nicknames(self):
        import cv2
        reader=self.reader()
        calls=[0]
        def direct(crop):
            calls[0]+=1
            if 2<=calls[0]<=5:raise RuntimeError("unreadable score")
            return "12345",.99
        reader.direct=direct
        reader.references.suggest.side_effect=[RuntimeError("missing reference")]+[("Bond",[])]*19
        with patch.object(t,"cv2",cv2,create=True):
            rows=reader.read(scoreboard())
        self.assertEqual(len(rows),5)
        self.assertEqual(rows[0].score,12345)
        self.assertEqual(rows[1].nickname,"SampleName")
        self.assertIsNone(rows[1].score)
        self.assertIsNone(rows[0].perks[0])
        self.assertEqual(rows[2].score,12345)
        self.assertTrue(rows[1].uncertain)

    def test_unknown_own_character_never_borrowed_from_another_nickname(self):
        result=t.choose_row([("UNKNOWN CHARACTER","LocalPlayer",.96,False,True),
                             ("NEA KARLSSON","OtherPlayer",.99,False,True)],"LocalPlayer",role="survivor")
        self.assertEqual(result[1],"LocalPlayer")
        self.assertNotEqual(result[0],"NEA KARLSSON")
        self.assertTrue(result[-1])


class LobbySlotTests(unittest.TestCase):
    def setUp(self):
        self.catalog=Characters({
            "STEVE HARRINGTON":{"role":"survivor"},
            "NEA KARLSSON":{"role":"survivor"},
            "JAKE PARK":{"role":"survivor"},
            "YUI KIMURA":{"role":"survivor"},
        })
        self.characters=["STEVE HARRINGTON","NEA KARLSSON","JAKE PARK","YUI KIMURA"]
        self.names=["Alpha123","Bravo222","Charlie33","Delta444"]

    def lines(self,names,characters=None):
        characters=characters or self.characters
        result=[]
        for i,(name,char) in enumerate(zip(names,characters)):
            x=.17+i*.2
            result.append(Line(char,.99,(x-.065,.390,x+.065,.412)))
            result.append(Line(name,.99,(x-.037,.416,x+.037,.435)))
        return result

    def frame(self,lines):
        image=Image.new("RGB",(1600,900),"#304030")
        draw=ImageDraw.Draw(image);font=ImageFont.load_default(size=16)
        for line in lines:
            x=int(line.box[0]*1600);y=int(line.box[1]*900)
            draw.text((x,y),line.text,font=font,fill="white")
        return image

    def run_scan(self,new_lines,changed_rows):
        old_lines=self.lines(self.names)
        previous=self.frame(old_lines);current=self.frame(new_lines)
        rows=[];pair_labels(old_lines,self.catalog,"",rows)
        self.assertEqual(len(rows),4)
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.slot_reference=(previous,tuple(rows))
        ocr.read_control=lambda im,z:"READY" if z[0]>.5 else "BACK"
        zones=[]
        def read_zone(image,zone,**kwargs):
            zones.append(zone)
            return changed_rows
        ocr.read_zone=read_zone
        audit=[]
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=True):
            lobby,players=ocr.scan(current,self.catalog,"",audit)
        self.assertTrue(lobby)
        return players,audit,zones

    def test_only_changed_position_is_re_recognized(self):
        lines=self.lines(["Alpha123","Replacement","Charlie33","Delta444"])
        players,audit,zones=self.run_scan(lines,lines[2:4])
        self.assertEqual({p.nickname for p in players},{"Alpha123","Replacement","Charlie33","Delta444"})
        self.assertEqual(len(zones),1)
        self.assertLess(zones[0][2]-zones[0][0],.20)

    def test_character_change_with_same_nickname_is_not_hidden_by_cache(self):
        chars=list(self.characters);chars[1]="YUI KIMURA"
        lines=self.lines(self.names,chars)
        players,audit,zones=self.run_scan(lines,lines[2:4])
        self.assertEqual({p.nickname:p.character for p in players}["Bravo222"],"YUI KIMURA")
        self.assertEqual(len(players),4)

    def test_unreadable_changed_position_preserves_other_three(self):
        lines=self.lines(self.names);del lines[2:4]
        players,audit,zones=self.run_scan(lines,[])
        self.assertEqual({p.nickname for p in players},{"Alpha123","Charlie33","Delta444"})


if __name__=="__main__":unittest.main()
