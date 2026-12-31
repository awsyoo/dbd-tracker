"""Integration tests for persistent capture commits and field-level correction locks."""
from dataclasses import asdict,replace
import json
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4
from dbd_tracker import tracker
from dbd_tracker.storage.database import read,write
from dbd_tracker.storage.recognition_queue import RecognitionQueue


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=tracker.Store(Path(self.tmp.name)/"db.sqlite")
        self.jobs=RecognitionQueue(self.store.path)
        self.rows=tracker.demo_match("Tester")

    def prepare(self,rows,session,automatic=True,verified=True):
        job=self.jobs.enqueue(b"capture",automatic=automatic,session_id=session,verified=verified)
        self.assertEqual(self.jobs.claim().id,job)
        self.jobs.record_result(job,json.dumps([asdict(r) for r in rows]),True)
        return job

    def test_recapture_same_session_and_identical_distinct_session(self):
        a,b=uuid4().hex,uuid4().hex
        first=self.prepare(self.rows,a)
        mid,added=self.store.save_capture(first,self.rows,"Tester")
        self.assertTrue(added)
        repeat=self.prepare(self.rows,a,False)
        self.assertEqual(self.store.save_capture(repeat,self.rows,"Tester",manual=True),(mid,False))
        other=self.prepare(self.rows,b)
        self.assertTrue(self.store.save_capture(other,self.rows,"Tester")[1])
        self.assertEqual(len(self.store.list_matches()),2)
        # No identity supplied: never assume equal scoreboard content is same match.
        self.assertTrue(self.store.add(self.rows,"Tester"))
        self.assertTrue(self.store.add(self.rows,"Tester"))
        self.assertEqual(len(self.store.list_matches()),4)

    def test_ambiguous_capture_requires_manual_confirmation_and_can_attach(self):
        original=self.prepare(self.rows,uuid4().hex)
        mid,_=self.store.save_capture(original,self.rows,"Tester")
        unbound=self.prepare(self.rows,"",False,False)
        with self.assertRaises(ValueError):self.store.save_capture(unbound,self.rows,"Tester")
        self.jobs.attach(unbound,mid)
        self.assertEqual(self.store.save_capture(unbound,self.rows,"Tester",manual=True),(mid,False))

    def test_manual_field_protection_and_undo(self):
        a=uuid4().hex
        rows=[replace(r,score=-1,perks=(None,None,None,None)) if r.slot==2 else r for r in self.rows]
        job=self.prepare(rows,a)
        mid,_=self.store.save_capture(job,rows,"Tester")
        _,edit=self.store.load_match(mid,"Tester")
        edit[1]=replace(edit[1],nickname="Corrected",perks=("Bond",None,None,None))
        self.store.edit_match(mid,edit,"Tester")
        newer=[replace(r,score=0,perks=("Lithe","Kindred",None,None)) if r.slot==2 else r for r in rows]
        repeat=self.prepare(newer,a,False)
        self.store.save_capture(repeat,newer,"Tester",manual=True)
        self.store.fill_detected_map(tracker.session_fingerprint(a),"coaltower")
        match,loaded=self.store.load_match(mid,"Tester")
        self.assertEqual(match.map_id,"coaltower")
        self.assertEqual(loaded[1].nickname,"Corrected")
        self.assertEqual(loaded[1].score,0)
        self.assertEqual(loaded[1].perks[:2],("Bond","Kindred"))
        correction=next(c for c in self.store.correction_history(mid) if c["field"]=="slot:2:nickname")
        self.store.undo_correction(mid,correction["id"],"Tester")
        self.assertEqual(self.store.load_match(mid,"Tester")[1][1].nickname,rows[1].nickname)

    def test_open_history_edit_does_not_overwrite_new_recognition(self):
        session=uuid4().hex
        rows=[replace(r,score=-1,perks=(None,None,None,None)) if r.slot==2 else r for r in self.rows]
        job=self.prepare(rows,session)
        mid,_=self.store.save_capture(job,rows,"Tester")
        _,baseline=self.store.load_match(mid,"Tester")
        edited=list(baseline)
        edited[1]=replace(edited[1],nickname="Corrected")
        newer=[replace(r,score=0,perks=("Bond",None,None,None)) if r.slot==2 else r for r in rows]
        self.store.add(newer,"Tester",match_id=session,map_id="coaltower")
        self.store.edit_match(mid,edited,"Tester",baseline=baseline)
        match,loaded=self.store.load_match(mid,"Tester")
        self.assertEqual((loaded[1].nickname,loaded[1].score,loaded[1].perks[0],match.map_id),("Corrected",0,"Bond","coaltower"))
        self.assertEqual([c["field"] for c in self.store.correction_history(mid)],["slot:2:nickname"])
        duplicate=[replace(r,perks=(None,"Bond",None,None)) if r.slot==2 else r for r in rows]
        self.store.add(duplicate,"Tester",match_id=session)
        self.assertEqual(self.store.load_match(mid,"Tester")[1][1].perks[:2],("Bond",None))

    def test_stale_review_cannot_save_after_reassociation(self):
        first=self.prepare(self.rows,uuid4().hex)
        mid,_=self.store.save_capture(first,self.rows,"Tester")
        draft=self.prepare(self.rows,"",False,False)
        expected=(self.jobs.get(draft).match_uuid,self.jobs.result(draft)[0])
        self.jobs.attach(draft,mid)
        with self.assertRaises(ValueError):
            self.store.save_capture(draft,self.rows,"Tester",manual=True,expected=expected)
        self.assertEqual(self.jobs.get(draft).status,"review")

    def test_atomic_save_failure_keeps_draft(self):
        a=uuid4().hex
        job=self.prepare(self.rows,a)
        with write(self.store.path) as db:
            db.execute("CREATE TRIGGER reject_match BEFORE INSERT ON matches BEGIN SELECT RAISE(ABORT,'test'); END")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):self.store.save_capture(job,self.rows,"Tester")
        self.assertEqual(self.jobs.get(job).status,"review")
        self.assertEqual(self.jobs.image(job),b"capture")
        self.assertEqual(self.store.list_matches(),[])
        with write(self.store.path) as db:db.execute("DROP TRIGGER reject_match")
        self.assertTrue(self.store.save_capture(job,self.rows,"Tester")[1])
        self.assertEqual(self.jobs.get(job).status,"saved")

    def test_sql_null_distinct_from_zero_and_bot_profiles(self):
        rows=[replace(r,score=-1) if r.slot==1 else replace(r,score=0) if r.slot==2 else r for r in self.rows]
        self.store.add(rows,"Tester")
        with read(self.store.path) as db:
            self.assertEqual(db.execute("SELECT my_score,map_id FROM matches").fetchone(),(None,None))
            self.assertEqual(db.execute("SELECT score FROM encounters WHERE slot=2").fetchone(),(0,))
        names=[row[0] for row in self.store.tables()["Игроки"][1:]]
        self.assertNotIn("Nea Karlsson",names)


if __name__=="__main__":unittest.main()
