import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from dbd_tracker.timeline import Observation, Recorder, TimelineStore, parse_scores
from dbd_tracker.timeline_capture import digit_count
from dbd_tracker.tracker import Store, demo_match

class TimelineTests(unittest.TestCase):
    def sample(self,r,t,states=("free",)*4,gen=5,**kw):
        r.observe(Observation(t,True,states,gen,confidence=(.95,)*4,**kw))

    def started(self):
        r=Recorder()
        self.sample(r,10);self.sample(r,11);self.sample(r,12)
        return r

    def test_confirmed_hook_and_interval(self):
        r=self.started()
        self.sample(r,13,("hooked","free","free","free"))
        self.sample(r,14,("hooked","free","free","free"))
        self.sample(r,15);self.sample(r,16)
        events=[e for e in r.events if e.participant_id==0]
        self.assertEqual([e.type for e in events],["hooked","hooked_interval","unhook"])
        self.assertEqual(events[1].duration_ms,2000)
        self.assertTrue(events[1].payload["complete"])

    def test_no_fabrication_and_gap(self):
        r=self.started()
        self.sample(r,13,("hooked",)*4);self.sample(r,14,("hooked",)*4)
        r.observe(Observation(18))
        self.sample(r,19);self.sample(r,20)
        self.assertNotIn("unhook",[e.type for e in r.events])
        self.assertTrue(r.partial)
        self.assertTrue(all(not e.payload["complete"] for e in r.events if e.type=="hooked_interval"))

    def test_generator_jump_and_flicker(self):
        r=self.started()
        self.sample(r,13,gen=3);self.sample(r,14,gen=5)
        self.sample(r,15,gen=3);self.sample(r,16,gen=3)
        events=[e for e in r.events if e.type=="generator"]
        self.assertEqual(len(events),1);self.assertEqual(events[0].payload["count"],2)
        self.assertIsNone(digit_count([("3",.9),("5",.9)]))

    def test_score_repeat_and_max(self):
        r=self.started()
        scores=parse_scores([("GREAT SKILL CHECK +300",.95),("REPAIR MAX",.9),("noise",.99)])
        for t in (13,14):self.sample(r,t,scores=scores)
        for t in (15,16):self.sample(r,t,scores=())
        self.sample(r,17,scores=scores)
        events=[e for e in r.events if e.type=="score"]
        self.assertEqual(len(events),4)
        self.assertEqual(sum(e.payload["max"] for e in events),2)

    def test_persistence_link_and_cascade(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(Path(d)/"db.sqlite")
            ts=TimelineStore(store.path);r=self.started();r.names={"0":"Alice"}
            r.finish(15,True);ts.flush(r);ts.flush(r)
            with ts.connect() as db:
                db.execute("INSERT INTO matches(fingerprint,played_at,my_role,my_character,my_score,anonymous_count,bot_count,skipped_count) VALUES('test','date','killer','Spirit',0,0,0,0)")
                TimelineStore.link(db,r.id,1,[SimpleNamespace(role="survivor",status="player",nickname="Alice",slot=3,character="Meg")])
            data=ts.load(1)
            self.assertEqual(data["participants"]["0"]["slot"],3)
            self.assertEqual(len(data["events"]),2)
            store.delete_match(1)
            self.assertIsNone(ts.load(1))
            with ts.connect() as db:self.assertEqual(db.execute("SELECT count(*) FROM timeline_events").fetchone()[0],0)

    def test_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(Path(d)/"db.sqlite");ts=TimelineStore(store.path)
            r=self.started();ts.flush(r);ts.recover()
            with ts.connect() as db:
                self.assertEqual(db.execute("SELECT status,partial FROM timeline_sessions").fetchone(),("interrupted",1))

    def test_atomic_match_save(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(Path(d)/"db.sqlite");ts=TimelineStore(store.path)
            r=self.started();r.names={"2":"DemoScout","3":"Nea Karlsson"}
            r.finish(15,True);ts.flush(r)
            self.assertTrue(store.add(demo_match("Tester"),"Tester",r.id))
            data=ts.load(1)
            self.assertEqual(data["participants"]["2"]["nickname"],"DemoScout")
            self.assertEqual(data["participants"]["3"]["character"],"NEA KARLSSON")
            self.assertEqual(data["participants"]["3"]["nickname"],"")
            self.assertFalse(store.add(demo_match("Tester"),"Tester",r.id))
            self.assertEqual(len(ts.load(1)["events"]),2)

    def test_live_feedback(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(Path(d)/"db.sqlite");ts=TimelineStore(store.path)
            r=self.started();ts.flush(r)
            data=ts.live(r.id);event=data["events"][0]
            ts.add_feedback(r.id,999,"correct","good",event["id"])
            ts.add_feedback(r.id,1234,"missing","not captured")
            data=ts.live(r.id)
            self.assertEqual(data["feedback"][0]["timestamp_ms"],event["timestamp_ms"])
            self.assertEqual(data["feedback"][1]["timestamp_ms"],1234)
            self.assertEqual(len(data["events"]),1)
            with self.assertRaises(ValueError):ts.add_feedback(r.id,0,"incorrect","bad",99999)

    def test_score_catalog_and_compact_points(self):
        r=self.started()
        scores=parse_scores([("HIT+300",.95),("GREAT SKILL CHECK",.95),("+150",.94),
                             ("Future event +42",.99)])
        self.assertEqual(len(scores),3)
        self.sample(r,13,scores=scores)
        events=[e for e in r.events if e.type=="score"]
        self.assertEqual(events[0].payload["score_category"],"brutality")
        self.assertEqual(events[1].payload["semantic"],"great_skill_check")
        self.assertNotIn("semantic",events[2].payload)

    def test_diagnostic_groups_and_ocr_variants(self):
        from dbd_tracker.timeline_catalog import notification_details,event_group,event_label
        r=self.started()
        for t,label in [(13,"SURVIVORFOUND"),(14,"SURVIVOR FOUND")]:
            self.sample(r,t,scores=parse_scores([(label+" +500",.99)]))
        scores=[e for e in r.events if e.type=="score"]
        self.assertEqual(len(scores),1)
        self.assertEqual(scores[0].payload["semantic"],"survivor_found")
        self.assertEqual(scores[0].raw_text,"SURVIVORFOUND +500")
        for label,group in [("caught!","hooks"),("catch","combat"),("entity summoned","hooks"),
                            ("caffeinatedcombo","power"),("deepcut","power"),("frenzied","power"),
                            ("damagegenerator","objectives"),("gate open","endgame"),("bleeding","combat"),
                            ("unrecognized","unknown")]:
            self.assertEqual(notification_details(label)["group"],group)
        self.assertEqual(event_group({"type":"hooked_interval","payload":{}}),"hooks")
        old={"type":"score","payload":{"event":"damagegenerator","points":100},"raw_text":"DAMAGEGENERATOR +100"}
        self.assertEqual(event_group(old),"objectives")
        self.assertEqual(event_label(old,False),"DAMAGE GENERATOR")

    def test_injury_and_bot_observations(self):
        r=self.started()
        self.sample(r,13,("injured","free","free","free"),bot_slots=(2,))
        self.sample(r,14,("injured","free","free","free"),bot_slots=(2,))
        self.sample(r,15);self.sample(r,16,bot_slots=(2,));self.sample(r,17)
        self.assertEqual(sum(e.type=="bot_present" for e in r.events),1)
        self.assertIn("healed",[e.type for e in r.events])
        self.assertNotIn("disconnect",[e.type for e in r.events])

    def test_zero_count_does_not_invent_gate(self):
        r=self.started()
        self.sample(r,13,gen=0);self.sample(r,14,gen=0)
        self.assertIn("generators_complete",[e.type for e in r.events])
        self.assertNotIn("gate_open",[e.type for e in r.events])

    def test_visible_flags_chase_and_deep_wound(self):
        r=self.started();f=(False,)*4
        for t in (13,14):self.sample(r,t,chases=f,deep_wounds=f)
        for t in (15,16):self.sample(r,t,states=("free","injured","free","free"),
                                      chases=(False,True,False,False),deep_wounds=(False,True,False,False))
        # One disappearing arc does not end the chase.
        self.sample(r,17,states=("free","injured","free","free"),chases=f,deep_wounds=f)
        self.sample(r,18,states=("free","injured","free","free"),chases=(False,True,False,False),deep_wounds=(False,True,False,False))
        for t in (19,20,21):self.sample(r,t,states=("free","injured","free","free"),chases=f,deep_wounds=f)
        self.assertEqual([(e.type,e.participant_id) for e in r.events if e.type in
                          ("chase_start","chase_end","deep_wound","deep_wound_end")],
                         [("deep_wound",1),("chase_start",1),("deep_wound_end",1),("chase_end",1)])
        interval=next(e for e in r.events if e.type=="chase_interval")
        self.assertTrue(interval.payload["complete"]);self.assertEqual(interval.duration_ms,4000)

    def test_exit_and_collapse_are_independent(self):
        r=self.started()
        for t in (13,14):self.sample(r,t,gen=1,exit_ready=False,collapse=False)
        for t in (15,16):self.sample(r,t,gen=None,exit_ready=True,collapse=False)
        self.assertEqual(r.gen,0)
        self.assertEqual([e.type for e in r.events].count("generators_complete"),1)
        self.assertNotIn("gate_open",[e.type for e in r.events])
        for t in (17,18,19):self.sample(r,t,gen=None,exit_ready=True,collapse=True)
        self.assertEqual([e.type for e in r.events].count("gate_open"),1)
        self.assertEqual([e.type for e in r.events].count("exit_ready"),1)
        self.assertEqual(parse_scores([("BLEEDING +3",.99),("GATE OPEN +500",.99)]),())

    def test_hatch_does_not_complete_generators(self):
        r=self.started()
        for t in (13,14):self.sample(r,t,gen=2,exit_ready=False,hatch_open=False)
        for t in (15,16):self.sample(r,t,gen=None,exit_ready=True,hatch_open=True,collapse=False)
        for t in (17,18):self.sample(r,t,gen=None,exit_ready=True,hatch_open=False,collapse=True)
        kinds=[e.type for e in r.events]
        self.assertEqual(r.gen,2)
        self.assertIn("hatch_open",kinds);self.assertIn("hatch_closed",kinds)
        self.assertNotIn("generators_complete",kinds)
        self.assertEqual(kinds.count("gate_open"),1)

    def test_actions_and_hook_stages(self):
        r=self.started()
        for t in (13,14):self.sample(r,t,activities=("repair","idle","idle","idle"))
        self.sample(r,15,activities=(None,"idle","idle","idle"))
        for t in (16,17):self.sample(r,t,activities=("repair","idle","idle","idle"))
        for t in (18,19):self.sample(r,t,states=("injured","free","free","free"),activities=("self_heal","idle","idle","idle"))
        for t in (20,21,22,23):
            self.sample(r,t,states=("free","hooked","free","free"),hook_counts=(None,2,None,None))
        kinds=[e.type for e in r.events]
        self.assertEqual(kinds.count("repair_start"),1);self.assertIn("repair_end",kinds)
        self.assertIn("self_heal_start",kinds)
        self.assertEqual([e.payload["stage"] for e in r.events if e.type=="hook_stage"],[2])

    def test_tick_ridges(self):
        from dbd_tracker.timeline_hud import hook_ticks
        from PIL import Image,ImageDraw
        a=Image.new("RGB",(31,31),"#333333")
        self.assertIsNone(hook_ticks(a))
        ImageDraw.Draw(a).rectangle((9,5,11,25),fill="#bbbbbb")
        self.assertEqual(hook_ticks(a),1)
        ImageDraw.Draw(a).rectangle((18,5,20,25),fill="#bbbbbb")
        self.assertEqual(hook_ticks(a),2)

    def test_final_hud_outcomes_and_no_resurrection(self):
        r=self.started()
        for t in (13,14):self.sample(r,t,states=("escaped","hooked","escaped","escaped"))
        self.sample(r,15,states=("escaped","sacrificed","escaped","escaped"))
        for t in (16,17):self.sample(r,t)
        kinds=[(e.type,e.participant_id) for e in r.events if e.type in ("escaped","sacrificed")]
        self.assertEqual(kinds,[("escaped",0),("escaped",2),("escaped",3),("sacrificed",1)])
        self.assertEqual(r.stable,["escaped","sacrificed","escaped","escaped"])

    def test_sparse_counter_two_observations(self):
        r=self.started()
        self.sample(r,13,gen=4);self.sample(r,13.3,gen=None);self.sample(r,13.6,gen=None)
        self.sample(r,14,gen=4)
        self.assertEqual(r.gen,4)

    def test_no_points_or_injury_interval_in_view(self):
        from dbd_tracker.timeline_view import display_label,visible_event
        from dbd_tracker.timeline_catalog import event_label
        action={"type":"score","payload":{"event":"hit","points":300},"participant_id":None}
        self.assertEqual(event_label(action,True),"Нанёс удар")
        self.assertFalse(visible_event({"type":"injured_interval","payload":{}}))
        self.assertEqual(parse_scores([("CHASED +100",.99),("HOOKED +1000",.99),("CAUGHT! +1000",.99)]),())
        self.assertEqual(display_label({"type":"chase_start","participant_id":0,"payload":{}},{"participants":{"0":{"character":"Meg"}}},True),"Начало погони (Meg)")
        self.assertEqual(display_label({"type":"deep_wound_end","participant_id":0,"payload":{}},{"names":{"0":"Alice"}},True),"Подлатался (Alice)")

    def test_static_obsession_never_chasing(self):
        from PIL import Image,ImageDraw
        from dbd_tracker.timeline_hud import chase_marker
        im=Image.new("RGB",(126,95),"#171717");d=ImageDraw.Draw(im)
        d.line([(30,10),(14,38),(18,69),(32,82)],fill="#888888",width=5)
        d.line([(96,10),(112,38),(108,69),(94,82)],fill="#888888",width=5)
        h={}
        self.assertFalse(chase_marker(im,h))
        self.assertFalse(chase_marker(im,h))
        self.assertTrue(h.get("obsession"))

    def test_activity_glyphs_and_intervals(self):
        from dbd_tracker.timeline_hud import ACTIVITY_TYPES,references
        from dbd_tracker.timeline_catalog import event_group
        self.assertEqual(len(ACTIVITY_TYPES),10)
        for k in ACTIVITY_TYPES:self.assertIn("activity_symbol_"+k,references())
        r=self.started()
        for t in (13,14):self.sample(r,t,activities=("open_chest","idle","idle","idle"))
        for t in (15,16):self.sample(r,t,activities=("idle","idle","idle","idle"))
        kinds=[e.type for e in r.events]
        self.assertIn("open_chest_start",kinds);self.assertIn("open_chest_end",kinds);self.assertIn("open_chest_interval",kinds)
        self.assertEqual(event_group({"type":"open_chest_interval","payload":{}}),"objectives")

    def test_hud_features_file(self):
        from dbd_tracker.timeline_hud import references,collapse_bar,deep_wound,gate_ready
        from PIL import Image,ImageDraw
        self.assertTrue({"free","injured","downed","carried","hooked","exit_ready"}.issubset(references()))
        a=Image.new("RGB",(300,85),"#222222")
        self.assertFalse(collapse_bar(a))
        for color in ("#b0b0b0","#e22d19"):
            b=a.copy();ImageDraw.Draw(b).line((0,42,299,42),fill=color,width=2)
            self.assertTrue(collapse_bar(b))
        a=Image.new("RGB",(112,18),"#222222")
        self.assertFalse(deep_wound(a))
        ImageDraw.Draw(a).rectangle((4,7,89,11),fill="#baac38")
        self.assertTrue(deep_wound(a))
        self.assertIsNone(gate_ready(Image.new("RGB",(60,60),"#222222")))
