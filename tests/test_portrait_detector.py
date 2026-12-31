import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from dbd_tracker.capture_broker import CaptureCancelled
from dbd_tracker.hook_timers import TimerController, suggested_profile
from dbd_tracker.timeline_capture import read_observation


class PortraitDetectorTests(unittest.TestCase):
    def get(self):
        try:
            from dbd_tracker.recognition.detectors.portraits import PortraitDetector, PortraitReading
        except ModuleNotFoundError as exc:
            self.fail(f"Shared portrait detector absent: {exc}")
        return PortraitDetector, PortraitReading

    def test_shared_exact_pixels_are_classified_once_for_all_consumers(self):
        Detector, Reading = self.get()
        d=Detector(max_entries=2)
        image=Image.new("RGB",(40,40),"red")
        with patch("dbd_tracker.timeline_hud.classify_state",return_value=("injured",.92)) as classify:
            self.assertEqual(d.read_state(image),("injured",.92))
            self.assertEqual(d.read(image.copy()),Reading("injured",.92))
            self.assertEqual(classify.call_count,1)
            changed=image.copy();changed.putpixel((0,0),(1,2,3))
            d.read(changed);d.read(Image.new("RGB",(40,40),"green"))
            self.assertEqual(d.stats()["cached"],2)
            d.read(image)
            self.assertEqual(classify.call_count,4)

    def test_parallel_consumers_share_one_inflight_inference(self):
        Detector, _ = self.get()
        d=Detector();im=Image.new("RGB",(32,32))
        entered=threading.Event();release=threading.Event()
        def classify(*args,**kwargs):
            entered.set()
            if not release.wait(2):raise RuntimeError("test timeout")
            return "hooked",.94
        with patch("dbd_tracker.timeline_hud.classify_state",side_effect=classify) as classifier:
            with ThreadPoolExecutor(max_workers=2) as pool:
                a=pool.submit(d.read,im)
                try:
                    self.assertTrue(entered.wait(1))
                    b=pool.submit(d.read,im.copy())
                finally:release.set()
                self.assertEqual(a.result(2),b.result(2))
            self.assertEqual(classifier.call_count,1)

    def test_calibration_is_shared_versioned_and_invalid_references_rejected(self):
        Detector, _ = self.get()
        d=Detector();im=Image.new("RGB",(20,20))
        valid=np.ones(128).tolist()
        with patch("dbd_tracker.timeline_hud.classify_state",return_value=("free",.9)) as classify:
            d.read(im)
            d.set_references({"injured":[[1],valid,[float("nan")]*128]})
            d.read(im)
            self.assertEqual(classify.call_count,2)
            self.assertEqual(len(classify.call_args.kwargs["local_refs"]["injured"]),1)
            d.set_references({"injured":[valid]})
            d.read(im)
            self.assertEqual(classify.call_count,2)

    def test_unknown_and_deep_wound_are_distinct_and_no_false_state(self):
        Detector, Reading = self.get()
        d=Detector();image=Image.new("RGB",(20,20))
        with patch("dbd_tracker.timeline_hud.classify_state",side_effect=[("free",.9),("hooked",float("nan")),("dead",.2),(None,.97)]):
            samples=[image.copy() for _ in range(4)]
            for i,im in enumerate(samples):im.putpixel((0,0),(i,0,0))
            with patch("dbd_tracker.timeline_hud.deep_wound",return_value=True):
                result=d.with_wound(d.read(samples[0]),image)
                self.assertEqual(result.state,"injured")
                self.assertIs(result.deep_wound,True)
                for im in samples[1:]:
                    self.assertIsNone(d.with_wound(d.read(im),image).state)

    def test_timer_and_timeline_accept_same_detector_readings_without_legacy_reclassification(self):
        Detector, Reading = self.get()
        detector=Detector()
        rect=(0,0,1920,1080);p=suggested_profile()
        image=Image.new("RGB",(1920,1080))
        def crop(box):return image.crop(box)
        with patch("dbd_tracker.timeline_hud.classify_state",return_value=("free",.93)),patch(
                  "dbd_tracker.timeline_hud.deep_wound",return_value=True),patch(
                  "dbd_tracker.timeline_capture.hud_objectives",return_value=("generator",3,"killer")):
            o,_,_=read_observation(1.,rect,crop,None,[p],recording=True,read_end=False,
                read_banner=False,read_scores=False,read_counter=False,sampled={"activity"},
                portrait_detector=detector)
            readings=detector.read_slots(crop,p.centres(rect),with_wounds=True)
        self.assertEqual(o.states,tuple(r.state for r in readings))
        self.assertEqual(o.deep_wounds,(True,)*4)
        with TemporaryDirectory() as tmp:
            timers=TimerController(Mock(),Path(tmp),Mock())
            timers.portrait_detector=detector
            with patch("dbd_tracker.hook_timers.classify_live_icon",side_effect=AssertionError("independent classifier")):
                for at in (1.,1.2,1.4):timers._observe({"killer":list(readings)},at)
            self.assertEqual(timers.last_states["killer"],list(o.states))
            self.assertEqual([slot.stable for slot in timers.slots["killer"]],list(o.states))


if __name__=="__main__":unittest.main()
