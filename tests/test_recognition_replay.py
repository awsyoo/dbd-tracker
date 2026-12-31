"""Offline evaluation tests: no real player data or game assets."""
import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from dbd_tracker.recognition.observations import PortraitReading
from dbd_tracker.recognition.replay import evaluate, load_manifest


class FakeDetectors:
    def __init__(self):self.current=None
    def portraits(self,image,sample):
        return tuple(PortraitReading(x,.99) for x in sample["simulated"])
    def scoreboard(self,image,sample):return sample.get("simulated_board",False)
    def map(self,image,sample):return sample.get("simulated_map")


class ReplayTests(unittest.TestCase):
    def manifest(self,root,frames,split="validation"):
        Image.new("RGB",(640,360),"black").save(root/"frame.png")
        data={"matches":[{"id":"fixture","split":split,"frames":frames}]}
        p=root/"manifest.json";p.write_text(json.dumps(data),encoding="utf-8")
        return p

    def test_trace_reports_one_confirmed_unhook(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            frames=[]
            for ms,state in [(0,"hooked"),(100,"hooked"),(200,"injured"),(300,"injured"),(400,"injured")]:
                frames.append({"at_ms":ms,"image":"frame.png","simulated":[state,"free","free","free"],
                    "expected":{"portraits":[state,"free","free","free"],"unhooks":[0] if ms==200 else []}})
            report=evaluate(load_manifest(self.manifest(root,frames)),split="validation",detectors=FakeDetectors())
            self.assertEqual(report["unhooks"]["expected"],1)
            self.assertEqual(report["unhooks"]["detected"],1)
            self.assertEqual(report["unhooks"]["matched"],1)
            self.assertEqual(report["classification"]["portraits"]["accuracy"],1.)
            self.assertLessEqual(report["unhooks"]["delay_ms"]["max"],500)

    def test_loss_and_delayed_frames_cannot_create_unhook(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            frames=[{"at_ms":ms,"image":"frame.png","simulated":[state,"free","free","free"],
                "expected":{"portraits":[state,"free","free","free"],"unhooks":[]}} for ms,state in
                [(0,"hooked"),(100,"hooked"),(200,"injured"),(300,"injured"),(400,"injured")]]
            frames[2]["missing"]=True;frames[3]["delay_ms"]=800
            report=evaluate(load_manifest(self.manifest(root,frames)),split="validation",detectors=FakeDetectors())
            self.assertEqual(report["unhooks"]["detected"],0)
            self.assertEqual(report["frames"]["missing"],1)
            self.assertEqual(report["frames"]["expired"],1)

    def test_manifest_rejects_leak_between_splits_and_parent_paths(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            p=self.manifest(root,[{"at_ms":0,"image":"../private.png","expected":{}}])
            with self.assertRaises(ValueError):load_manifest(p)
            p.write_text(json.dumps({"matches":[{"id":"same","split":"tuning","frames":[]},
                            {"id":"same","split":"validation","frames":[]}]}),encoding="utf-8")
            with self.assertRaises(ValueError):load_manifest(p)

    def test_same_frame_visual_inference_is_shared_across_consumers(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from unittest.mock import patch
        from dbd_tracker.game_state.observations import FrameStamp,FrameTime
        from dbd_tracker.recognition.detectors.scoreboard import ScoreboardDetector,ScoreboardEvidence
        image=Image.new("RGB",(640,360),"black")
        stamp=FrameTime(FrameStamp("same",1,1,1.))
        detector=ScoreboardDetector();started=Event();release=Event()
        def infer(_):
            started.set();release.wait(.5);return ScoreboardEvidence()
        with patch("dbd_tracker.recognition.detectors.scoreboard.inspect_scoreboard",side_effect=infer) as patched:
            with ThreadPoolExecutor(2) as pool:
                first=pool.submit(detector.inspect,image,stamp)
                self.assertTrue(started.wait(.3))
                second=pool.submit(detector.inspect,image,stamp)
                import time
                time.sleep(.04);release.set()
                self.assertEqual(first.result(),second.result())
            self.assertEqual(patched.call_count,1)

    def test_scoreboard_episode_latency_uses_first_positive_label(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            frames=[{"at_ms":at,"image":"frame.png","simulated_board":actual,"expected":{"scoreboard":expected}}
                    for at,expected,actual in [(0,False,False),(100,True,False),(300,True,True),(500,True,True),(900,False,False)]]
            report=evaluate(load_manifest(self.manifest(root,frames)),split="validation",detectors=FakeDetectors())
            self.assertEqual(report["scoreboard_episodes"]["expected"],1)
            self.assertEqual(report["scoreboard_episodes"]["detected"],1)
            self.assertEqual(report["scoreboard_episodes"]["within_1000_ms"],1)
            self.assertGreaterEqual(report["scoreboard_episodes"]["delay_ms"]["max"],200)

    def test_actual_visual_detector_at_different_resolutions_and_exposure(self):
        from PIL import ImageEnhance
        from test_recognition_0144 import scoreboard
        from dbd_tracker.recognition.detectors.scoreboard import inspect_scoreboard
        for size,exposure in [((1280,720),.75),((2560,1440),.55)]:
            with self.subTest(size=size):
                image=ImageEnhance.Brightness(scoreboard().resize(size)).enhance(exposure)
                self.assertTrue(inspect_scoreboard(image).strong)
