import threading
import time
import unittest
from types import SimpleNamespace

from dbd_tracker.capture.adapter import CaptureAdapter
from dbd_tracker.capture.buffer import FrameBuffer
from dbd_tracker.capture.frame import CapturedPixels, Frame, WindowTarget
from dbd_tracker.capture.service import CaptureStatus
from dbd_tracker.capture.window_manager import Selection, WindowStatus
from dbd_tracker.capture_broker import CaptureCancelled


class SharedAdapterTests(unittest.TestCase):
    def setUp(self):
        self.target = WindowTarget(42, 51, (-2, 4, 2, 7))
        self.buffer = FrameBuffer()
        self.generation = self.buffer.begin(self.target)
        self.selection = Selection(WindowStatus.AVAILABLE, self.target)
        self.service = SimpleNamespace(
            selection=lambda: self.selection,
            status=CaptureStatus.RUNNING, buffer=self.buffer,
            metrics=lambda: SimpleNamespace(captured_frames=self.buffer.size),
            close=lambda: True)
        self.adapter = CaptureAdapter(self.service, timeout=.06)
        self.at = time.perf_counter_ns() - 100_000_000

    def put(self, sequence, value=100):
        frame = Frame(sequence, self.generation, self.target,
                      CapturedPixels(bytes([value])*36, self.at+sequence, time.time_ns(), 123456000000))
        self.assertTrue(self.buffer.publish(frame))
        return frame

    def test_multiple_consumers_borrow_the_same_frame_but_not_twice_each(self):
        self.put(1)
        a, native, at = self.adapter.capture(self.target, "phase", self.target.bbox,
                                             lambda: True, include_timestamp=True, borrow_full=True)
        b, _ = self.adapter.capture(self.target, "timeline", self.target.bbox,
                                     lambda: True, borrow_full=True)
        self.assertFalse(native)
        self.assertEqual(at, 123.456)
        self.assertIs(a,b)
        with self.assertRaises(CaptureCancelled):
            self.adapter.capture(self.target,"phase",self.target.bbox,lambda: True)
        self.put(2, 101)
        c,_ = self.adapter.capture(self.target,"phase",self.target.bbox,lambda: True)
        self.assertEqual(c.getpixel((0,0)),(101,101,101))

    def test_f9_retains_exact_image_after_window_and_buffer_change(self):
        old=self.put(1,90)
        request=self.adapter.begin_key()
        self.assertIs(request.pinned,old)
        self.buffer.invalidate()
        self.selection=Selection(WindowStatus.MISSING)
        self.assertIs(self.adapter.key_frame(request),old)
        self.assertEqual(old.image().getpixel((0,0)),(90,90,90))

    def test_requires_foreground_for_watch_and_does_not_capture_other_window(self):
        self.put(1)
        self.selection=Selection(WindowStatus.AVAILABLE,self.target,foreground=False)
        self.assertIsNone(self.adapter.find_window())
        self.assertEqual(self.adapter.find_window(False),self.target)
        with self.assertRaises(CaptureCancelled):
            self.adapter.watch("scoreboard_watch")
        image,at=self.adapter.background_capture(self.target,lambda: True)
        self.assertEqual(image.size,(4,3))
        self.selection=Selection(WindowStatus.MINIMIZED,self.target)
        with self.assertRaises(CaptureCancelled):
            self.adapter.background_capture(self.target,lambda: True)

    def test_invalid_generation_is_rejected_after_crop(self):
        self.put(1)
        old_image=self.adapter._image
        def image(*args):
            result=old_image(*args)
            self.buffer.begin(self.target)
            return result
        self.adapter._image=image
        with self.assertRaises(CaptureCancelled):
            self.adapter.capture(self.target,"maps",self.target.bbox,lambda: True)

    def test_f9_not_retargeted_to_a_new_window(self):
        request=self.adapter.begin_key()
        self.assertIsNone(request.pinned)
        self.selection=Selection(WindowStatus.AVAILABLE,WindowTarget(99,100,self.target.bbox))
        with self.assertRaises(CaptureCancelled):
            self.adapter.key_frame(request,timeout=.05)

    def test_manual_capture_admission_does_not_evict_accepted_snapshots(self):
        from dbd_tracker.auto_record import ScoreboardInbox,ScoreboardSnapshot
        from unittest.mock import patch
        q=ScoreboardInbox()
        snaps=[ScoreboardSnapshot(i,i) for i in range(4)]
        with patch("dbd_tracker.auto_record.scoreboard_signature", side_effect=lambda image:image), patch(
            "dbd_tracker.auto_record.same_scoreboard", side_effect=lambda a,b:a==b):
            for snap in snaps[:3]:
                self.assertTrue(q.offer_manual(snap))
            self.assertFalse(q.offer_manual(snaps[3]))
        self.assertEqual(q.rejected_manual,1)
        self.assertEqual([q.claim_request(False)[1] for _ in range(3)],snaps[:3])
