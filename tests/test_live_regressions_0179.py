"""Reproduce the live diagnostics reported against 0.17.8."""
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
from PIL import Image

from dbd_tracker.game_phase import PhaseController, Evidence
from dbd_tracker.game_state.engine import GameStateEngine
from dbd_tracker.game_state.models import GamePhase as P, CaptureHealth as C, Snapshot
from dbd_tracker.game_state.observations import FrameStamp, FrameTime, Observation as CoreObservation, Kind
from dbd_tracker.game_state.portraits import PortraitValidator
from dbd_tracker.recognition.observations import PortraitReading
from dbd_tracker.recognition.pipeline import RecognitionPipeline
from dbd_tracker.timeline import Recorder, Observation, parse_scores
from dbd_tracker.overlays.visibility import visibility
from dbd_tracker.overlays.models import Lifecycle
from types import SimpleNamespace


class LiveRegressions(unittest.TestCase):
    def test_phase_visual_worker_independent_of_busy_text_worker(self):
        game=SimpleNamespace(bbox=(0,0,1920,1080))
        bridge=Mock();bridge.current.return_value="lobby";bridge.map_hint.return_value=None
        c=PhaseController(Mock(),Path("."),lambda:game,lambda:False,lambda:True,lambda:[],lambda:"en",Mock(),bridge=bridge)
        c.game=game;c.worker=Mock();c.worker.is_alive.return_value=True
        with patch("dbd_tracker.game_phase.sys.platform","win32"),patch("dbd_tracker.game_phase.threading.Thread") as worker:
            c.tick()
        self.assertTrue(worker.called)
        self.assertEqual(worker.call_args.kwargs["target"],c.scan_visual)

    def test_phase_has_own_admission_lane(self):
        p=RecognitionPipeline()
        try:self.assertIsNot(p.phase_ocr.scheduler,p.live_ocr.scheduler)
        finally:p.close()

    def test_pending_departure_hides_twitch_and_same_lobby_recovers(self):
        now=100.;seq=0
        e=GameStateEngine(lambda:now);e.set_capture(C.RUNNING,1)
        def submit(phase):
            nonlocal now,seq
            now+=.2;seq+=1
            return e.observe(CoreObservation(Kind.PHASE,FrameStamp(str(seq),1,seq,now),"test",now,1.,phase=phase))
        submit(P.LOBBY);submit(P.LOBBY)
        def visible():
            c=SimpleNamespace(suspended=False,snapshot=e.snapshot(),game=object())
            return visibility("streamers",c,enabled=True).state
        self.assertEqual(visible(),Lifecycle.VISIBLE)
        submit(P.MATCH)
        self.assertNotEqual(visible(),Lifecycle.VISIBLE)
        self.assertEqual(e.snapshot().phase,P.LOBBY)
        submit(P.LOBBY)
        self.assertEqual(e.snapshot().pending,P.UNKNOWN)
        self.assertEqual(visible(),Lifecycle.VISIBLE)

    def test_retained_verified_intro_before_partial_match(self):
        now=100.;seq=0
        e=GameStateEngine(lambda:now);e.set_capture(C.RUNNING,1)
        def frame():
            nonlocal now,seq
            now+=.5;seq+=1
            return FrameStamp(str(seq),1,seq,now)
        def phase(p):
            f=frame();return e.observe(CoreObservation(Kind.PHASE,f,"phase",now,1.,phase=p))
        phase(P.LOBBY);phase(P.LOBBY)
        intro=frame()
        phase(P.MATCH);phase(P.MATCH)
        current=e.snapshot().match_id
        self.assertTrue(e.observe(CoreObservation(Kind.MAP,intro,"map_watch",now,1.,map_id="coaltower",verified=True)))
        self.assertEqual(e.snapshot().match_id,current)
        self.assertEqual(e.snapshot().session.map_id,"coaltower")

    def test_single_reliable_slot_does_not_lose_recent_hook(self):
        v=PortraitValidator()
        def read(seq,state,other):
            f=FrameStamp(str(seq),1,seq,100+seq*.15)
            return v.observe("match",f,"layout",(PortraitReading(state,.96),)+(PortraitReading(other,.96),)*3)
        read(1,"hooked","free");read(2,"hooked","free")
        read(3,"hooked",None)
        read(4,"injured",None)
        result=read(5,"injured",None)
        self.assertEqual([t.kind for t in result.transitions],["unhook"])
        self.assertFalse(result.coherent)

    def test_same_frame_notifications_and_spacing_are_deduplicated(self):
        r=Recorder();r.begin(1,"map")
        r.observe_scores(Observation(2,scores=parse_scores([
            ("SURVIVOR FOUND +500",.96),("SURVIVOR FOUND +500",.97),
            ("OFFTO THE RACES +50",.95),("OFF TO THE RACES +50",.94)])))
        self.assertEqual(len([x for x in r.events if x.type=="score"]),2)
        r.observe_scores(Observation(3,scores=parse_scores([("OFFTO THERACES +50",.97)])))
        self.assertEqual(len([x for x in r.events if x.type=="score"]),2)


    def test_current_visual_departure_hides_badges_before_roster_reset(self):
        from dbd_tracker.lobby_streamers import StreamerController
        c=object.__new__(StreamerController)
        c.state_bridge=Mock();c.phase=lambda:"lobby"
        c.lobby=True;c.positions={"player":object()};c.visual_misses=1
        c.last_lobby_frame=100.;c.capture_interval=lambda:1.
        with patch("dbd_tracker.lobby_streamers.time.monotonic",return_value=100.5):
            self.assertFalse(c.badges_visible())
            c.visual_misses=0
            self.assertTrue(c.badges_visible())
        with patch("dbd_tracker.lobby_streamers.time.monotonic",return_value=110.):
            self.assertFalse(c.badges_visible())

    def test_confirmed_map_and_realm_dont_require_another_native_ocr(self):
        from dbd_tracker.recognition.detectors.maps import read_map_banner_evidence
        from dbd_tracker.map_catalog import BY_ID
        im=Image.new("RGB",(300,100))
        read=Mock(return_value=[("Coal Tower",.98),(BY_ID["coaltower"].realm,.98)])
        self.assertEqual(read_map_banner_evidence(read,im),("coaltower",True))
        read.assert_called_once()

    def test_counter_uses_known_geometry_not_another_full_hud_scan(self):
        from dbd_tracker.hook_timers import suggested_profile
        from dbd_tracker.timeline_capture import text_snapshot,read_text_snapshot
        rect=(0,0,1920,1080);profile=suggested_profile()
        image=Image.new("RGB",(1920,1080))
        obs=Observation(10,True,exit_ready=False)
        crops=text_snapshot(image,rect,profile,"counter",role="killer")
        self.assertEqual(len(crops),1)
        self.assertLess(crops[0].width*crops[0].height,10000)
        ocr=Mock();ocr.read.return_value=[("5",.96)]
        with patch("dbd_tracker.timeline_capture.classify_state",side_effect=AssertionError("repeated HUD recognition")):
            result,diag=read_text_snapshot(obs,"counter",crops,ocr)
        self.assertEqual((result.generators,diag["generator_source"]),(5,"ocr"))
        ocr.read.assert_called_once()

    def test_unverified_and_previous_idle_map_never_attach_to_partial_match(self):
        now=100.;seq=0
        e=GameStateEngine(lambda:now);e.set_capture(C.RUNNING,1)
        def frame():
            nonlocal now,seq
            now+=.5;seq+=1
            return FrameStamp(str(seq),1,seq,now)
        def phase(p):
            f=frame();e.observe(CoreObservation(Kind.PHASE,f,"phase",now,1.,phase=p))
        phase(P.LOBBY);phase(P.LOBBY)
        old=frame();phase(P.LOBBY);early=frame()
        phase(P.MATCH);phase(P.MATCH)
        for f,verified in ((old,True),(early,False)):
            self.assertFalse(e.observe(CoreObservation(Kind.MAP,f,"map_watch",now,1.,map_id="coaltower",verified=verified)))
        self.assertEqual(e.snapshot().session.map_id,"")


    def test_temporal_validator_confirms_sustained_weak_free_after_hook(self):
        v=PortraitValidator()
        def sample(seq,state,strength):
            f=FrameStamp(str(seq),1,seq,100+seq*.2)
            return v.observe("match",f,"layout",(PortraitReading(state,strength),)*4)
        for seq in range(1,4):result=sample(seq,"free",.74)
        self.assertEqual(result.states,("free",)*4)
        for seq in range(4,6):sample(seq,"hooked",.96)
        for seq in range(6,9):result=sample(seq,"free",.74)
        self.assertFalse(result.transitions)
        result=sample(9,"free",.74)
        self.assertEqual({t.kind for t in result.transitions},{"unhook"})

    def test_confirmed_hook_never_triggers_new_geometry_search(self):
        from dbd_tracker.hook_timers import TimerController,suggested_profile
        from tempfile import TemporaryDirectory
        game=SimpleNamespace(bbox=(0,0,1920,1080))
        broker=Mock()
        broker.capture.return_value=(Image.new("RGB",(1920,1080)),False,100.)
        with TemporaryDirectory() as d:
            c=TimerController(Mock(),d,lambda:game,capture_broker=broker)
            c.state_bridge=Mock();c.phase=lambda:"match";c.settings.profiles={"killer":suggested_profile()}
            c.active="killer";c.auto_profile=("killer",suggested_profile())
            c.slots["killer"][0].armed=True;c.hud_misses=3
            c.portrait_detector=Mock()
            with patch.object(c,"_discover_profile",return_value=("killer",suggested_profile(),[PortraitReading("free",.9)]*4)) as discover:
                c._scan(c.generation,game,c._profiles())
            discover.assert_not_called()
            self.assertEqual(c._profiles(),{"killer":suggested_profile()})
            self.assertEqual(broker.capture.call_count,1)


    def test_managed_visual_path_does_not_call_ocr_in_lobby(self):
        game=SimpleNamespace(bbox=(0,0,1920,1080))
        at=FrameTime(FrameStamp("f",1,2,100.))
        broker=Mock();broker.capture.return_value=(Image.new("RGB",(1920,1080)),False,at)
        bridge=Mock();bridge.current.return_value="lobby"
        c=PhaseController(Mock(),Path("."),lambda:game,lambda:False,lambda:True,lambda:[],lambda:"en",broker,bridge=bridge)
        def visual(rect,capture,*args):
            capture(rect)
            return Evidence("match",role="killer")
        with patch("dbd_tracker.game_phase.probe_hud",side_effect=visual),patch("dbd_tracker.game_phase.Ocr",side_effect=AssertionError("OCR")):
            c.scan_visual(c.generation,game,[])
        _,stamp,evidence,error=c.results.get_nowait()
        self.assertEqual((stamp,evidence.phase,error),(at,"match",""))

    def test_two_verified_intro_frames_establish_loading_before_hud(self):
        from dbd_tracker.game_state.adapters import StateBridge
        now=100.;seq=0
        e=GameStateEngine(lambda:now);e.set_capture(C.RUNNING,1)
        b=StateBridge(e)
        def f():
            nonlocal now,seq
            now+=.3;seq+=1
            return FrameStamp(str(seq),1,seq,now)
        for _ in range(2):
            stamp=f();e.observe(CoreObservation(Kind.PHASE,stamp,"phase",now,1.,phase=P.LOBBY))
        stamp=f()
        with patch("dbd_tracker.game_state.observations.time.monotonic",return_value=now):
            b.map_observation("coaltower",FrameTime(stamp),False,"map_watch")
        self.assertEqual(e.snapshot().phase,P.LOBBY)
        self.assertIsNone(e.snapshot().session)
        for i in range(2):
            stamp=f()
            with patch("dbd_tracker.game_state.observations.time.monotonic",return_value=now):
                b.map_observation("coaltower",FrameTime(stamp),True,"map_watch")
            if i==0:self.assertEqual(e.snapshot().phase,P.LOBBY)
        self.assertEqual(e.snapshot().phase,P.LOADING)
        self.assertEqual(e.snapshot().session.map_id,"coaltower")

if __name__=="__main__":unittest.main()
