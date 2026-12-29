"""Live HUD must keep recording while a native text recognition call is stalled."""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PIL import Image

from dbd_tracker.timeline_capture import TimelineController, read_observation
from dbd_tracker.timeline import Observation, parse_scores
from dbd_tracker.tracker import Store
from dbd_tracker.hook_timers import Slot, suggested_profile, HudObservation, TimerController
from dbd_tracker.game_phase import PhaseController, Evidence


class LiveHudLatencyTests(unittest.TestCase):
    def controller(self,d,game):
        return TimelineController(Mock(),Store(Path(d)/"db.sqlite").path,Path(d),lambda:game,
                                  lambda:False,lambda:True,lambda:[suggested_profile()],lambda:"en")

    def test_hud_records_hit_and_unhook_while_ocr_is_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            game=SimpleNamespace(bbox=(0,0,1920,1080))
            c=self.controller(d,game)
            c.features=SimpleNamespace(read=lambda fn,im:fn(im),hits=0,calls=0)
            c.recorder.begin(time.monotonic()-1,"map")
            image=Image.new("RGB",(1920,1080))
            entered=threading.Event();release=threading.Event()
            def slow_read(_):
                entered.set()
                if not release.wait(5):raise RuntimeError("test timed out")
                return [("HIT +300",.99)]
            engine=Mock();engine.read.side_effect=slow_read
            p=suggested_profile()
            def feed(states):
                with patch("dbd_tracker.timeline_capture.classify_state",side_effect=[(state,.95) for state in states]):
                    # Text receives the same frame and is deliberately blocked.
                    c.scan(c.generation,game,[p],"en",True,True,True,False)
                g,o,error,profile,diag=c.results.get(timeout=.5)
                self.assertFalse(error);self.assertEqual(diag["performance"]["ocr_calls"],0)
                c.recorder.observe(o)
            # Keep the asynchronous detector deterministic: classify by frame,
            # not by a shared mock side-effect sequence.
            status=["free","hooked","free","free"]
            with patch("PIL.ImageGrab.grab",return_value=image),patch("dbd_tracker.timeline_capture.Ocr",return_value=engine),patch("dbd_tracker.timeline_capture.hud_objectives",return_value=("generator",5,"killer")):
                # Patch only text inference when the first HUD scan has been
                # published, so it cannot consume the HUD classification mock.
                original=read_observation
                def separate(*args,**kw):
                    if args[3] is not None:
                        args[3].read(image)
                        return Observation(args[0],True,scores=parse_scores([("HIT +300",.99)])),p,{}
                    return original(*args,**kw)
                with patch("dbd_tracker.timeline_capture.read_observation",side_effect=separate):
                    try:
                        feed(status);self.assertTrue(entered.wait(1))
                        feed(status)
                        self.assertEqual(c.recorder.stable[1],"hooked")
                        feed(["injured","injured","free","free"])
                        feed(["injured","injured","free","free"])
                        self.assertEqual(c.recorder.stable[:2],["injured","injured"])
                        self.assertIn("unhook",[e.type for e in c.recorder.events])
                        self.assertIn("injured",[e.type for e in c.recorder.events])
                        self.assertNotIn("gap",[e.type for e in c.recorder.events])
                        self.assertTrue(c.text_worker.is_alive())
                        self.assertEqual(engine.read.call_count,1)
                    finally:
                        release.set()
                        if c.text_worker:c.text_worker.join(2)
                last=c.recorder.last
                c.apply_text_results(time.monotonic())
                self.assertEqual(c.recorder.last,last)
                self.assertEqual(c.recorder.stable[:2],["injured","injured"])
            c.close()

    def test_late_text_cannot_affect_new_session_or_overwrite_shape(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.controller(d,None);r=c.recorder;r.begin(1,"map");r.last=9
            def push(kind,o,epoch=None,session=None):
                c.text_results.put((c.generation,c.text_epoch if epoch is None else epoch,r if session is None else session,kind,o,{},None,""))
            push("name0",Observation(4,True,names=("old",None,None,None)),epoch=c.text_epoch-1)
            push("name0",Observation(4,True,names=("new",None,None,None)))
            c.last_shape_counter=8
            push("counter",Observation(7,True,generators=2))
            c.apply_text_results(9)
            self.assertEqual(r.names,{"0":"new"});self.assertIsNone(r.gen_pending);self.assertEqual(r.last,9)
            c.close()

    def test_counter_fallback_confirms_two_distinct_sparse_frames(self):
        with tempfile.TemporaryDirectory() as d:
            c=self.controller(d,None);r=c.recorder;r.begin(1,"map");r.gen=5
            for at in (2.,7.):
                r.last=at
                c.text_results.put((c.generation,c.text_epoch,r,"counter",Observation(at,True,generators=4),{},None,""))
                c.apply_text_results(at+.1)
                if at==2.:self.assertEqual(r.gen,5)
            self.assertEqual(r.gen,4)
            self.assertEqual(sum(e["type"]=="generator" for e in c.store.live(r.id)["events"]),1)
            c.close()

    def test_timer_uses_timeline_hint_for_unknown_icon(self):
        with tempfile.TemporaryDirectory() as d:
            c=TimerController(Mock(),Path(d),lambda:None)
            c.settings.ds=True;c.settings.profiles["killer"]=suggested_profile()
            def obs(state):return HudObservation(None,False,True,(state,.93))
            for t in (10.,10.1,10.2):
                c._observe({"killer":[obs("free"),obs("hooked"),obs("free"),obs("free")]},t)
            self.assertTrue(c.slots["killer"][1].armed)
            for t in (10.3,10.4):
                c._observe({"killer":[obs("free"),obs("injured"),obs("free"),obs("free")]},t)
            self.assertGreater(c.slots["killer"][1].ds_start,0.)
            c.close()

    def test_two_strong_release_frames_trigger_earlier(self):
        s=Slot()
        for t in (10,10.1,10.2):s.observe("hooked",t,0,strong=True)
        self.assertFalse(s.observe("injured",10.3,0,strong=True))
        self.assertTrue(s.observe("injured",10.4,0,strong=True))
        self.assertAlmostEqual(s.ds_start,10.25)

    def test_partial_hud_keeps_recent_coherent_layout_only(self):
        p=suggested_profile();rect=(0,0,1920,1080);history={}
        capture=lambda box:Image.new("RGB",(box[2]-box[0],box[3]-box[1]))
        with patch("dbd_tracker.timeline_capture.hud_objectives",return_value=(None,None,None)),patch("dbd_tracker.timeline_capture.objective",return_value=None):
            def sample(t,states):
                with patch("dbd_tracker.timeline_capture.classify_state",side_effect=states):
                    return read_observation(t,rect,capture,None,[p],True,False,False,False,False,False,history,sampled=set())[0]
            strong=[("free",.9)]*4
            partial=[("injured",.9),("free",.9),(None,.5),(None,.5)]
            self.assertTrue(sample(10,strong).valid)
            self.assertTrue(sample(11,partial).valid)
            self.assertFalse(sample(12,partial).valid)

    def test_game_phase_uses_fresh_hud_without_starting_ocr(self):
        game=SimpleNamespace(bbox=(0,0,1920,1080))
        p=PhaseController(Mock(),Path("."),lambda:game,lambda:False,lambda:True,lambda:[],lambda:"en",Mock())
        p.game=game;p.state.observe(Evidence("match"),9.7);p.state.observe(Evidence("match"),9.8)
        p.hud_hint=lambda:9.9
        with patch("dbd_tracker.game_phase.sys.platform","win32"),patch("dbd_tracker.game_phase.time.monotonic",return_value=10),patch("dbd_tracker.game_phase.threading.Thread") as worker:
            p.tick();worker.assert_not_called();self.assertEqual(p.current(),"match")
            self.assertEqual(p.state.at,9.9)
        p.close()
