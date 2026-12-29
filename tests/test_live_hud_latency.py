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

class SharedTimerJournalTests(unittest.TestCase):
    def test_timer_release_survives_missing_hook_and_is_deduplicated(self):
        from dbd_tracker.timeline import Recorder
        r=Recorder();r.begin(10)
        self.assertTrue(r.record_timer_release(1,"unhook",12,12.2,"injured",.91))
        self.assertFalse(r.record_timer_release(1,"unhook",12.1,12.3,"injured",.92))
        event=[e for e in r.events if e.type=="unhook"][0]
        self.assertEqual((event.participant_id,event.timestamp_ms,event.source),(1,2000,"hook_timer"))
        self.assertFalse(any(e.type=="hooked" for e in r.events))
    def test_timer_release_closes_hook_and_rejects_old_frame(self):
        from dbd_tracker.timeline import Recorder
        r=Recorder();r.begin(10)
        for t in (11,11.1):r.observe(Observation(t,True,("hooked","free","free","free"),confidence=(.95,)*4))
        self.assertTrue(r.record_timer_release(0,"unhook",12,12.2,"injured",.92))
        r.observe(Observation(12.1,True,("hooked","free","free","free"),confidence=(.95,)*4))
        self.assertEqual(r.stable[0],"injured")
        self.assertEqual(sum(e.type=="unhook" for e in r.events),1)
        self.assertTrue(any(e.type=="hooked_interval" for e in r.events))
    def test_journal_excludes_initial_and_technical_events(self):
        from dbd_tracker.live_timeline_view import live_event_visible
        from dbd_tracker.timeline_view import display_label
        for kind,payload in (("gap",{}),("resume",{}),("chase_interval",{}),("injured",{"initial":True})):
            self.assertFalse(live_event_visible({"type":kind,"payload":payload}))
        event={"type":"unhook","participant_id":0,"payload":{}}
        self.assertTrue(live_event_visible(event))
        self.assertEqual(display_label(event,{},True,details=False),"Снятие с крюка")
    def test_counter_weak_glyph_needs_consistent_digit_and_layout(self):
        from dbd_tracker.timeline_hud import hud_objectives
        crop=Mock(return_value=Image.new("RGB",(20,20)))
        for digit,wanted in ((4,("generator",4,"killer")),(None,(None,None,None))):
            with patch("dbd_tracker.timeline_hud.score_bank",side_effect=[.32,.74,.30,.40]),patch("dbd_tracker.timeline_hud.recognize_counter_robust",return_value=digit):
                self.assertEqual(hud_objectives(crop,100,100,55,True,role_hint="killer"),wanted)

class ChasePresentationTests(unittest.TestCase):
    def test_merge_same_player_strict_threshold_and_keep_raw(self):
        from dbd_tracker.timeline_view import merge_chases
        def e(i,kind,at,slot=0,duration=None):
            return dict(id=i,type=kind,timestamp_ms=at,participant_id=slot,duration_ms=duration,payload={"complete":True})
        events=[e(1,"chase_start",1000),e(2,"chase_interval",1000,duration=2000),e(3,"chase_end",3000),
                e(4,"chase_start",7500),e(5,"chase_interval",7500,duration=1000),e(6,"chase_end",8500),
                e(7,"chase_start",13500),e(8,"chase_interval",13500,duration=1000),e(9,"chase_end",14500),
                e(10,"chase_interval",4000,slot=1,duration=3000)]
        result=merge_chases(events,5)
        self.assertEqual([x["id"] for x in result],[1,2,6,7,8,9,10])
        self.assertEqual(result[1]["duration_ms"],7500)
        self.assertEqual(events[1]["duration_ms"],2000)
        self.assertEqual(merge_chases(events,0),events)
        self.assertEqual(len(merge_chases(events,4)),len(events))
    def test_no_merge_across_hook_or_unknown(self):
        from dbd_tracker.timeline_view import merge_chases
        events=[dict(id=i,type=kind,timestamp_ms=at,participant_id=0,duration_ms=duration,payload={"complete":True})
                for i,kind,at,duration in [(1,"chase_interval",1000,1000),(2,"hooked",2500,None),(3,"chase_interval",4000,1000)]]
        self.assertEqual(merge_chases(events,5),events)

    def test_incomplete_chases_merge_across_short_hud_gap(self):
        from dbd_tracker.timeline_view import merge_chases
        def e(i,kind,at,duration=None,complete=False):
            return dict(id=i,type=kind,timestamp_ms=at,participant_id=0,duration_ms=duration,payload={"complete":complete})
        events=[e(1,"chase_interval",1000,1500),e(2,"gap",3000),e(3,"chase_interval",4000,1500),e(4,"chase_interval",8000,1000)]
        result=merge_chases(events,5)
        self.assertEqual([x["id"] for x in result],[1,2])
        self.assertEqual(result[0]["duration_ms"],8000)
        self.assertFalse(result[0]["payload"]["complete"])

    def test_recovery_hidden_and_markers_distinct(self):
        from dbd_tracker.timeline_view import visible_event,KEY_MARKERS,marked_label
        for name in ("recovered","recover_dying_start","recover_dying_end","recover_dying_interval"):
            self.assertFalse(visible_event({"type":name,"payload":{}}))
        self.assertEqual(len({v[1] for k,v in KEY_MARKERS.items() if k!="generators_complete"}),4)
        self.assertIn("⚙",marked_label({"type":"generator"},"Generator"))
