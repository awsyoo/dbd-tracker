import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch

from dbd_tracker.game_state.engine import GameStateEngine
from dbd_tracker.game_state.models import GamePhase, CaptureHealth
from dbd_tracker.game_state.observations import FrameStamp, FrameTime, Observation, Kind
from dbd_tracker.game_state.events import PortraitsConfirmed
from dbd_tracker.game_state.adapters import StateBridge
from dbd_tracker.recognition.detectors.portraits import PortraitReading
from dbd_tracker.timeline import Recorder
from dbd_tracker.hook_timers import Slot,TimerController,suggested_profile


class PortraitEventTests(unittest.TestCase):
    def setUp(self):
        self.now=100.
        self.seq=0
        self.core=GameStateEngine(clock=lambda:self.now)
        self.core.set_capture(CaptureHealth.RUNNING,1)
        self.events=[]
        self.core.bus.subscribe(lambda e:self.events.append(e) if isinstance(e,PortraitsConfirmed) else None)
        for _ in range(2):
            f=self.frame()
            self.core.observe(Observation(Kind.PHASE,f,"test",self.now,1.,phase=GamePhase.MATCH))

    def frame(self,delta=.15,epoch=1):
        self.now+=delta;self.seq+=1
        return FrameStamp(str(self.seq),epoch,self.seq,self.now)

    def sample(self,state,strength=.96,*,frame=None,layout="hud",others="free"):
        f=frame or self.frame()
        readings=(PortraitReading(state,strength),)+(PortraitReading(others,.98),)*3
        return self.core.observe_portraits(f,layout,readings)

    def transitions(self,slot=0):
        return [t for e in self.events for t in e.result.transitions if t.slot==slot]

    def test_one_event_two_consumers_and_duplicate_frames(self):
        self.sample("hooked");self.sample("hooked")
        first=self.frame()
        self.sample("injured",frame=first)
        self.sample("injured",frame=first)
        self.assertEqual([t.kind for t in self.transitions()],["observed"])
        self.sample("free")
        self.sample("free")
        events=self.transitions()
        self.assertEqual([t.kind for t in events],["observed","unhook"])
        self.assertLessEqual(events[-1].at,first.captured_at+.001)
        self.assertLessEqual(self.now-events[-1].at,.5)
        r=Recorder(managed=True,shared_portraits=True)
        session=self.core.snapshot().session
        r.begin(session.started_at,match_id=session.match_id)
        slot=Slot()
        for e in self.events:
            r.apply_portraits(e.result)
            for t in e.result.transitions:
                if t.slot==0:slot.apply_confirmed(t,0.,revive_endurance=True)
        self.assertEqual([e.type for e in r.events].count("unhook"),1)
        self.assertAlmostEqual(slot.ds_start,events[-1].at)

    def test_short_unknown_preserves_hook_but_capture_restart_does_not_release(self):
        self.sample("hooked");self.sample("hooked")
        self.sample(None)
        self.sample("injured");self.sample("injured")
        self.assertEqual([t.kind for t in self.transitions()],["observed","unhook"])
        self.sample("hooked");self.sample("hooked")
        self.core.set_capture(CaptureHealth.RECOVERING,1)
        self.core.set_capture(CaptureHealth.RUNNING,2)
        self.sample("free",frame=self.frame(epoch=2))
        self.sample("free",frame=self.frame(epoch=2))
        self.assertEqual([t.kind for t in self.transitions()].count("unhook"),1)

    def test_gap_geometry_and_missing_intermediate(self):
        self.sample("hooked");self.sample("hooked")
        self.sample("injured",frame=self.frame(delta=2.))
        self.sample("injured")
        self.sample("downed");self.sample("downed")
        self.sample("hooked");self.sample("hooked")
        self.sample("free",layout="new");self.sample("free",layout="new")
        kinds=[t.kind for t in self.transitions()]
        self.assertNotIn("unhook",kinds)
        self.assertNotIn("carried",kinds)
        self.assertEqual(self.transitions()[-1].kind,"observed")

    def test_terminal_and_low_confidence(self):
        self.sample("hooked");self.sample("hooked")
        self.sample("dead",.82);self.sample("dead",.82);self.sample("dead",.82)
        self.assertEqual(len(self.transitions()),1)
        self.sample("sacrificed");self.sample("sacrificed");self.sample("sacrificed")
        self.sample("free");self.sample("free");self.sample("free")
        self.assertEqual(self.transitions()[-1].state,"sacrificed")
        self.assertNotIn("unhook",[t.kind for t in self.transitions()])

    def test_reject_wrong_match_old_epoch_and_out_of_order(self):
        old=self.frame()
        self.sample("hooked");self.sample("hooked")
        self.assertFalse(self.sample("free",frame=old))
        self.assertFalse(self.sample("free",frame=self.frame(epoch=0)))
        f=self.frame()
        self.assertFalse(self.core.observe_portraits(f,"hud",(PortraitReading("free",.99),)*4,match_id="other"))

    def test_heal_requires_continuous_two_seconds(self):
        self.sample("injured");self.sample("injured")
        for _ in range(12):self.sample("free")
        self.assertEqual(len(self.transitions()),1)
        for _ in range(4):self.sample("free")
        self.assertEqual(self.transitions()[-1].kind,"healed")

    def test_sustained_coherent_weak_release_starts_timer(self):
        self.sample("hooked");self.sample("hooked")
        for _ in range(4):self.sample("injured",.85)
        self.assertEqual(self.transitions()[-1].kind,"unhook")
        slot=Slot()
        for t in self.transitions():slot.apply_confirmed(t,0.)
        self.assertEqual(slot.ds_start,self.transitions()[-1].at)
        self.assertEqual(slot.end_start,slot.ds_start)

    def test_weak_healthy_release_survives_slot_animation_not_capture_loss(self):
        self.sample("hooked");self.sample("hooked")
        for _ in range(11):self.sample(None)
        self.sample("free",.74);self.sample("free",.74);self.sample(None)
        self.sample("free",.74)
        self.assertEqual([t.kind for t in self.transitions()],["observed"])
        self.sample("free",.74)
        self.assertEqual([t.kind for t in self.transitions()],["observed","unhook"])
        self.sample("free",.74);self.assertEqual(len(self.transitions()),2)
        self.sample("hooked");self.sample("hooked")
        self.sample("free",.74,frame=self.frame(delta=3.))
        for _ in range(4):self.sample("free",.74)
        self.assertEqual([t.kind for t in self.transitions()].count("unhook"),1)

    def test_isolated_weak_reading_does_not_release_a_hook(self):
        self.sample("hooked");self.sample("hooked")
        for _ in range(5):self.sample("free",.74,others=None)
        self.assertEqual([t.kind for t in self.transitions()],["observed"])

    def test_recorder_consumes_authoritative_transition_even_when_enabled_late(self):
        self.sample("hooked");self.sample("hooked")
        self.sample("injured");self.sample("injured")
        session=self.core.snapshot().session
        r=Recorder(managed=True,shared_portraits=True)
        r.begin(session.started_at,match_id=session.match_id)
        result=self.events[-1].result
        r.apply_portraits(result);r.apply_portraits(result)
        self.assertEqual([e.type for e in r.events].count("unhook"),1)

    def test_managed_sampler_submits_one_layout_without_local_slot_state_machine(self):
        with TemporaryDirectory() as tmp:
            c=TimerController(Mock(),tmp,lambda:None)
            c.state_bridge=StateBridge(self.core)
            c.settings.profiles={"killer":suggested_profile()}
            c.active="killer";c.settings.ds=False;c.settings.endurance=False
            c.portrait_tracking=lambda:True
            self.assertFalse(c.settings.enabled)
            self.core.bus.subscribe(lambda e:c.apply_portraits(e) if isinstance(e,PortraitsConfirmed) else None)
            with patch.object(Slot,"observe",side_effect=AssertionError("second confirmation")):
                for state in ("hooked","hooked","injured","injured"):
                    c._observe_managed({"killer":[PortraitReading(state,.96)]+[PortraitReading("free",.96)]*3},
                                       FrameTime(self.frame()))
            self.assertEqual([t.kind for t in self.transitions()],["observed","unhook"])
            self.assertEqual(c.slots["killer"][0].ds_start,self.transitions()[-1].at)
            self.assertFalse(self.core.bus.errors)


if __name__=="__main__": unittest.main()
