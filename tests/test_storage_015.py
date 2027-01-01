"""Portable storage acceptance tests, requiring only Python and SQLite."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from uuid import uuid4

from dbd_tracker.storage.database import read, write, integrity, cancellable_reads
from dbd_tracker.storage.migrations import migrate
from dbd_tracker.storage.recognition_queue import RecognitionQueue
from dbd_tracker.storage.export_queue import ExportQueue
from dbd_tracker.storage.backup import backup, daily, stage_restore


class DurableStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"db.sqlite"

    def test_cancelled_read_does_not_cancel_writes_or_later_reads(self):
        migrate(self.path)
        event=threading.Event()
        with cancellable_reads(event):
            with read(self.path) as db:
                event.set()
                with self.assertRaisesRegex(sqlite3.OperationalError, "interrupted"):
                    db.execute("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n WHERE i<1000000) SELECT sum(i) FROM n").fetchone()
            with self.assertRaises(InterruptedError):
                with read(self.path):
                    self.fail("Cancelled connection opened")
            with write(self.path) as db:
                self.assertEqual(db.execute("SELECT 1").fetchone(),(1,))
        with read(self.path) as db:
            self.assertEqual(db.execute("SELECT 1").fetchone(),(1,))

    def test_migration_preserves_rows_and_foreign_keys(self):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.executescript("""
            CREATE TABLE matches(id INTEGER PRIMARY KEY,fingerprint TEXT UNIQUE NOT NULL,played_at TEXT NOT NULL,
              my_role TEXT NOT NULL,my_character TEXT NOT NULL,my_score INTEGER NOT NULL,
              anonymous_count INTEGER NOT NULL,bot_count INTEGER NOT NULL,skipped_count INTEGER NOT NULL);
            CREATE TABLE encounters(match_id INTEGER NOT NULL REFERENCES matches(id),slot INTEGER NOT NULL,nickname TEXT NOT NULL,
              nickname_key TEXT NOT NULL,character TEXT NOT NULL,role TEXT NOT NULL,relation TEXT NOT NULL,score INTEGER NOT NULL,PRIMARY KEY(match_id,slot));
            INSERT INTO matches VALUES(7,'legacy','2026-01-01T10:00:00+05:00','survivor','A',-1,1,1,0);
            INSERT INTO encounters VALUES(7,2,'player','player','A','survivor','ally',0);
            CREATE TABLE timeline_sessions(id TEXT PRIMARY KEY,match_id INTEGER REFERENCES matches(id) ON DELETE CASCADE);
            INSERT INTO timeline_sessions VALUES('session',7);
            """)
        migrate(self.path)
        with read(self.path) as db:
            row=db.execute("SELECT id,fingerprint,my_score,map_id,uuid FROM matches").fetchone()
            self.assertEqual(row[:4],(7,"legacy",None,None))
            self.assertEqual(len(row[4]),32)
            self.assertEqual(db.execute("SELECT match_id,nickname,score FROM encounters").fetchone(),(7,"player",0))
            self.assertEqual(db.execute("SELECT match_id FROM timeline_sessions").fetchone(),(7,))
            integrity(db)
        migrate(self.path)
        with read(self.path) as db:
            self.assertEqual(db.execute("SELECT uuid FROM matches").fetchone()[0],row[4])
        copies=list((self.path.parent/"backups").glob("before-schema-*.sqlite"))
        self.assertEqual(len(copies),1)
        with closing(sqlite3.connect(copies[0])) as db:
            self.assertEqual(db.execute("SELECT my_score FROM matches").fetchone(),(-1,))

    def test_queue_recovers_and_preserves_distinct_matches(self):
        migrate(self.path);q=RecognitionQueue(self.path)
        a,b=uuid4().hex,uuid4().hex
        one=q.enqueue(b"identical",automatic=True,session_id=a,verified=True)
        self.assertIsNone(q.enqueue(b"identical",automatic=True,session_id=a,verified=True))
        two=q.enqueue(b"identical",automatic=True,session_id=b,verified=True)
        manual=q.enqueue(b"identical",automatic=False,session_id=a,verified=True)
        self.assertEqual(q.get(one).match_uuid,q.get(manual).match_uuid)
        self.assertNotEqual(q.get(two).match_uuid,q.get(one).match_uuid)
        self.assertEqual(q.claim().id,manual)
        reopened=RecognitionQueue(self.path);reopened.recover()
        self.assertEqual(reopened.claim().id,manual)
        reopened.record_result(manual,"[]",True,b"preview")
        # A review is not an active recognition job and cannot block auto jobs.
        self.assertEqual(reopened.claim().id,one)
        reopened.fail(one,"OCR error")
        self.assertEqual(reopened.image(one),b"identical")
        self.assertTrue(reopened.retry(one))
        self.assertEqual(reopened.claim().id,one)
        reopened.record_result(one,"[]",True)
        self.assertEqual(reopened.claim().id,two)
        self.assertEqual(reopened.get(manual).status,"review")

    def test_crash_during_sqlite_write_and_processing(self):
        migrate(self.path);q=RecognitionQueue(self.path)
        capture=q.enqueue(b"data",automatic=False)
        # Abrupt process termination after an uncommitted transaction. No
        # graceful shutdown, rollback or connection-closing code executes.
        script="""import os,sqlite3,sys
p=sys.argv[1]
c=sqlite3.connect(p)
c.execute("BEGIN IMMEDIATE")
c.execute("UPDATE match_captures SET image=NULL")
os._exit(17)
"""
        result=subprocess.run([sys.executable,"-c",script,str(self.path)],check=False)
        self.assertEqual(result.returncode,17)
        self.assertEqual(q.image(capture),b"data")
        script="""import os,sys
from dbd_tracker.storage.recognition_queue import RecognitionQueue
q=RecognitionQueue(sys.argv[1]);q.claim();os._exit(18)
"""
        result=subprocess.run([sys.executable,"-c",script,str(self.path)],check=False)
        self.assertEqual(result.returncode,18)
        self.assertEqual(q.get(capture).status,"processing")
        q.recover();self.assertEqual(q.get(capture).status,"pending")
        with read(self.path) as db:integrity(db)

    def test_export_revision_and_crash_recovery(self):
        migrate(self.path);q=ExportQueue(self.path)
        q.request("csv");first=q.claim("csv");q.request("csv")
        q.finish("csv",first,"file locked")
        self.assertEqual(q.status()["csv"],"pending")
        second=q.claim("csv");self.assertGreater(second,first)
        q.finish("csv",second,"file locked");self.assertEqual(q.status()["csv"],"error")
        q.request("csv");q.claim("csv");q.recover();self.assertEqual(q.status()["csv"],"pending")

    def test_backup_restore_and_retention(self):
        migrate(self.path);q=RecognitionQueue(self.path)
        capture=q.enqueue(b"data",automatic=False)
        snapshot=backup(self.path,self.path.parent/"manual.sqlite")
        q.discard(capture);self.assertEqual(q.get(capture).status,"discarded")
        stage_restore(snapshot,self.path);migrate(self.path)
        self.assertEqual(q.get(capture).status,"pending")
        self.assertEqual(q.image(capture),b"data")
        start=datetime(2026,1,1,tzinfo=timezone.utc)
        for day in range(10):daily(self.path,7,start+timedelta(days=day))
        self.assertEqual(len(list((self.path.parent/"backups").glob("daily-*.sqlite"))),7)
        with write(self.path) as db:
            db.execute("UPDATE recognition_jobs SET status='saved',updated_at='2026-01-01T00:00:00+00:00'")
        kept=q.enqueue(b"pending",automatic=False)
        q.prune(7,start+timedelta(days=10))
        self.assertFalse(q.get(capture).has_image)
        self.assertEqual(q.image(kept),b"pending")

    def test_restore_damaged_database_retains_original(self):
        migrate(self.path);q=RecognitionQueue(self.path)
        cid=q.enqueue(b"data",automatic=False)
        snapshot=backup(self.path,self.path.parent/"manual.sqlite")
        stage_restore(snapshot,self.path)
        damaged=b"not a sqlite database"
        self.path.write_bytes(damaged)
        migrate(self.path)
        self.assertEqual(q.image(cid),b"data")
        quarantined=list((self.path.parent/"backups").glob("damaged-*/db.sqlite"))
        self.assertEqual(len(quarantined),1)
        self.assertEqual(quarantined[0].read_bytes(),damaged)
        with read(self.path) as db:integrity(db)

    def test_auto_ready_crash_after_recognition_is_requeued(self):
        migrate(self.path);q=RecognitionQueue(self.path)
        cid=q.enqueue(b"data",automatic=True,session_id=uuid4().hex,verified=True)
        self.assertEqual(q.claim().id,cid)
        q.record_result(cid,"[]",True,auto_commit=True)
        self.assertEqual(q.get(cid).status,"processing")
        self.assertEqual(q.result(cid)[0],"[]")
        reopened=RecognitionQueue(self.path);reopened.recover()
        self.assertEqual(reopened.claim().id,cid)
        self.assertEqual(reopened.image(cid),b"data")

    def test_fifty_thousand_matches_index_and_parallel_writes(self):
        migrate(self.path)
        with write(self.path) as db:
            db.executemany("""INSERT INTO matches(fingerprint,played_at,my_role,my_character,my_score,
                anonymous_count,bot_count,skipped_count,uuid) VALUES(?,?,?,?,?,?,?,?,?)""",
                [(f"session:{i:032x}","2026-01-01T00:00:00+00:00","survivor","A",None,0,0,0,f"{i:032x}") for i in range(1,50001)])
        with read(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM matches").fetchone()[0],50000)
            self.assertEqual(db.execute("SELECT id FROM matches ORDER BY julianday(played_at) DESC,id DESC LIMIT 100 OFFSET 49900").fetchall()[-1],(1,))
            self.assertIn("matches_time",str(db.execute("EXPLAIN QUERY PLAN SELECT id FROM matches ORDER BY julianday(played_at) DESC,id DESC LIMIT 100").fetchall()))
        from dbd_tracker.storage.repositories.matches import Store
        store=Store(self.path)
        count,page=store.page_matches("survivor","2026",499,100)
        self.assertEqual(count,50000)
        self.assertEqual(len(page),100)
        self.assertEqual(page[-1].id,1)
        self.assertEqual(store.page_matches("killer","2026",0,100),(0,[]))
        queue=RecognitionQueue(self.path)
        failures=[]
        def producer():
            try:
                for _ in range(10):queue.enqueue(b"data",automatic=False)
            except Exception as exc:failures.append(exc)
        threads=[threading.Thread(target=producer) for _ in range(4)]
        for t in threads:t.start()
        for t in threads:t.join()
        self.assertEqual(failures,[])
        self.assertEqual(queue.stats()["pending"],40)
        with read(self.path) as db:integrity(db)


if __name__=="__main__":unittest.main()
