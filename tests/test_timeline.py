import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from timeline import Observation, Recorder, TimelineStore, parse_scores
from timeline_capture import digit_count
from tracker import Store, demo_match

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
            self.assertNotIn("3",data["participants"])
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
        from timeline_catalog import notification_details,event_group,event_label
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
        self.assertEqual(event_label(old,False),"DAMAGE GENERATOR +100")

    def test_injury_and_bot_observations(self):
        r=self.started()
        self.sample(r,13,("injured","free","free","free"),bot_slots=(2,))
        self.sample(r,14,("injured","free","free","free"),bot_slots=(2,))
        self.sample(r,15);self.sample(r,16,bot_slots=(2,))
        self.assertEqual(sum(e.type=="bot_present" for e in r.events),1)
        self.assertIn("healed",[e.type for e in r.events])
        self.assertNotIn("disconnect",[e.type for e in r.events])

    def test_zero_count_does_not_invent_gate(self):
        r=self.started()
        self.sample(r,13,gen=0);self.sample(r,14,gen=0)
        self.assertIn("generators_complete",[e.type for e in r.events])
        self.assertNotIn("gate_open",[e.type for e in r.events])
