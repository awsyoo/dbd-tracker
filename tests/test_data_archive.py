from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from dbd_tracker import data_archive as a, tracker as t
from dbd_tracker.timeline import TimelineStore


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name)
        self.src=t.Store(self.home/"source.sqlite");self.dst=t.Store(self.home/"target.sqlite")
        self.cfg={**t.DEFAULT_CONFIG,"my_nickname":"Example","service_account_file":"secret.json","spreadsheet_id":"private","api_token":"secret"}
        self.overlay=self.home/"overlays";self.overlay.mkdir()
        self.cfgpath=self.home/"config.json"
        self.src.add(t.demo_match("Example"),"Example")

    def snapshot(self, groups=("history","timeline","players","settings","layout")):
        return a.snapshot(self.src.path,groups,self.cfg,self.overlay)

    def apply(self,data):
        return a.apply_archive(self.dst.path,data,self.cfg,self.cfgpath,self.overlay)

    def test_roundtrip_and_duplicate_nonoverwrite(self):
        self.dst.add([replace(r,score=500+r.slot) for r in t.demo_match("Other")],"Other")
        original=self.dst.load_match(1,"Other")[0]
        data=self.snapshot()
        path=self.home/"transfer.zip";a.write_archive(path,data)
        first,_=self.apply(a.read_archive(path))
        self.assertEqual(first["added"],1)
        self.assertEqual(len(self.dst.list_matches()),2)
        self.assertEqual(self.dst.load_match(1,"Other")[0],original)
        self.assertEqual(self.dst.load_match(2,"Example")[0].my_perks_json,self.src.load_match(1,"Example")[0].my_perks_json)
        self.assertEqual(self.apply(data)[0]["duplicates"],1)
        self.assertEqual(len(self.dst.list_matches()),2)

    def test_legacy_scoreboard_fingerprint_collision_does_not_merge(self):
        data=self.snapshot(("history",))
        data["version"]=1
        row=data["tables"]["matches"][0]
        row.pop("uuid")
        row["fingerprint"]="a"*64
        self.assertEqual(self.apply(data)[0]["added"],1)
        self.assertEqual(self.apply(data)[0]["duplicates"],1)
        # A separate old archive with the same scoreboard hash is ambiguous.
        row["played_at"]="2026-01-02T03:04:05+00:00"
        self.assertEqual(self.apply(data)[0]["added"],1)
        self.assertEqual(len(self.dst.list_matches()),2)

    def test_settings_layout_only_and_secrets(self):
        (self.overlay/"streamers.json").write_text(json.dumps({"client_id":"SECRET","enabled":True,"badge_x":.08}))
        data=self.snapshot(("settings","layout"))
        self.assertEqual(data["tables"],{})
        self.assertNotIn("secret",json.dumps(data).lower())
        self.assertNotIn("private",json.dumps(data))
        self.assertNotIn("client_id",json.dumps(data))
        self.assertNotIn("enabled",data["layout"]["streamers.json"])
        self.cfg["my_nickname"]="Target"
        _,cfg=self.apply(data)
        self.assertEqual(cfg["my_nickname"],"Example")
        self.assertEqual(cfg["service_account_file"],"secret.json")
        self.assertEqual(json.loads((self.overlay/"streamers.json").read_text())["client_id"],"SECRET")
        self.assertEqual(len(self.dst.list_matches()),0)

    def test_timeline_remaps_events_and_feedback(self):
        timeline=TimelineStore(self.src.path)
        TimelineStore(self.dst.path)
        self.dst.add([replace(r,score=300+r.slot) for r in t.demo_match("Other")],"Other")
        with timeline.connect() as db:
            db.execute("INSERT INTO timeline_sessions(id,match_id,started_at,status) VALUES('s',1,'2026-12-28','finished')")
            db.execute("INSERT INTO timeline_events(id,session_id,type,category,timestamp_ms,detected_at,source,confidence,payload) VALUES(1,'s','start','match',0,'2026-12-28','hud',1,'{}')")
            db.execute("INSERT INTO timeline_feedback(session_id,event_id,timestamp_ms,verdict,note) VALUES('s',1,0,'correct','note')")
        with TimelineStore(self.dst.path).connect() as db:
            db.execute("INSERT INTO timeline_sessions(id,match_id,started_at,status) VALUES('existing',1,'2026-12-28','finished')")
            db.execute("INSERT INTO timeline_events(id,session_id,type,category,timestamp_ms,detected_at,source,confidence,payload) VALUES(1,'existing','start','match',0,'2026-12-28','hud',1,'{}')")
        self.assertEqual(self.apply(self.snapshot())[0]["timelines"],1)
        with TimelineStore(self.dst.path).connect() as db:
            self.assertEqual(db.execute("SELECT match_id FROM timeline_sessions WHERE id='s'").fetchone()[0],2)
            e=db.execute("SELECT id FROM timeline_events WHERE session_id='s'").fetchone()[0]
            self.assertNotEqual(e,1)
            self.assertEqual(db.execute("SELECT event_id FROM timeline_feedback WHERE session_id='s'").fetchone()[0],e)
        self.assertEqual(self.apply(self.snapshot())[0]["timelines"],0)

    def test_invalid_archive_and_atomic_rollback(self):
        path=self.home/"bad.zip"
        with zipfile.ZipFile(path,"w") as z:z.writestr("../outside",b"no")
        with self.assertRaises(ValueError):a.read_archive(path)
        data=self.snapshot()
        data["version"]=99
        with self.assertRaises(ValueError):self.apply(data)
        data=self.snapshot()
        with patch.object(a,"_atomic",side_effect=OSError("fixture")):
            with self.assertRaises(OSError):self.apply(data)
        self.assertEqual(self.dst.list_matches(),[])
        self.assertFalse(self.cfgpath.exists())

    def test_history_only(self):
        data=self.snapshot(("history",))
        self.assertEqual(set(data["tables"]),set(a.GROUPS["history"]))
        self.assertEqual(data["settings"],{})
        self.assertEqual(self.apply(data)[0]["added"],1)
        self.assertFalse(self.cfgpath.exists())
        with self.assertRaises(ValueError):self.snapshot(("timeline",))

if __name__=="__main__":unittest.main()
