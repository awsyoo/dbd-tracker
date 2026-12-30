import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from PIL import Image
from dbd_tracker.game_phase import PhaseState,Evidence,phase_from_controls,probe,PhaseController
from dbd_tracker.recognition_cache import ExactFeatures
from dbd_tracker.timeline import Recorder,Observation
from dbd_tracker.tracker import Store
from dbd_tracker.timeline_capture import HudSchedule,TimelineController,read_observation
from dbd_tracker.hook_timers import suggested_profile
from dbd_tracker.digit_counter import recognize_counter,recognize_counter_alternate,templates,accepted


def lines(*words):return [(w,.98) for w in words]


class PhaseTests(unittest.TestCase):
    def test_confirmation_and_unknown_reopens_all_modules(self):
        s=PhaseState()
        s.observe(Evidence("lobby"),1)
        self.assertEqual(s.current(1),"unknown")
        s.observe(Evidence("lobby"),2)
        self.assertEqual(s.current(2),"lobby")
        self.assertTrue(s.allows("streamers",2))
        self.assertFalse(s.allows("maps",2))
        self.assertFalse(s.allows("timeline",2))
        s.observe(Evidence("match"),3)
        self.assertEqual(s.current(3),"unknown")
        self.assertTrue(s.allows("timeline",3))
        s.observe(Evidence("match"),4)
        self.assertTrue(s.allows("timers",4))
        self.assertFalse(s.allows("streamers",4))
        self.assertEqual(s.current(8),"unknown")
        s.observe(Evidence(),9)
        self.assertTrue(s.allows("streamers",9))

    def test_streamers_exit_on_first_independent_non_lobby_sample(self):
        s=PhaseState()
        s.observe(Evidence("lobby"),1)
        self.assertEqual(s.streamer_phase(1),"unknown")
        s.observe(Evidence("lobby"),2)
        self.assertEqual(s.streamer_phase(2),"lobby")
        s.observe(Evidence("loading"),3)
        self.assertEqual(s.current(3),"unknown")
        self.assertEqual(s.streamer_phase(3),"loading")
        self.assertEqual(s.streamer_phase(7),"unknown")

    def test_loading_phase_does_not_confirm_conflicting_map_names(self):
        s=PhaseState()
        s.observe(Evidence("loading","a"),1)
        s.observe(Evidence("loading","b"),2)
        self.assertEqual(s.current(2),"loading")
        self.assertIsNone(s.map_id)
        s.observe(Evidence("loading","b"),3)
        self.assertEqual(s.map_id,"b")

    def test_localized_controls_require_independent_evidence(self):
        self.assertEqual(phase_from_controls(lines("PLAY")).phase,"unknown")
        self.assertEqual(phase_from_controls(lines("PLAY"),lines("BACK")).phase,"menu")
        self.assertEqual(phase_from_controls(lines("PLAY"),lines("BACK"),lines("MATCH DETAILS")).phase,"unknown")
        self.assertEqual(phase_from_controls(lines("ГОТОВО"),lines("НАЗАД")).phase,"lobby")
        self.assertEqual(phase_from_controls(lines("READY")).phase,"unknown")
        self.assertEqual(phase_from_controls(lines("CONTINUE")).phase,"unknown")
        self.assertEqual(phase_from_controls(lines("CONTINUE"),heading=lines("MATCH","SCOREBOARD")).phase,"results")

    def test_gameplay_probe_needs_objectives_and_does_not_ocr(self):
        rect=(0,0,1920,1080)
        capture=lambda box:Image.new("RGB",(box[2]-box[0],box[3]-box[1]))
        read=Mock(return_value=[])
        with patch("dbd_tracker.game_phase.classify_state",return_value=("free",.9)),patch("dbd_tracker.game_phase.hud_objectives",return_value=("generator",None,"killer")):
            e=probe(rect,capture,read,[],ExactFeatures())
            self.assertEqual(e.phase,"match");read.assert_not_called()
        with patch("dbd_tracker.game_phase.classify_state",return_value=("free",.9)),patch("dbd_tracker.game_phase.hud_objectives",return_value=(None,None,None)):
            self.assertEqual(probe(rect,capture,read,[],ExactFeatures(),False).phase,"unknown")

    def test_final_screen_and_lobby_controls_override_false_hud(self):
        rect=(0,0,1920,1080)
        capture=lambda box:Image.new("RGB",(box[2]-box[0],box[3]-box[1]))
        with patch("dbd_tracker.game_phase.classify_state",return_value=("free",.98)),patch("dbd_tracker.game_phase.hud_objectives",return_value=("generator",None,"killer")):
            self.assertEqual(probe(rect,capture,Mock(return_value=lines("MATCH SCOREBOARD")),[],ExactFeatures(),
                                   read_control=Mock(side_effect=[[],lines("CONTINUE")])).phase,"results")
            self.assertEqual(probe(rect,capture,Mock(),[],ExactFeatures(),
                                   read_control=Mock(side_effect=[lines("READY"),lines("BACK")])).phase,"lobby")

    def test_slow_map_ocr_survives_newer_hud_and_populates_scoreboard(self):
        p=PhaseController(Mock(),Path("."),Mock(),lambda:False,lambda:True,lambda:[],lambda:"en",Mock())
        p.track_maps=lambda:True
        p.state.observe(Evidence("match"),10);p.state.observe(Evidence("match"),11)
        p.map_visit.observe("match",None,11)
        p.apply_evidence(4,Evidence("loading","coaltower"),12)
        self.assertFalse(p.map_visit.map_id)
        p.apply_evidence(6,Evidence("match","coaltower"),13)
        self.assertEqual(p.state.current(13),"match")
        self.assertEqual(p.map_visit.candidate(13,scoreboard=True),"coaltower")
        p.apply_evidence(100,Evidence("results",scoreboard=True,scoreboard_controls=True),100)
        self.assertEqual(p.map_visit.candidate(101,scoreboard=True),"coaltower")
        # Returning to spectate is not a new match.
        p.map_visit.observe("match",None,102)
        self.assertEqual(p.map_visit.candidate(103,scoreboard=True),"coaltower")
        # A confirmed next lobby must invalidate the previous map and late votes.
        p.apply_evidence(104,Evidence("lobby"),104)
        p.apply_evidence(105,Evidence("lobby"),105)
        p.apply_evidence(103,Evidence("loading","coaltower",map_verified=True),106)
        self.assertEqual(p.map_visit.candidate(106,scoreboard=True),"")
        p.close()

    def test_brief_verified_banner_survives_a_newer_hud(self):
        p=PhaseController(Mock(),Path("."),Mock(),lambda:False,lambda:True,lambda:[],lambda:"en",Mock())
        p.track_maps=lambda:True
        p.state.observe(Evidence("match"),10);p.state.observe(Evidence("match"),11)
        p.map_visit.observe("match",None,11)
        p.apply_evidence(8,Evidence("loading","coaltower",map_verified=True),13)
        self.assertEqual(p.map_visit.candidate(13,scoreboard=True),"coaltower")
        p.close()

    def test_phase_does_not_start_capture_when_all_modules_disabled(self):
        root=Mock();find=Mock()
        p=PhaseController(root,Path("."),find,lambda:False,lambda:False,lambda:[],lambda:"en",Mock())
        with patch("dbd_tracker.game_phase.sys.platform","win32"),patch("dbd_tracker.game_phase.threading.Thread") as worker:
            p.tick()
            find.assert_not_called();worker.assert_not_called()
        p.close()

    def test_confirmed_results_finish_timeline_without_new_ocr(self):
        with tempfile.TemporaryDirectory() as d:
            find=Mock()
            c=TimelineController(Mock(),Store(Path(d)/"db.sqlite").path,Path(d),find,lambda:False,lambda:True,lambda:[],lambda:"en")
            c.phase=lambda:"results";c.recorder.begin(10,"map")
            c.tick()
            self.assertEqual(c.recorder.status,"finished")
            find.assert_not_called()
            self.assertEqual(c.store.live(c.recorder.id)["status"],"finished")


class SamplingTests(unittest.TestCase):
    def test_schedule_and_skipped_groups(self):
        s=HudSchedule();all_groups=s.due(10,True);s.mark(10,all_groups)
        self.assertEqual(s.due(10.2,True),frozenset({"chase"}))
        self.assertIn("activity",s.due(10.4,True))
        self.assertNotIn("objectives",s.due(10.4,True))
        self.assertIn("objectives",s.due(10.6,True))

    def test_skipped_fields_do_not_reset_confirmation(self):
        r=Recorder();r.begin(1,"map")
        states=("injured","free","free","free")
        def observed(now,n,deep):
            return Observation(now,True,states,n,deep_wounds=(deep,False,False,False),sampled=frozenset({"activity","objectives"}))
        r.observe(observed(2,5,False));r.observe(observed(2.6,5,False))
        r.observe(observed(3,4,True))
        r.observe(Observation(3.2,True,states,sampled=frozenset({"chase"})))
        r.observe(observed(3.6,4,True))
        self.assertEqual(r.gen,4)
        self.assertEqual(sum(e.type=="generator" for e in r.events),1)
        self.assertEqual(sum(e.type=="deep_wound" for e in r.events),1)

    def test_slow_groups_do_not_call_detectors_when_not_due(self):
        rect=(0,0,1920,1080);profile=suggested_profile()
        capture=lambda box:Image.new("RGB",(box[2]-box[0],box[3]-box[1]))
        ocr=Mock()
        with patch("dbd_tracker.timeline_capture.classify_state",return_value=("free",.9)),patch("dbd_tracker.timeline_capture.hud_objectives") as objectives,patch("dbd_tracker.timeline_capture.activity") as activity,patch("dbd_tracker.timeline_capture.hook_ticks") as hooks:
            o,_,_=read_observation(3,rect,capture,ocr,[profile],True,False,False,False,False,False,{("role",profile):"survivor"},sampled={"chase"})
        self.assertTrue(o.valid)
        objectives.assert_not_called();activity.assert_not_called();hooks.assert_not_called();ocr.read.assert_not_called()


class CounterTests(unittest.TestCase):
    def test_templates_all_digits_and_reject_blank(self):
        self.assertEqual(set(templates()),set(range(1,6)))
        self.assertIsNone(recognize_counter(Image.new("RGB",(52,80),"gray")))
        self.assertIsNone(accepted([(.8,2),(.75,3)]))
        self.assertEqual(accepted([(.85,2),(.60,3)]),2)

    def test_alternate_disagreement_does_not_guess(self):
        with patch("dbd_tracker.digit_counter.rank",side_effect=[[(.48,3),(.42,5)],[(.8,5),(.5,3)]]):
            self.assertIsNone(recognize_counter_alternate(None,None))
