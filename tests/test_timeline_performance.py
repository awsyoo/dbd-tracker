from collections import OrderedDict
from unittest.mock import Mock,patch
import unittest
import numpy as np
from PIL import Image

from dbd_tracker.hook_timers import descriptor,score_bank,suggested_profile
from dbd_tracker.timeline import Observation,Recorder
from dbd_tracker.timeline_capture import ScanFrame,ExactOCR,performance_summary,read_observation,text_snapshot,read_text_snapshot


def legacy_descriptor(image):
    gray=np.asarray(image.convert("L").resize((36,36),Image.Resampling.BILINEAR),dtype=np.float32)
    if gray.std()<8:return None
    gy,gx=np.gradient(gray);magnitude=np.hypot(gx,gy)
    yy,xx=np.ogrid[:36,:36]
    magnitude[(xx-17.5)**2+(yy-17.5)**2>16**2]=0
    angle=(np.arctan2(gy,gx)+np.pi)%np.pi
    bins=np.minimum(7,(angle*8/np.pi).astype(int))
    values=[]
    for y in range(0,36,9):
        for x in range(0,36,9):
            hist=np.bincount(bins[y:y+9,x:x+9].ravel(),weights=magnitude[y:y+9,x:x+9].ravel(),minlength=8)
            values.extend(hist/(np.linalg.norm(hist)+1e-6))
    vec=np.asarray(values,dtype=np.float32);norm=np.linalg.norm(vec)
    return vec/norm if norm>.01 else None


class PerformanceTests(unittest.TestCase):
    def test_single_native_grab_negative_monitor_and_distinct_crops(self):
        im=Image.fromarray(np.arange(200*100*3,dtype=np.uint8).reshape(100,200,3))
        grab=Mock(return_value=im);check=Mock();active=Mock()
        f=ScanFrame((-200,-100,0,0),grab,check,active)
        for box in ((-200,-100,-100,-50),(-160,-70,-80,-10),(-15,-25,0,0)):
            true=im.crop(tuple(v-o for v,o in zip(box,(-200,-100,-200,-100))))
            self.assertEqual(f.capture(box).tobytes(),true.tobytes())
        grab.assert_called_once_with(bbox=(-200,-100,0,0),all_screens=True)
        self.assertEqual((f.grabs,f.crops,check.call_count,active.call_count),(1,3,2,3))
        active.side_effect=RuntimeError("cancelled")
        with self.assertRaises(RuntimeError):f.capture((-200,-100,-100,-50))

    def test_exact_cache_is_lazy_bounded_and_never_reuses_changed_pixels(self):
        engine=Mock();engine.read.return_value=[("4",.98)]
        factory=Mock(return_value=engine);cache=OrderedDict();reader=ExactOCR(factory,Mock(),cache)
        self.assertEqual(factory.call_count,0)
        a=Image.new("RGB",(20,20),(0,0,0));b=a.copy();b.putpixel((0,0),(1,0,0))
        reader.read(a);reader.read(a.copy());reader.read(b)
        self.assertEqual((reader.calls,reader.hits,engine.read.call_count),(2,1,2))
        # The cache holds digests and OCR results, never screenshot objects.
        for i in range(30):reader.read(Image.new("RGB",(3,3),(i,0,0)))
        self.assertEqual(len(cache),24)
        self.assertTrue(all(isinstance(k[2],bytes) and len(k[2])==16 for k in cache))

    def test_vectorized_features_equivalent(self):
        rng=np.random.default_rng(117)
        for size in ((36,36),(60,90),(11,12),(100,220)):
            for _ in range(25):
                im=Image.fromarray(rng.integers(0,256,(*size,3),dtype=np.uint8))
                a=legacy_descriptor(im);b=descriptor(im)
                if a is None or b is None:
                    self.assertIsNone(a);self.assertIsNone(b);continue
                np.testing.assert_allclose(a,b,atol=2e-7,rtol=1e-6)
        self.assertIsNone(descriptor(Image.new("RGB",(60,60),"#303030")))
        rows=rng.random((88,128),dtype=np.float32);v=rng.random(128,dtype=np.float32)
        self.assertAlmostEqual(score_bank(v,rows),float(np.max(rows@v)),places=4)

    def test_end_sampling_is_three_state(self):
        r=Recorder();r.begin(1,"map")
        # A skipped OCR read is not confirmation that the end screen vanished.
        r.observe(Observation(2,end=True))
        r.observe(Observation(2.4))
        r.observe(Observation(2.8))
        r.observe(Observation(4,end=True))
        self.assertEqual(r.status,"finished")
        r=Recorder();r.begin(1,"map");r.observe(Observation(2,end=True))
        r.observe(Observation(3,end=False));r.observe(Observation(4,end=True))
        self.assertEqual(r.status,"recording")
        r.observe(Observation(12,end=True));self.assertEqual(r.status,"recording")

    def test_read_observation_uses_one_snapshot_even_with_all_ocr_tasks(self):
        rect=(0,0,1920,1080);image=Image.new("RGB",(1920,1080),"#101010")
        grab=Mock(return_value=image);f=ScanFrame(rect,grab,Mock())
        ocr=Mock();ocr.read.return_value=[("4",.99)]
        p=suggested_profile()
        with patch("dbd_tracker.timeline_capture.classify_state",return_value=("injured",.95)),patch("dbd_tracker.timeline_capture.hud_objectives",return_value=("generator",None,"survivor")):
            obs,_,diag=read_observation(10,rect,f.capture,ocr,[p],True,True,True,False,True,True,{})
        self.assertTrue(obs.valid);self.assertEqual(obs.generators,4)
        self.assertEqual(f.grabs,1);self.assertEqual(f.crops,6)  # no top-bar scan while generators are visible
        self.assertEqual(ocr.read.call_count,6)

    def test_background_text_reuses_hud_and_retains_only_needed_pixels(self):
        rect=(-2560,0,0,1440)
        image=Image.new("RGB",(2560,1440),"white")
        profile=suggested_profile()
        observation=Observation(10,True,states=("injured","free","hooked","free"))
        for kind,lines in (("scores",[("HIT +300",.99)]),("name1",[("Some Player",.99),("BOT",.99)])):
            crops=text_snapshot(image,rect,profile,kind)
            self.assertLess(sum(c.width*c.height for c in crops),image.width*image.height*.10)
            ocr=Mock();ocr.read.return_value=lines
            with patch("dbd_tracker.timeline_capture.classify_state",side_effect=AssertionError("duplicate HUD recognition")):
                result,_=read_text_snapshot(observation,kind,crops,ocr)
            self.assertTrue(result.valid);self.assertEqual(result.states,observation.states)
            self.assertEqual(ocr.read.call_count,1)
            if kind=="name1":self.assertEqual((result.names[1],result.bot_slots),("Some Player",(1,)))
            else:self.assertTrue(result.scores)

    def test_opencv_thread_limit_is_lazy_and_idempotent(self):
        from dbd_tracker.performance_monitor import configure_opencv
        cv=configure_opencv()
        self.assertEqual(cv.getNumThreads(),1)
        self.assertIs(configure_opencv(),cv)

    def test_summary_is_bounded_and_p95_correct(self):
        d=[dict(total_ms=i,cpu_ms=1,capture_ms=2,ocr_ms=3,ocr_calls=2,ocr_cache_hits=1,native_grabs=1) for i in range(1,21)]
        s=performance_summary(d)
        self.assertEqual((s["samples"],s["mean_ms"],s["p95_ms"],s["native_grabs"],s["ocr_cache_hits"]),(20,10.5,19,20,20))
        self.assertEqual(performance_summary([]),{})
