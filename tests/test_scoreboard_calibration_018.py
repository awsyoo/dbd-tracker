import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch

from PIL import Image,ImageDraw
from dbd_tracker.auto_record import MatchScreenMonitor,detect_scoreboard
from dbd_tracker.recognition.detectors.scoreboard import CalibratedScoreboard,ScoreboardDetector


class Store:
    def __init__(self):
        self.size=(840,520);self.data={"scoreboard.title":(522,18,785,60)}
        for i in range(1,6):
            y=75+i*76
            self.data[f"scoreboard.identity.{i}"]=(436,y,655,y+28)
            self.data[f"scoreboard.score.{i}"]=(718,y+32,796,y+62)
            self.data[f"scoreboard.row.{i}"]=(409,y,800,y+64)
            if i<5:self.data[f"scoreboard.outcome.{i}"]=(410,y+5,434,y+29)
            for j in range(1,5):self.data[f"scoreboard.perk.{i}.{j}"]=(440+j*36,y+32,470+j*36,y+62)

    def box(self,key,size):return self.data.get(key) if size==self.size else None
    def boxes(self,keys,size):
        boxes=tuple(self.box(k,size) for k in keys)
        return boxes if all(boxes) else None


def scene(store,rows=True):
    im=Image.new("RGB",store.size,"#101010");draw=ImageDraw.Draw(im)
    def strokes(box):
        l,t,r,b=box
        for x in range(l+4,r-4,9):draw.rectangle((x,t+6,x+2,b-4),fill="white")
    strokes(store.data["scoreboard.title"])
    if rows:
        for i in range(1,6):
            strokes(store.data[f"scoreboard.identity.{i}"])
            strokes(store.data[f"scoreboard.score.{i}"])
    return im


class CalibratedScoreboardTests(unittest.TestCase):
    def setUp(self):self.store=Store()

    def test_custom_right_side_layout_has_no_search_and_title_is_required(self):
        im=scene(self.store)
        title=im.crop(self.store.box("scoreboard.title",im.size))
        def exact_read(crop):
            self.assertEqual(crop.size,title.size)
            return [("MATCH SCOREBOARD",.99)]
        with patch("dbd_tracker.recognition.detectors.scoreboard._search_rows",side_effect=AssertionError("no layout search")),\
             patch("dbd_tracker.recognition.detectors.scoreboard.height_normalized",side_effect=AssertionError("no full frame scaling")):
            self.assertTrue(detect_scoreboard(im,exact_read,calibration=self.store))
            self.assertFalse(detect_scoreboard(im,lambda _:[],calibration=self.store))
            self.assertFalse(detect_scoreboard(im,lambda _:[("MATCH DETAILS",.99)],calibration=self.store))
            self.assertFalse(detect_scoreboard(scene(self.store,False),exact_read,calibration=self.store))

    def test_missing_zone_and_changed_resolution_disable_recognition(self):
        read=Mock(side_effect=AssertionError("no OCR until calibrated"))
        im=scene(self.store)
        self.assertFalse(detect_scoreboard(im.resize((841,520)),read,calibration=self.store))
        self.store.data.pop("scoreboard.perk.5.4")
        self.assertIsNone(CalibratedScoreboard.from_store(self.store,im.size))
        self.assertFalse(detect_scoreboard(im,read,calibration=self.store))
        self.assertFalse(ScoreboardDetector(self.store).inspect(im).candidate)
        read.assert_not_called()

    def test_reader_keeps_approved_perk_and_review_coordinates(self):
        import cv2
        from dbd_tracker import tracker as t
        im=scene(self.store);draw=ImageDraw.Draw(im)
        for i in range(1,6):
            for field in ("identity","score"):
                draw.rectangle(self.store.data[f"scoreboard.{field}.{i}"],fill=(i*30,20,10))
            for j in range(1,5):
                draw.rectangle(self.store.data[f"scoreboard.perk.{i}.{j}"],fill=(i*30,j*30,10))
        reader=t.Reader.__new__(t.Reader)
        reader.calibration=self.store;reader.cfg={"my_nickname":"MyNick"}
        reader.references=SimpleNamespace(suggest=Mock(return_value=(None,[])))
        reader.cyrillic=lambda:None
        def heading(crop,engine=None):
            self.assertEqual(crop.shape[:2],(42,263))
            return [(0,100,"MATCH SCOREBOARD",.99)]
        reader.boxes=heading
        def identity(crop,variant,engine=None):
            self.assertEqual(crop.shape[:2],(28,219))
            i=int(crop[0,0,2])//30
            return ("THE SPIRIT" if i==5 else "STEVE HARRINGTON","MyNick" if i==1 else f"Other{i}",.99,False,True)
        reader._identity_read=identity
        def score(crop):
            self.assertEqual(crop.shape[:2],(30,78));return (int(crop[0,0,2])*100,.99)
        reader._score_read=score
        with patch.object(t,"cv2",cv2,create=True),\
             patch("dbd_tracker.scoreboard_layout.height_normalized",side_effect=AssertionError("no full frame scaling")),\
             patch("dbd_tracker.scoreboard_layout.non_perk_shape",return_value=False),\
             patch.object(t,"detect_outcome",return_value="dead"):
            rows=reader.read(im)
        self.assertTrue(reader.layout_verified)
        self.assertEqual(reader.review_image.size,im.size)
        self.assertEqual([row.nickname for row in rows],["MyNick","Other2","Other3","Other4","Other5"])
        self.assertEqual([row.score for row in rows],[3000,6000,9000,12000,15000])
        for row in rows:
            self.assertEqual(row.row_box,self.store.data[f"scoreboard.row.{row.slot}"])
            self.assertEqual(row.perk_boxes,tuple(self.store.data[f"scoreboard.perk.{row.slot}.{j}"] for j in range(1,5)))
            for j,box in enumerate(row.perk_boxes,1):
                self.assertEqual(reader.review_image.crop(box).getpixel((0,0)),(row.slot*30,j*30,10))

    def test_reader_refuses_missing_calibration_and_does_not_read_rows_without_title(self):
        import cv2
        from dbd_tracker import tracker as t
        reader=t.Reader.__new__(t.Reader);reader.calibration=self.store;reader.cyrillic=lambda:None
        reader.boxes=Mock(return_value=[(0,100,"MATCH DETAILS",.99)])
        reader._identity_read=Mock(side_effect=AssertionError("no rows before title"))
        with patch.object(t,"cv2",cv2,create=True):
            with self.assertRaises(ValueError):reader.read(scene(self.store))
            self.store.data.pop("scoreboard.title")
            with self.assertRaises(ValueError):reader.read(scene(Store()))
        self.assertFalse(reader.layout_verified);reader._identity_read.assert_not_called()

    def test_monitor_title_first_and_no_legacy_detector(self):
        import threading
        stop=threading.Event();im=scene(self.store)
        calls=[]
        def capture():
            return im,1.0
        monitor=MatchScreenMonitor(capture,"",lambda:"en",lambda:True,lambda:False,
                                   lambda *a:None,lambda at:"",stop,on_scoreboard=lambda at:calls.append(at),always_detect=True)
        monitor.calibration=self.store;monitor.scoreboard_phase=lambda:"match"
        monitor.scoreboard_detector.inspect=Mock(side_effect=AssertionError("legacy visual search forbidden"))
        def read(crop):
            self.assertEqual(crop.size,(263,42));stop.set();return [("MATCH DETAILS",.99)]
        monitor._reader=lambda *a:read
        with patch("dbd_tracker.recognition.detectors.scoreboard.inspect_calibrated",side_effect=AssertionError("rows before title")):
            monitor._run()
        self.assertEqual(calls,[]);monitor.scoreboard_detector.inspect.assert_not_called()


if __name__=="__main__":unittest.main()
