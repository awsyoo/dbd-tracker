import tempfile
import unittest
from pathlib import Path

from dbd_tracker.timeline import Observation, Recorder, TimelineStore
from dbd_tracker.timeline_catalog import event_group
from dbd_tracker.tracker import Store


class StateTransitions(unittest.TestCase):
    def setUp(self):
        self.r=Recorder()
        self.r.begin(0,"map")
        self.sample(.2,"free")
        self.sample(.4,"free")

    def sample(self,t,state,confidence=.95,**kw):
        self.r.observe(Observation(t,True,(state,"free","free","free"),
                                   confidence=(confidence,.95,.95,.95),**kw))

    def two(self,t,state,confidence=.95):
        self.sample(t,state,confidence)
        self.sample(t+.2,state,confidence)

    def events(self,kind=None):
        return [e for e in self.r.events if e.participant_id==0 and (kind is None or e.type==kind)]

    def interval(self,kind):
        return next(e for e in self.events() if e.type==kind+"_interval")

    def edge(self,kind,next_kind):
        a=self.interval(kind);b=self.events(next_kind)[0]
        self.assertEqual(a.timestamp_ms+a.duration_ms,b.timestamp_ms)
        return a,b

    def test_regular_ground_carry_hook_and_unhook_have_shared_boundaries(self):
        self.two(1,"downed")
        self.two(3,"carried")
        self.two(4,"hooked")
        self.two(6,"injured")
        self.edge("downed","carried")
        self.edge("carried","hooked")
        self.edge("hooked","unhook")
        self.assertEqual(self.interval("carried").duration_ms,1000)

    def test_single_strong_carry_followed_by_hook_is_preserved(self):
        self.two(1,"downed")
        self.sample(2,"carried")
        self.sample(2.2,None)
        self.two(2.4,"hooked")
        self.edge("downed","carried")
        _,point=self.edge("carried","hooked")
        self.assertEqual(self.interval("carried").duration_ms,400)
        self.assertTrue(self.events("carried")[0].payload["sequence_confirmed"])
        self.assertTrue(point.payload["approximate"])

    def test_two_fast_intermediates_are_retained_on_confirmed_hook(self):
        self.sample(1,"downed")
        self.sample(1.2,"carried")
        self.two(1.4,"hooked")
        self.edge("downed","carried")
        self.edge("carried","hooked")
        self.assertEqual([e.type for e in self.events() if e.payload.get("sequence_confirmed")],["downed","carried"])

    def test_a_single_carry_then_release_not_mislabelled_recovery(self):
        self.two(1,"downed")
        self.sample(2,"carried")
        self.two(2.6,"injured")
        self.edge("carried","released")
        self.assertFalse(self.events("recovered"))

    def test_drop_returns_to_ground_not_a_new_hit(self):
        self.two(1,"carried")
        self.two(2,"downed")
        self.edge("carried","dropped")
        self.assertEqual(event_group({"type":"dropped"}),"combat")
        self.assertFalse(self.events("downed"))
        self.two(3,"carried")
        self.assertEqual(len(self.events("downed_interval")),1)

    def test_single_weak_or_inconsistent_carry_is_not_invented(self):
        self.two(1,"downed")
        self.sample(2,"carried",.82)
        self.two(2.4,"hooked")
        self.assertFalse(self.events("carried"))
        a,b=self.edge("downed","hooked")
        self.assertFalse(a.payload["complete"])
        self.assertTrue(b.payload["missing_intermediate"])

    def test_missing_carry_is_not_manufactured_but_estimate_is_marked(self):
        self.two(1,"downed")
        self.two(2,"hooked")
        a,b=self.edge("downed","hooked")
        self.assertFalse(self.events("carried"))
        self.assertTrue(a.payload["missing_intermediate"])
        self.assertTrue(b.payload["approximate"])

    def test_short_unknown_keeps_first_candidate_timestamp(self):
        self.two(1,"downed")
        self.sample(2,"carried")
        self.sample(2.2,None)
        self.sample(2.4,"carried")
        self.two(3,"hooked")
        self.assertEqual(self.events("carried")[0].timestamp_ms,2000)
        self.edge("downed","carried")
        self.edge("carried","hooked")

    def test_a_return_to_confirmed_state_discards_single_flash(self):
        self.two(1,"downed")
        self.sample(2,"carried")
        self.two(2.2,"downed")
        self.two(3,"injured")
        self.assertFalse(self.events("carried"))
        self.assertEqual(self.r.stable[0],"injured")
        self.assertFalse(self.events("recovered"))

    def test_long_portrait_loss_preserves_visible_gap_and_does_not_infer_release(self):
        self.two(1,"carried")
        for t in (2,3,4.3):self.sample(t,None)
        self.two(5,"injured")
        a=self.interval("carried")
        self.assertEqual(a.timestamp_ms+a.duration_ms,1200)
        self.assertFalse(a.payload["complete"])
        self.assertFalse(self.events("released"))
        self.assertTrue(self.events("injured")[0].payload["initial"])

    def test_long_unsampled_gap_is_not_a_continuous_transition(self):
        self.two(1,"downed")
        self.two(6,"hooked")
        self.assertEqual(self.interval("downed").timestamp_ms+self.interval("downed").duration_ms,1200)
        self.assertTrue(self.events("hooked")[0].payload["initial"])
        self.assertIn("gap",[e.type for e in self.r.events])

    def test_downing_ends_chase_and_repair_at_shared_boundary(self):
        inactive=(False,)*4
        self.sample(.6,"free",chases=inactive,activities=("idle",)*4)
        self.sample(.8,"free",chases=inactive,activities=("idle",)*4)
        for t in (1,1.2):self.sample(t,"free",chases=(True,False,False,False),
                                      activities=("repair","idle","idle","idle"))
        self.sample(2,"downed")
        self.sample(2.2,"downed")
        for kind in ("chase","repair"):
            self.edge(kind,"downed")
            self.assertEqual(self.events(kind+"_end")[0].timestamp_ms,2000)
        self.sample(2.4,"downed",activities=("repair","idle","idle","idle"),chases=(True,False,False,False))
        self.sample(2.6,"downed",activities=("repair","idle","idle","idle"),chases=(True,False,False,False))
        self.assertEqual(len(self.events("repair_start")),1)
        self.assertEqual(len(self.events("chase_start")),1)

    def test_single_hook_flash_between_mobile_states_is_not_a_real_hook(self):
        self.sample(1,"hooked")
        self.two(1.2,"injured")
        self.assertFalse(self.events("hooked"));self.assertFalse(self.events("unhook"))
        self.assertEqual(len(self.events("injured")),1)

    def test_all_four_slots_ignore_ambiguous_hook_sacrifice_and_false_timer_release(self):
        for slot in range(4):
            r=Recorder();r.begin(0,"map")
            def frame(t,state):
                states=["free"]*4;states[slot]=state
                r.observe(Observation(t,True,tuple(states),confidence=(.95,)*4))
            for t in (.2,.4):frame(t,"free")
            frame(1,"hooked");frame(1.2,None);frame(1.4,"hooked")
            frame(1.6,"free");frame(1.8,"free")
            frame(2,"sacrificed");frame(2.2,None);frame(2.4,"free")
            self.assertFalse(r.record_timer_release(slot,"unhook",2.5,2.6,"injured",.95))
            self.assertEqual(r.stable[slot],"free")
            self.assertFalse(any(e.type in ("hooked","unhook","sacrificed") and e.participant_id==slot for e in r.events))
            # A genuine, continuous hook then release must still work.
            frame(3,"hooked");frame(3.2,"hooked")
            frame(4,"injured");frame(4.2,"injured")
            self.assertEqual([e.type for e in r.events if e.participant_id==slot and e.type in ("hooked","unhook")],["hooked","unhook"])

    def test_single_carry_flash_without_ground_or_hook_is_not_release(self):
        self.sample(1,"carried");self.two(1.2,"injured")
        self.assertFalse(self.events("carried"));self.assertFalse(self.events("released"))
        self.assertEqual(self.r.stable[0],"injured")

    def test_direct_hook_marks_unseen_intermediate_without_inventing_pickup(self):
        self.two(1,"hooked")
        self.assertTrue(self.events("hooked")[0].payload["missing_intermediate"])
        self.assertFalse(self.events("carried"));self.assertFalse(self.events("downed"))

    def test_duplicate_and_out_of_order_frames_cannot_confirm_states_or_flags(self):
        self.sample(1,"injured",chases=(True,False,False,False))
        self.sample(1,"injured",chases=(True,False,False,False))
        self.sample(.9,"injured",chases=(True,False,False,False))
        self.assertEqual(self.r.stable[0],"free")
        self.assertFalse(self.events("chase_start"))
        self.sample(1.2,"injured",chases=(True,False,False,False))
        self.assertEqual(self.r.stable[0],"injured")
        self.assertEqual(len(self.events("chase_start")),1)

    def test_weak_state_requires_three_independent_observations(self):
        self.sample(1,"hooked",.77);self.sample(1.1,"hooked",.77)
        self.assertEqual(self.r.stable[0],"free")
        self.sample(1.4,"hooked",.77)
        self.assertEqual(self.r.stable[0],"hooked")
        self.assertEqual(self.events("hooked")[0].timestamp_ms,1000)

    def test_mass_terminal_flash_does_not_end_match_and_can_recover(self):
        self.r.observe(Observation(1,True,("escaped",)*4,confidence=(.99,)*4))
        self.assertEqual(self.r.status,"recording");self.assertFalse(self.r.terminal)
        self.two(1.2,"free")
        self.assertFalse(self.events("escaped"))

    def test_terminal_candidate_cannot_span_missing_portrait(self):
        self.sample(1,"escaped");self.sample(1.2,None);self.sample(1.4,"escaped")
        self.assertEqual(self.r.stable[0],"free")
        self.sample(1.6,"escaped")
        self.assertEqual(self.r.stable[0],"escaped")

    def test_actions_do_not_start_on_unconfirmed_ground_or_carry(self):
        self.sample(1,"downed",activities=("repair","idle","idle","idle"),chases=(True,False,False,False))
        self.sample(1.2,"carried",activities=("repair","idle","idle","idle"),chases=(True,False,False,False))
        self.two(1.4,"hooked")
        self.assertFalse(self.events("repair_start"));self.assertFalse(self.events("chase_start"))
        self.assertEqual(self.r.stable[0],"hooked")

    def test_stale_timer_release_cannot_cross_a_newer_hook(self):
        self.two(1,"hooked");self.two(2,"injured");self.two(3,"hooked")
        self.assertFalse(self.r.record_timer_release(0,"unhook",2.5,3.3,"injured",.95))
        self.assertEqual(self.r.stable[0],"hooked")
        self.assertEqual(len(self.events("unhook")),1)

    def test_generator_count_cannot_increase_after_hud_gap(self):
        self.sample(.6,"free",generators=2);self.sample(.8,"free",generators=2)
        self.assertEqual(self.r.gen,2)
        self.r.lose(4);self.assertIsNone(self.r.gen)
        self.sample(4.2,"free",generators=5);self.sample(4.4,"free",generators=5)
        self.assertIsNone(self.r.gen)
        self.assertFalse(self.r.confirm_counter(4,4.4))
        self.sample(4.6,"free",generators=1);self.sample(4.8,"free",generators=1)
        self.assertEqual(self.r.gen,1)
        after_gap=[e for e in self.r.events if e.type=="generator"]
        self.assertEqual(len(after_gap),1);self.assertTrue(after_gap[0].payload["approximate"])
        self.sample(5,"free",generators=0);self.sample(5.2,"free",generators=0)
        self.assertEqual(len([e for e in self.r.events if e.type=="generators_complete"]),1)

    def test_visible_deep_wound_overrides_conflicting_healthy_portrait(self):
        for t in (1,1.2):
            self.sample(t,"free",deep_wounds=(True,False,False,False))
        self.assertEqual(self.r.stable[0],"injured")
        self.assertEqual(len(self.events("deep_wound")),1)
        self.assertEqual(len(self.events("injured")),1)

    def test_healthy_portrait_cannot_start_self_treatment(self):
        for t in (1,1.2):self.sample(t,"free",activities=("self_heal","idle","idle","idle"))
        self.assertFalse(self.events("self_heal_start"))
        self.two(2,"injured")
        for t in (3,3.2):self.sample(t,"injured",activities=("self_heal","idle","idle","idle"))
        self.assertEqual(len(self.events("self_heal_start")),1)

    def test_conflicting_counter_and_powered_gates_cannot_confirm_last_generator(self):
        for t in (.6,.8):self.sample(t,"free",generators=2,exit_ready=False,collapse=False)
        for t in (1,1.2):self.sample(t,"free",generators=2,exit_ready=True,collapse=False)
        self.assertEqual(self.r.gen,2)
        self.assertFalse(any(e.type=="exit_ready" for e in self.r.events))
        for t in (2,2.2):self.sample(t,"free",exit_ready=True,collapse=False)
        self.assertEqual(self.r.gen,0)

    def test_same_frame_end_ocr_is_independent_but_duplicates_are_not(self):
        self.sample(1,"free")
        self.r.observe(Observation(1,end=True))
        self.r.observe(Observation(1,end=True))
        self.assertEqual(self.r.end_hits,1)
        self.sample(2,"free")
        self.r.observe(Observation(2,end=True))
        self.assertEqual(self.r.status,"finished")

    def test_flush_before_transition_retains_same_boundary_without_rewrite(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(Path(d)/"db.sqlite")
            ts=TimelineStore(store.path)
            self.two(1,"downed");ts.flush(self.r)
            self.sample(2,"carried");ts.flush(self.r)
            self.two(2.4,"hooked");ts.flush(self.r)
            data=ts.live(self.r.id)
            events={e["type"]:e for e in data["events"] if e["participant_id"]==0}
            self.assertEqual(events["downed_interval"]["timestamp_ms"]+events["downed_interval"]["duration_ms"],events["carried"]["timestamp_ms"])
            self.assertEqual(events["carried_interval"]["timestamp_ms"]+events["carried_interval"]["duration_ms"],events["hooked"]["timestamp_ms"])

if __name__=="__main__":
    unittest.main()

class InjuryStabilityTests(unittest.TestCase):
    def setup_recorder(self):
        self.r=Recorder();self.r.begin(0,"map")
        self.feed(0.1,"free",False);self.feed(.2,"free",False)
        self.feed(.5,"injured",False);self.feed(.6,"injured",False)
    def feed(self,t,state,bar):
        self.r.observe(Observation(t,True,(state,"free","free","free"),confidence=(.95,)*4,deep_wounds=(bar,False,False,False)))
    def events(self,kind):
        return [e for e in self.r.events if e.type==kind and e.participant_id==0]
    def test_false_heals_over_many_frames_are_not_logged(self):
        self.setup_recorder()
        for base in (1.,2.6,4.2):
            for i in range(12):self.feed(base+i*.1,"free",False)
            self.feed(base+1.3,"injured",False)
        self.assertEqual(len(self.events("injured")),1)
        self.assertFalse(self.events("healed"))
        for i in range(23):self.feed(6+i*.1,"free",False)
        self.assertEqual(len(self.events("healed")),1)
        self.assertEqual(self.events("healed")[0].timestamp_ms,6000)
    def test_deep_wound_survives_flicker_and_mend_requires_injured(self):
        self.setup_recorder()
        self.feed(1,"injured",True);self.feed(1.3,"injured",True)
        for base in (2.,3.5,5.):
            for i in range(4):self.feed(base+i*.3,"injured",False)
            self.feed(base+1.1,"free",False)
            self.feed(base+1.2,"injured",True)
        self.assertEqual(len(self.events("deep_wound")),1)
        self.assertFalse(self.events("deep_wound_end"))
        for t in (7,7.4,7.8,8.2,8.6,9.1):self.feed(t,"injured",False)
        self.assertEqual(len(self.events("deep_wound_end")),1)
        self.assertEqual(self.events("deep_wound_end")[0].timestamp_ms,7000)
        self.assertEqual(self.r.stable[0],"injured")
    def test_occlusion_is_not_mending(self):
        self.setup_recorder()
        self.feed(1,"injured",True);self.feed(1.3,"injured",True)
        for t in (2,2.5,3):self.feed(t,"injured",False)
        self.feed(3.3,"injured",None)
        for t in (3.6,4,4.5):self.feed(t,"injured",False)
        self.assertFalse(self.events("deep_wound_end"))
        self.feed(4.8,"injured",True)
        self.assertEqual(len(self.events("deep_wound")),1)

    def test_dim_slash_and_bar_are_distinguished_from_red_portrait(self):
        from PIL import Image,ImageDraw,ImageEnhance
        from dbd_tracker.timeline_hud import injury_slash,deep_wound
        portrait=Image.new("RGB",(60,60),(29,40,33));draw=ImageDraw.Draw(portrait)
        draw.ellipse((12,5,48,55),fill=(112,56,48))
        self.assertFalse(injury_slash(portrait))
        for offset in (-4,2,8):draw.line((0,48+offset,59,7+offset),fill=(220,55,42),width=2)
        for gain in (.45,.7,1,1.4):
            self.assertTrue(injury_slash(ImageEnhance.Brightness(portrait).enhance(gain)))
        bar=Image.new("RGB",(128,32),(22,35,28));draw=ImageDraw.Draw(bar)
        draw.rectangle((5,11,119,18),fill=(70,74,34))
        for gain in (.5,.7,1,1.4):
            self.assertTrue(deep_wound(ImageEnhance.Brightness(bar).enhance(gain)))
        self.assertFalse(deep_wound(Image.new("RGB",(128,32),(75,79,32))))
