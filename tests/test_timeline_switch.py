import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dbd_tracker.tracker import Store, config, validate_settings
from dbd_tracker.timeline import Observation
from dbd_tracker.timeline_capture import TimelineController


class FakeRoot:
    def __init__(self):self.jobs={};self.serial=0
    def after(self,delay,callback):
        self.serial+=1;self.jobs[self.serial]=callback;return self.serial
    def after_cancel(self,key):self.jobs.pop(key,None)


class TimelineSwitchTests(unittest.TestCase):
    def test_default_off_explicit_choice_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"config.json"
            self.assertFalse(config(p,require_nick=False)["timeline_enabled"])
            p.write_text('{"my_nickname":"Test","timeline_enabled":true}')
            self.assertTrue(config(p)["timeline_enabled"])
            self.assertFalse(validate_settings({"my_nickname":"Test"})["timeline_enabled"])

    def test_switch_stops_timer_flushes_interrupted_session_and_drops_stale_work(self):
        with tempfile.TemporaryDirectory() as d:
            root=FakeRoot();enabled=[False];find=Mock()
            c=TimelineController(root,Store(Path(d)/"db.sqlite").path,Path(d),find,lambda:False,lambda:enabled[0],lambda:[],lambda:"en")
            with patch("dbd_tracker.timeline_capture.Ocr") as ocr:
                c.start()
                self.assertFalse(root.jobs);self.assertIsNone(c.freeze())
                c.scan(c.generation,SimpleNamespace(bbox=(0,0,100,100)),[],"en",False,False,False,False)
                find.assert_not_called();ocr.assert_not_called()
                enabled[0]=True;c.sync_enabled()
                self.assertEqual(len(root.jobs),1)
                c.recorder.begin(10,"test");sid=c.recorder.id;c.ocr=object()
                old=c.generation
                c.results.put((old,Observation(12),"",None,{}))
                enabled[0]=False;c.sync_enabled()
                self.assertFalse(root.jobs);self.assertIsNone(c.ocr)
                self.assertGreater(c.generation,old);self.assertTrue(c.results.empty())
                self.assertEqual(c.store.live(sid)["status"],"interrupted")
                self.assertTrue(c.store.live(sid)["partial"])
                self.assertIsNone(c.freeze())
                c.tick();self.assertFalse(root.jobs)
                c.scan(old,SimpleNamespace(bbox=(0,0,100,100)),[],"en",False,False,False,False)
                ocr.assert_not_called();find.assert_not_called()
                enabled[0]=True;c.sync_enabled();self.assertEqual(len(root.jobs),1)
                c.sync_enabled();self.assertEqual(len(root.jobs),1)
                c.close();self.assertFalse(root.jobs)
