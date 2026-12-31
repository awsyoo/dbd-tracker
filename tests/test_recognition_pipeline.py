import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from dbd_tracker.capture.frame import CapturedPixels, Frame, WindowTarget
from dbd_tracker.capture_broker import CaptureCancelled


def frame(seq=1, generation=1, value=100):
    target = WindowTarget(2, 3, (-8, 10, 0, 16))
    return Frame(seq, generation, target, CapturedPixels(
        bytes([value])*target.byte_count, time.perf_counter_ns(), time.time_ns(),
        time.monotonic_ns()))


class RecognitionPipelineTests(unittest.TestCase):
    def imports(self):
        try:
            from dbd_tracker.recognition.pipeline import RecognitionPipeline
            from dbd_tracker.recognition.regions import Region
            from dbd_tracker.recognition.preprocessing import FrameProcessor, Preprocess
            from dbd_tracker.recognition.scheduler import Priority, PriorityScheduler
        except ModuleNotFoundError as exc:
            self.fail(f"Recognition foundation is missing: {exc}")
        return RecognitionPipeline, Region, FrameProcessor, Preprocess, Priority, PriorityScheduler

    def wait_pending(self, scheduler, count):
        end = time.monotonic()+2
        while time.monotonic()<end:
            if scheduler.stats()["pending"] == count:
                return
            time.sleep(.005)
        self.fail(f"Expected {count} waiting jobs, got {scheduler.stats()}")

    def test_regions_handle_negative_monitor_origin_and_normalization(self):
        _, Region, Processor, Preprocess, _, _ = self.imports()
        f = frame()
        region = Region(.25, 0, .75, .5)
        self.assertEqual(region.screen_box(f.target.bbox), (-6,10,-2,13))
        proc = Processor()
        view = proc.prepare(f)
        image = view.read(region, Preprocess(size=(8,6), grayscale=True))
        self.assertEqual((image.mode,image.size,image.getpixel((0,0))), ("L",(8,6),100))
        image.putpixel((0,0), 0)
        self.assertEqual(view.read(region, Preprocess(size=(8,6), grayscale=True)).getpixel((0,0)),100)
        self.assertEqual(proc.stats()["region_hits"],1)
        with self.assertRaises(ValueError):
            Region(-.1, 0, .5, .5)
        with self.assertRaises(ValueError):
            view.read((-9,10,-1,16))

    def test_prepared_frames_never_reuse_pixels_across_generation_and_cache_is_bounded(self):
        _, Region, Processor, _, _, _ = self.imports()
        proc=Processor(max_regions=2,max_region_bytes=40)
        old=frame(value=21)
        a=proc.prepare(old)
        for i in range(4):
            a.read((-8+i,10,-7+i,13))
        self.assertLessEqual(proc.stats()["regions"],2)
        self.assertLessEqual(proc.stats()["region_bytes"],40)
        new=frame(1,2,97)
        b=proc.prepare(new)
        self.assertIsNot(a,b)
        self.assertEqual(b.read(Region(0,0,.5,.5)).getpixel((0,0)),(97,97,97))
        # Late consumers may finish the original frame, but cannot replace the
        # active cache after a new capture generation.
        self.assertEqual(proc.prepare(old).read(Region(0,0,.5,.5)).getpixel((0,0)),(21,21,21))
        self.assertIs(proc.prepare(new),b)
        proc.prune(None)
        self.assertEqual(proc.stats()["regions"],0)

    def test_reuses_legacy_borrowed_frame_but_independent_copies_are_not_mutated(self):
        _, _, Processor, _, _, _ = self.imports()
        p=Processor();f=frame()
        a=p.image(f,f.target.bbox,borrow_full=True)
        self.assertIs(a,p.image(f,f.target.bbox,borrow_full=True))
        c=p.image(f,f.target.bbox)
        c.putpixel((0,0),(0,0,0))
        self.assertEqual(a.getpixel((0,0)),(100,100,100))

    def test_priority_is_applied_to_waiting_tasks_and_queue_remains_bounded(self):
        _, _, _, _, Priority, Scheduler = self.imports()
        scheduler=Scheduler(max_pending=2)
        release=threading.Event();entered=threading.Event()
        order=[]
        def blocker():
            entered.set()
            if not release.wait(3):raise TimeoutError("test blocker")
        with ThreadPoolExecutor(max_workers=4) as workers:
            active=workers.submit(scheduler.run,blocker)
            try:
                self.assertTrue(entered.wait(2))
                background=workers.submit(scheduler.run,lambda:order.append("background"),priority=Priority.BACKGROUND)
                self.wait_pending(scheduler,1)
                normal=workers.submit(scheduler.run,lambda:order.append("normal"),priority=Priority.NORMAL)
                self.wait_pending(scheduler,2)
                high=workers.submit(scheduler.run,lambda:order.append("high"),priority=Priority.HIGH)
                with self.assertRaises(CaptureCancelled):background.result(2)
                self.assertEqual(scheduler.stats()["pending"],2)
            finally:release.set()
            active.result(2);normal.result(2);high.result(2)
        self.assertEqual(order,["high","normal"])
        self.assertEqual(scheduler.stats()["evicted"],1)

    def test_latest_pending_job_replaces_stale_one_and_invalid_job_never_runs(self):
        _, _, _, _, Priority, Scheduler = self.imports()
        s=Scheduler(max_pending=3)
        release=threading.Event();entered=threading.Event();valid=threading.Event();valid.set()
        old_work=Mock();new_work=Mock(return_value=9)
        with ThreadPoolExecutor(max_workers=4) as ex:
            def block():
                entered.set()
                if not release.wait(3):raise TimeoutError("test blocker")
            running=ex.submit(s.run,block)
            try:
                self.assertTrue(entered.wait(2))
                old=ex.submit(s.run,old_work,key="hud")
                self.wait_pending(s,1)
                latest=ex.submit(s.run,new_work,key="hud")
                with self.assertRaises(CaptureCancelled):old.result(2)
                stale_work=Mock()
                stale=ex.submit(s.run,stale_work,valid=valid.is_set,priority=Priority.HIGH)
                self.wait_pending(s,2)
                valid.clear()
                with self.assertRaises(CaptureCancelled):stale.result(2)
            finally:release.set()
            running.result(2)
            self.assertEqual(latest.result(2),9)
        old_work.assert_not_called();stale_work.assert_not_called()
        new_work.assert_called_once()

    def test_inflight_stale_result_is_discarded_and_exception_releases_capacity(self):
        _, _, _, _, _, Scheduler = self.imports()
        s=Scheduler()
        valid=threading.Event();valid.set()
        def expired():
            valid.clear()
            return 7
        with self.assertRaises(CaptureCancelled):s.run(expired,valid=valid.is_set)
        def error():raise RuntimeError("detector failed")
        with self.assertRaisesRegex(RuntimeError,"detector failed"):s.run(error)
        self.assertEqual(s.run(lambda:42),42)
        self.assertEqual(s.stats()["active"],0)
        self.assertEqual(s.stats()["failed"],1)

    def test_critical_scoreboard_is_independent_of_live_ocr(self):
        Pipeline, _, _, _, _, _ = self.imports()
        p=Pipeline()
        started=threading.Event();release=threading.Event()
        with ThreadPoolExecutor(max_workers=2) as ex:
            def blocked():
                started.set()
                if not release.wait(3):raise TimeoutError("test blocker")
            live=ex.submit(p.live_scheduler.run,blocked)
            try:
                self.assertTrue(started.wait(2))
                self.assertEqual(ex.submit(p.run_retained,lambda:"original").result(1),"original")
            finally:release.set()
            live.result(2)
        p.close()

    def test_detector_result_keeps_capture_stamp_and_rejects_expired_live_frame(self):
        Pipeline, Region, _, _, _, _ = self.imports()
        p=Pipeline()
        f=frame()
        result=p.analyze_live(f,"portrait",lambda view:view.read(Region(0,0,.5,.5)).size,max_age=5)
        self.assertEqual(result.value,(4,3))
        self.assertEqual((result.frame.frame_id,result.frame.window_epoch,result.frame.sequence),
                         (f.frame_id,f.generation,f.sequence))
        with self.assertRaises(CaptureCancelled):
            p.analyze_live(f,"portrait",lambda view:42,max_age=0)
        p.close()

    def test_shared_ocr_uses_one_scheduler_and_cancels_queued_guard(self):
        Pipeline, _, _, _, Priority, _ = self.imports()
        p=Pipeline()
        gate=threading.Event();entered=threading.Event();valid=threading.Event();valid.set()
        def blocked(*args,**kwargs):
            entered.set()
            if not gate.wait(3):raise TimeoutError("test blocker")
        first=p.live_ocr.get("en",lambda:blocked)
        fn=Mock(return_value="ready");second=p.live_ocr.get("ru",lambda:fn)
        with ThreadPoolExecutor(max_workers=2) as ex:
            running=ex.submit(first,"image")
            try:
                self.assertTrue(entered.wait(2))
                def queued():
                    with p.live_ocr.guard(valid.is_set,priority=Priority.MEDIUM,key="phase"):
                        return second("image")
                waiting=ex.submit(queued)
                self.wait_pending(p.live_scheduler,1)
                valid.clear()
                with self.assertRaises(CaptureCancelled):waiting.result(2)
                fn.assert_not_called()
            finally:gate.set()
            running.result(2)
        self.assertEqual(second("image"),"ready")
        p.close()

    def test_wait_expiry_is_checked_before_admission_after_slot_releases(self):
        _, _, _, _, _, Scheduler = self.imports()
        clock=[0.]
        s=Scheduler(clock=lambda:clock[0])
        release=threading.Event();entered=threading.Event()
        waiting=threading.Event();resume=threading.Event();calls=[0]
        work=Mock()
        def blocker():
            entered.set()
            if not release.wait(3):raise TimeoutError("test blocker")
        def valid():
            calls[0]+=1
            if calls[0]==2:
                waiting.set()
                if not resume.wait(3):raise TimeoutError("test waiter")
            return True
        with ThreadPoolExecutor(max_workers=2) as ex:
            active=ex.submit(s.run,blocker)
            try:
                self.assertTrue(entered.wait(2))
                queued=ex.submit(s.run,work,valid=valid,max_wait=1.)
                self.assertTrue(waiting.wait(2))
                clock[0]=2.
                release.set();active.result(2)
                resume.set()
                with self.assertRaises(CaptureCancelled):queued.result(2)
            finally:release.set();resume.set()
        work.assert_not_called()

    def test_newer_detector_frame_supersedes_inflight_and_rejects_out_of_order(self):
        Pipeline, _, _, _, _, _ = self.imports()
        p=Pipeline()
        first=frame(1);second=frame(2);next_epoch=frame(1,2);entered=threading.Event();release=threading.Event()
        def slow(view):
            entered.set()
            if not release.wait(3):raise TimeoutError("test blocker")
            return "old"
        with ThreadPoolExecutor(max_workers=2) as ex:
            old=ex.submit(p.analyze_live,first,"portrait",slow,max_age=5)
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(p.analyze_live(second,"portrait",lambda v:"new",max_age=5).value,"new")
                with self.assertRaises(CaptureCancelled):
                    p.analyze_live(first,"portrait",lambda v:"wrong",max_age=5)
                self.assertEqual(p.analyze_live(next_epoch,"phase",lambda v:"epoch",max_age=5).value,"epoch")
                with self.assertRaises(CaptureCancelled):
                    p.analyze_live(second,"other_detector",lambda v:"wrong",max_age=5)
            finally:release.set()
            with self.assertRaises(CaptureCancelled):old.result(2)
        p.close()

    def test_revision_aware_admission_cannot_replace_newer_pending_work(self):
        _, _, _, _, _, Scheduler = self.imports()
        s=Scheduler();release=threading.Event();entered=threading.Event()
        def blocker():
            entered.set()
            if not release.wait(3):raise TimeoutError("test blocker")
        with ThreadPoolExecutor(max_workers=2) as ex:
            running=ex.submit(s.run,blocker)
            try:
                self.assertTrue(entered.wait(2))
                new=ex.submit(s.run,lambda:"new",key="hud",revision=(2,1))
                self.wait_pending(s,1)
                with self.assertRaises(CaptureCancelled):
                    s.run(lambda:"old",key="hud",revision=(1,99))
            finally:release.set()
            running.result(2);self.assertEqual(new.result(2),"new")

    def test_freshness_and_nested_ocr_guard_preserve_explicit_none(self):
        Pipeline, _, _, _, _, _ = self.imports()
        from dbd_tracker.recognition.validation import fresh
        self.assertTrue(fresh(10,3,now=12.9))
        self.assertFalse(fresh(10,3,now=13.1))
        self.assertFalse(fresh(15,3,now=10))
        self.assertFalse(fresh(float("nan"),3,now=10))
        self.assertFalse(fresh(None,3,now=10))
        self.assertTrue(fresh(None,3,now=10,allow_missing=True))
        p=Pipeline()
        with p.live_ocr.guard(lambda:True,max_wait=None):
            with p.live_ocr.guard(lambda:True,max_wait=1.):
                self.assertEqual(p.live_ocr.local.max_wait,1.)
            self.assertIsNone(p.live_ocr.local.max_wait)
        self.assertFalse(hasattr(p.live_ocr.local,"max_wait"))
        p.close()

    def test_capture_adapter_uses_processor_and_does_not_change_f9(self):
        Pipeline, _, _, _, _, _ = self.imports()
        from dbd_tracker.capture.adapter import CaptureAdapter
        from dbd_tracker.capture.buffer import FrameBuffer
        from dbd_tracker.capture.service import CaptureStatus
        from dbd_tracker.capture.window_manager import Selection, WindowStatus
        f=frame();buf=FrameBuffer();gen=buf.begin(f.target)
        self.assertEqual(gen,f.generation)
        self.assertTrue(buf.publish(f))
        service=SimpleNamespace(selection=lambda:Selection(WindowStatus.AVAILABLE,f.target),
            status=CaptureStatus.RUNNING,buffer=buf,metrics=lambda:SimpleNamespace(captured_frames=1),
            close=lambda:True)
        p=Pipeline();a=CaptureAdapter(service,processor=p.frames)
        first,_=a.capture(f.target,"phase",f.target.bbox,lambda:True,borrow_full=True)
        second,_=a.capture(f.target,"timeline",f.target.bbox,lambda:True,borrow_full=True)
        self.assertIs(first,second)
        self.assertEqual(p.frames.stats()["borrow_hits"],1)
        request=a.begin_key();buf.invalidate()
        self.assertIs(a.key_frame(request),f)
        self.assertEqual(a.key_frame(request).image().getpixel((0,0)),(100,100,100))
        a.close();p.close()


if __name__=="__main__":
    unittest.main()
