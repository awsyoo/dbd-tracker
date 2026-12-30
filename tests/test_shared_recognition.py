import gc
import tempfile
import threading
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock,patch
from PIL import Image

from dbd_tracker.capture_broker import CaptureBroker,CaptureCancelled
from dbd_tracker.recognition_cache import ExactFeatures,OCRPool
from dbd_tracker.timeline_capture import ScanFrame,TimelineController
from dbd_tracker.timeline import Observation
from dbd_tracker.hook_timers import TimerController,suggested_profile,HudObservation


class SharedRecognitionTests(unittest.TestCase):
    def setUp(self):
        self.game=SimpleNamespace(hwnd=5,bbox=(-200,-100,0,0))
        self.clock=[10.]
        self.image=Image.new("RGB",(200,100),"red")
        self.grab=Mock(return_value=self.image)
        self.broker=CaptureBroker(self.grab,lambda:self.clock[0])
        self.valid=lambda:True

    def test_four_modules_share_but_same_module_requires_new_frame(self):
        for name,box in [("timers",(-200,-100,-100,-50)),("maps",(-100,-50,0,0)),
                         ("timeline",self.game.bbox),("streamers",self.game.bbox)]:
            crop,native=self.broker.capture(self.game,name,box,self.valid)
            self.assertEqual(crop.size,(box[2]-box[0],box[3]-box[1]))
            self.assertEqual(native,name=="timers")
            crop.putpixel((0,0),(0,0,0))
        self.assertEqual(self.broker.stats(),{"native_grabs":1,"shared_grabs":3,"requests":4})
        self.assertEqual(self.image.getpixel((0,0)),(255,0,0))
        self.assertTrue(self.broker.capture(self.game,"timers",self.game.bbox,self.valid)[1])
        self.assertEqual(self.grab.call_count,2)

    def test_crop_only_scanners_borrow_full_frame_without_copy(self):
        first,native=self.broker.capture(self.game,"phase",self.game.bbox,self.valid,borrow_full=True)
        second,shared=self.broker.capture(self.game,"timeline",self.game.bbox,self.valid,borrow_full=True)
        self.assertIs(first,self.image);self.assertIs(second,first)
        self.assertTrue(native);self.assertFalse(shared)
        independent,_=self.broker.capture(self.game,"other",self.game.bbox,self.valid)
        independent.putpixel((0,0),(0,0,0))
        self.assertEqual(first.getpixel((0,0)),(255,0,0))
        self.assertEqual(self.grab.call_count,1)

    def test_timestamp_is_original_shared_capture_not_consumer_time(self):
        def grab(**kwargs):
            self.clock[0]=10.04
            return self.image
        self.broker._grab=grab
        _,native,at=self.broker.capture(self.game,"maps",self.game.bbox,self.valid,include_timestamp=True)
        self.assertTrue(native);self.assertAlmostEqual(at,10.02)
        self.clock[0]=10.09
        _,native,at2=self.broker.capture(self.game,"timers",self.game.bbox,self.valid,include_timestamp=True)
        self.assertFalse(native);self.assertEqual(at2,at)

    def test_single_module_uses_only_requested_crop(self):
        self.broker.can_share=lambda:False
        box=(-200,-100,-100,-50)
        self.grab.return_value=Image.new("RGB",(100,50))
        img,native=self.broker.capture(self.game,"timers",box,self.valid)
        self.assertTrue(native);self.assertEqual(img.size,(100,50))
        self.grab.assert_called_once_with(bbox=box,all_screens=True)
        self.assertIsNone(self.broker._frame)

    def test_expiry_geometry_focus_and_cancel(self):
        self.broker.capture(self.game,"maps",self.game.bbox,self.valid)
        self.clock[0]+=.14
        self.assertTrue(self.broker.capture(self.game,"timers",self.game.bbox,self.valid)[1])
        other=SimpleNamespace(hwnd=7,bbox=self.game.bbox)
        self.assertTrue(self.broker.capture(other,"timeline",other.bbox,self.valid)[1])
        with self.assertRaises(CaptureCancelled):
            self.broker.capture(other,"maps",other.bbox,lambda:False)
        self.assertTrue(self.broker.capture(other,"maps",other.bbox,self.valid)[1])
        self.broker.prune(True)
        self.assertTrue(self.broker.capture(other,"timeline",other.bbox,self.valid)[1])
        self.broker.close()
        with self.assertRaises(CaptureCancelled):
            self.broker.capture(other,"maps",other.bbox,self.valid)

    def test_concurrent_calls_serialize_and_revalidate(self):
        started=threading.Event();release=threading.Event()
        def grab(**kwargs):
            started.set();self.assertTrue(release.wait(2));return self.image
        self.broker._grab=Mock(side_effect=grab)
        results=[]
        def run(name,valid):
            try:results.append((name,self.broker.capture(self.game,name,self.game.bbox,valid)[1]))
            except CaptureCancelled:results.append((name,"cancelled"))
        a=threading.Thread(target=run,args=("maps",self.valid));a.start()
        self.assertTrue(started.wait(2))
        b=threading.Thread(target=run,args=("timers",lambda:False));b.start()
        release.set();a.join(2);b.join(2)
        self.assertFalse(a.is_alive() or b.is_alive())
        self.assertCountEqual(results,[("maps",True),("timers","cancelled")])
        self.assertEqual(self.broker._grab.call_count,1)

    def test_timeline_metrics_do_not_count_reused_snapshot_as_native(self):
        self.broker.capture(self.game,"maps",self.game.bbox,self.valid)
        f=ScanFrame(self.game.bbox,self.grab,Mock(),shared_capture=lambda:self.broker.capture(self.game,"timeline",self.game.bbox,self.valid))
        f.capture((-200,-100,-100,-50));f.capture((-100,-50,0,0))
        self.assertEqual((f.grabs,f.shared_grabs,f.crops,self.grab.call_count),(0,1,2,1))

    def test_exact_feature_cache_distinguishes_one_pixel_and_function(self):
        cache=ExactFeatures(limit=2);fn=Mock(return_value=1);other=Mock(return_value=2)
        a=Image.new("RGB",(40,40));b=a.copy();b.putpixel((0,0),(1,0,0))
        cache.read(fn,a);cache.read(fn,a.copy());cache.read(fn,b);cache.read(other,a)
        self.assertEqual((fn.call_count,other.call_count,cache.hits,len(cache.cache)),(2,1,1,2))
        cache.read(fn,a)
        self.assertEqual(fn.call_count,3)

    def test_pool_reuses_same_language_and_releases_unowned_engine(self):
        pool=OCRPool();factory=Mock(side_effect=lambda:Mock(return_value="ok"))
        first=pool.get(("models","en"),factory);second=pool.get(("models","en"),factory)
        self.assertIs(first,second)
        self.assertEqual(first("x",use_cls=False),"ok")
        russian=pool.get(("models","ru"),factory)
        self.assertIsNot(first,russian);self.assertEqual(factory.call_count,2)
        del first,second;gc.collect()
        self.assertNotIn(("models","en"),pool.engines)
        pool.get(("models","en"),factory)
        self.assertEqual(factory.call_count,3)

    def test_shared_ocr_checks_cancellation_before_inference(self):
        pool=OCRPool();raw=Mock(return_value="ok")
        engine=pool.get("en",lambda:raw)
        with pool.guard(lambda:False):
            with self.assertRaises(CaptureCancelled):engine("cancelled")
        raw.assert_not_called()
        self.assertEqual(engine("ok"),"ok")

    def test_gameplay_signal_requires_fresh_recording(self):
        with tempfile.TemporaryDirectory() as d:
            enabled=[True]
            c=TimelineController(Mock(),Path(d)/"db.sqlite",Path(d),Mock(),lambda:False,lambda:enabled[0],lambda:[],lambda:"en")
            c.recorder.begin(10,"map");c.last_game=self.game
            c.last_observation=Observation(11,valid=True);c.last_observation_at=11
            self.assertTrue(c.confirmed_gameplay(12))
            self.assertFalse(c.confirmed_gameplay(13))
            enabled[0]=False
            self.assertFalse(c.confirmed_gameplay(12))

    def test_backoff_never_slows_confirmed_active_tracking(self):
        with tempfile.TemporaryDirectory() as d:
            timers=TimerController(Mock(),Path(d),Mock())
            timers.hud_misses=3
            self.assertEqual(timers.scan_interval(20),.60)
            timers.active="killer";timers.slots["killer"][0].armed=True
            self.assertEqual(timers.scan_interval(20),.15)
            timers.hud_misses=0;timers.slots["killer"][0].armed=False
            self.assertEqual(timers.scan_interval(20),.15)
            timeline=TimelineController(Mock(),Path(d)/"db.sqlite",Path(d),Mock(),lambda:False,lambda:True,lambda:[],lambda:"en")
            timeline.idle_misses=3
            self.assertEqual(timeline.scan_interval(),1.5)
            timeline.recorder.begin(20,"map")
            self.assertEqual(timeline.scan_interval(),.20)

    def test_duplicate_timer_layouts_compute_four_features_not_eight(self):
        with tempfile.TemporaryDirectory() as d:
            game=SimpleNamespace(bbox=(0,0,1920,1080))
            c=TimerController(Mock(),Path(d),lambda:game)
            profile=suggested_profile()
            im=Image.effect_noise((1920,1080),50).convert("RGB")
            from dbd_tracker.hook_timers import core_box
            boxes=[core_box(x) for x in profile.centres(game.bbox)]
            l=min(b[0] for b in boxes);t=min(b[1] for b in boxes);r=max(b[2] for b in boxes);b=max(b[3] for b in boxes)
            c.capture_broker=Mock()
            c.capture_broker.capture.return_value=(im.crop((l,t,r,b)),False,1.)
            with patch("dbd_tracker.hook_timers.observe_icon",return_value=HudObservation(None)) as detect:
                c._scan(c.generation,game,{"killer":profile,"survivor":profile})
                self.assertEqual(detect.call_count,4)
                generation,result,error,captured_at=c.results.get_nowait()
                self.assertGreater(captured_at,0)
                self.assertFalse(error);self.assertEqual(len(result["killer"]),4);self.assertEqual(len(result["survivor"]),4)
