import collections
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from dbd_tracker import tracker
from scripts.migrate import migrate

def rows(seed, own="survivor"):
    chars=["STEVE HARRINGTON","LARA CROFT","NEA KARLSSON","TREVOR BELMONT","THE SPIRIT"]
    nicks=["TestSelf","Lara Croft","TestPeer","NotApproved","TestKiller"] if own=="survivor" else ["TestPeer","Lara Croft","Other","NotApproved","TestSelf"]
    return [tracker.Row(i+1,chars[i],nicks[i],"killer" if i==4 else "survivor",seed*100+i,
               "self" if nicks[i]=="TestSelf" else "anonymous" if i==1 else "skip" if i==3 else "player",
               .95,False,outcome=["escaped","dead","dead","escaped","unknown"][i]) for i in range(5)]

class ConfigTests(unittest.TestCase):
    def test_defaults_and_legacy(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/"config.json"
            self.assertEqual(tracker.config(p,require_nick=False)["my_nickname"],"")
            with self.assertRaises(ValueError):tracker.config(p)
            tracker.save_config({"my_nickname":"TestSelf","spreadsheet_id":"","service_account_file":""},p)
            self.assertEqual(tracker.config(p)["my_nickname"],"TestSelf")
            with patch.dict(os.environ,{"DBD_TRACKER_HOME":""}):
                self.assertEqual(tracker.choose_home(root),root)
            self.assertEqual(tracker.config(p)["auto_review_min_confidence"],.8)
    def test_validate_settings(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            base=tracker.validate_settings({"my_nickname":" TestSelf "})
            self.assertEqual(base["my_nickname"],"TestSelf")
            self.assertEqual(base["spreadsheet_id"],"")
            with self.assertRaises(ValueError):tracker.validate_settings({"my_nickname":" "})
            with self.assertRaises(ValueError):tracker.parse_spreadsheet_id("https://not-google.invalid/spreadsheets/d/test")
            self.assertEqual(tracker.parse_spreadsheet_id("https://docs.google.com/spreadsheets/d/Example_123/edit"),"Example_123")
            p=root/"test-key.json"
            p.write_text(json.dumps({"type":"service_account","client_email":"placeholder@example.invalid","private_key":"NOT_A_REAL_KEY"}))
            self.assertEqual(tracker.validate_settings({"my_nickname":"TestSelf","spreadsheet_id":"TestSheet","service_account_file":p.name},root)["service_account_file"],p.name)
            with self.assertRaises(ValueError):tracker.validate_settings({"my_nickname":"TestSelf","spreadsheet_id":"TestSheet","service_account_file":"nonexistent.json"},root)

class HistoryTests(unittest.TestCase):
    def test_identical_matches_with_distinct_session_ids(self):
        from uuid import uuid4
        with tempfile.TemporaryDirectory() as d:
            store=tracker.Store(Path(d)/"db.sqlite")
            a,b=uuid4().hex,uuid4().hex
            original=rows(1)
            self.assertTrue(store.add(original,"TestSelf",match_id=a))
            self.assertFalse(store.add(original,"TestSelf",match_id=a))
            self.assertTrue(store.add(original,"TestSelf",match_id=b))
            store.edit_match(1,original,"TestSelf")
            store.edit_match(2,original,"TestSelf")
            self.assertFalse(store.add(original,"TestSelf",match_id=b))
            self.assertEqual(len(store.list_matches()),2)

    def test_role_tabs_partition_history_and_keep_original_ids(self):
        with tempfile.TemporaryDirectory() as d:
            store=tracker.Store(Path(d)/"db.sqlite")
            survivor=rows(1)
            survivor[0].perks=("Bond","Lithe","Adrenaline","Hyperfocus")
            killer=rows(2,"killer")
            killer[4].perks=("Spirit Fury","Rancor","No Way Out","Corrupt Intervention")
            unknown=rows(3)
            unknown[0].nickname="OtherPlayer"
            unknown[0].status="player"
            store.add(survivor,"TestSelf")
            store.add(killer,"TestSelf")
            store.add(unknown,"TestSelf")
            tabs=store.tables()
            all_rows=tabs["Матчи"]
            surv=tabs["Матчи (выживший)"]
            kill=tabs["Матчи (убийца)"]
            self.assertEqual([row[0] for row in all_rows[1:]],[3,2,1])
            self.assertEqual(surv,[all_rows[0],all_rows[3]])
            self.assertEqual(kill,[all_rows[0],all_rows[2]])
            self.assertEqual(all_rows[1][2],"Не определена")
            self.assertEqual(surv[1][10:15],["Bond","Lithe","Adrenaline","Hyperfocus","4/4"])
            self.assertEqual(kill[1][10:15],["Spirit Fury","Rancor","No Way Out","Corrupt Intervention","4/4"])
            store.export(Path(d)/"csv")
            self.assertTrue((Path(d)/"csv"/"Матчи (выживший).csv").exists())
            self.assertTrue((Path(d)/"csv"/"Матчи (убийца).csv").exists())

    def test_anonymous_and_repeat(self):
        with tempfile.TemporaryDirectory() as d:
            s=tracker.Store(Path(d)/"db.sqlite")
            self.assertTrue(s.add(rows(1),"TestSelf",match_id="1"*32))
            self.assertFalse(s.add(rows(1),"TestSelf",match_id="1"*32))
            self.assertTrue(s.add(rows(2,"killer"),"TestSelf"))
            tabs=s.tables()
            self.assertEqual(collections.Counter(r[8] for r in tabs["Встречи"][1:]),{1:4,2:4})
            self.assertTrue(all(r[9]=="2/4" for r in tabs["Матчи"][1:]))
            players={r[0]:r for r in tabs["Игроки"][1:]}
            self.assertNotIn("Lara Croft",players)
            self.assertNotIn("NotApproved",players)
            self.assertEqual(players["TestPeer"][1:3],[2,"Друг, Враг"])
            self.assertEqual(s.encounter_counts({"testpeer","Lara Croft","NotApproved","missing"}),{"testpeer":2,"Lara Croft":0,"NotApproved":0,"missing":0})
            self.assertEqual(tabs["Моя статистика"][8][1],1)
            self.assertEqual(tabs["Моя статистика"][8][8],.5)
            with closing(sqlite3.connect(s.path)) as db, db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM encounters WHERE status<>'player' AND nickname<>''").fetchone()[0],0)
            s.export(Path(d)/"csv")
            self.assertTrue((Path(d)/"csv"/"Матчи.csv").exists())
    def test_legacy_migration_and_missing_seats(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"legacy.sqlite"
            with closing(sqlite3.connect(p)) as db, db:
                db.executescript("""
                CREATE TABLE matches(id INTEGER PRIMARY KEY,fingerprint TEXT UNIQUE NOT NULL,played_at TEXT NOT NULL,my_role TEXT NOT NULL,my_character TEXT NOT NULL,my_score INTEGER NOT NULL,anonymous_count INTEGER NOT NULL,bot_count INTEGER NOT NULL,skipped_count INTEGER NOT NULL);
                CREATE TABLE encounters(match_id INTEGER NOT NULL,slot INTEGER NOT NULL,nickname TEXT NOT NULL,nickname_key TEXT NOT NULL,character TEXT NOT NULL,role TEXT NOT NULL,relation TEXT NOT NULL,score INTEGER NOT NULL,PRIMARY KEY(match_id,slot));
                INSERT INTO matches VALUES(1,'finger','2026-01-01T13:10:00+05:00','survivor','STEVE HARRINGTON',10000,2,0,0);
                INSERT INTO encounters VALUES(1,2,'TestPeer','testpeer','NEA KARLSSON','survivor','ally',1000);
                INSERT INTO encounters VALUES(1,5,'TestKiller','testkiller','THE SPIRIT','killer','opponent',2000);
                """)
            s=tracker.Store(p);tabs=s.tables()
            self.assertEqual(len(tabs["Встречи"])-1,4)
            self.assertEqual(sum(r[1]=="Ник не сохранён" for r in tabs["Встречи"][1:]),2)
            self.assertEqual(len(tabs["Игроки"])-1,2)
            self.assertEqual(tabs["Матчи"][1][9],"2/4")
            self.assertEqual(tabs["Матчи"][1][1],"01.01.2026 13:10")
            self.assertEqual(len(tracker.Store(p).tables()["Встречи"]),5)
    def test_periods_and_missing_results(self):
        now=datetime(2026,2,1,tzinfo=timezone.utc)
        ms=[tracker.MatchData(i,(now-timedelta(days=days)).isoformat(),role,"Test",1000,"unknown",None,None,None,0)
            for i,(days,role) in enumerate([(0,"survivor"),(7,"survivor"),(30,"killer"),(31,"killer")],1)]
        d=tracker.build_dashboard(ms,now)
        self.assertEqual(d[0][:6],["Всего матчей",4,"За 7 дней",2,"За 30 дней",3])
        self.assertEqual(d[8][1],"")
        self.assertEqual(d[8][8],"")

def all_named_killer_rows():
    result = rows(9, "killer")
    for row, nickname in zip(result, ["TestPeer1", "1 2 3 4", "TestPeer3", "TestPeer4", "TestSelf"]):
        row.nickname = nickname
        row.status = "self" if nickname == "TestSelf" else "player"
        if row.role == "survivor":
            row.outcome = "dead"
    return result


class CharacterNamesTests(unittest.TestCase):
    def test_catalog_roundtrip(self):
        self.assertEqual(collections.Counter(v["role"] for v in tracker.CHARACTERS.values()),
                         {"survivor":55,"killer":45})
        for base,data in tracker.CHARACTERS.items():
            for name in (base,data["ru"],data.get("en",base),*data["aliases"]):
                with self.subTest(name=name):
                    self.assertEqual(tracker.canonical_character(name),base)
                    self.assertEqual(tracker.character_display_name(name,"ru"),data["ru"])
                    self.assertEqual(tracker.character_display_name(name,"en"),data.get("en",base))
        for name in ("Vecna","Векна","Future Character"):
            self.assertEqual(tracker.canonical_character(name),name)

    def test_skin_prefix_and_nick(self):
        cases=[("HENRY CREEL player42","THE FIRST"),
               ("ГЕНРИ КРИЛ player42","THE FIRST"),
               ("BABA YAGA player42","THE HUNTRESS"),
               ("ALUCARD player42","TREVOR BELMONT"),
               ("2B player42","FENG MIN"), ("A2 player42","YUI KIMURA")]
        for text,base in cases:
            with self.subTest(text=text):
                name,nick,_,_,_=tracker.Reader.parse_boxes([(6,200,text,.96)])
                self.assertEqual(name,base)
                self.assertEqual(nick,"player42")
        self.assertEqual(tracker.classify("THE FIRST","Henry Creel",False,"TestSelf"),"anonymous")
        self.assertEqual(tracker.classify("THE FIRST","player42",True,"TestSelf"),"player")

    def test_history_aliases_and_recapture(self):
        with tempfile.TemporaryDirectory() as d:
            store=tracker.Store(Path(d)/"db.sqlite")
            match=rows(9,"killer")
            match[4].character="Henry Creel"
            match[3].character="Alucard"
            self.assertTrue(store.add(match,"TestSelf",match_id="1"*32))
            with closing(sqlite3.connect(store.path)) as db, db:
                db.execute("UPDATE matches SET my_character='HENRY CREEL',fingerprint='legacy-skin'")
                db.execute("UPDATE encounters SET character='ALUCARD' WHERE slot=4")
            match[4].character="Первый"
            match[3].character="Тревор Бельмонт"
            self.assertFalse(store.add(match,"TestSelf",match_id="1"*32))
            second=rows(10,"killer")
            second[4].character="THE FIRST"
            self.assertTrue(store.add(second,"TestSelf"))
            ru=store.tables("ru");en=store.tables("en")
            self.assertEqual([r[3] for r in ru["Матчи"][1:]],["Первый","Первый"])
            self.assertEqual([r[3] for r in en["Матчи"][1:]],["THE FIRST","THE FIRST"])
            self.assertTrue(any(r[2]=="Тревор Бельмонт" and r[8]==1 for r in ru["Встречи"][1:]))
            self.assertEqual([r[8] for r in ru["Моя статистика"] if r[7]=="Первый"],[2])
            self.assertEqual([r[8] for r in en["Моя статистика"] if r[7]=="THE FIRST"],[2])
            store.export(Path(d)/"csv","ru")
            self.assertIn("Первый",(Path(d)/"csv"/"Матчи.csv").read_text(encoding="utf-8-sig"))
            with closing(sqlite3.connect(store.path)) as db, db:
                self.assertEqual(db.execute("SELECT my_character FROM matches WHERE id=1").fetchone()[0],"HENRY CREEL")


class RegressionTests(unittest.TestCase):
    def test_store_closes_every_connection_even_on_error(self):
        connect=sqlite3.connect
        connections=[]
        def track(*args, **kwargs):
            db=connect(*args, **kwargs)
            connections.append(db)
            return db
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"db.sqlite"
            try:
                with patch.object(tracker.sqlite3,"connect",side_effect=track):
                    store=tracker.Store(path)
                    self.assertTrue(store.add(rows(1),"TestSelf",match_id="1"*32))
                    self.assertFalse(store.add(rows(1),"TestSelf",match_id="1"*32))
                    store.tables()
                    store.export(Path(d)/"csv")
                    with closing(connect(path)) as db, db:
                        db.execute("""CREATE TRIGGER fail_insert BEFORE INSERT ON encounters
                                      BEGIN SELECT RAISE(ABORT,'test rollback'); END""")
                    with self.assertRaises(sqlite3.IntegrityError):
                        store.add(rows(2),"TestSelf")
                    self.assertEqual(len(store.tables()["Матчи"]),2)
                self.assertGreaterEqual(len(connections),7)
                for db in connections:
                    with self.assertRaises(sqlite3.ProgrammingError):
                        db.execute("SELECT 1")
            finally:
                for db in connections:
                    db.close()
            # Windows refuses to unlink a database with a live SQLite handle.
            path.unlink()

    def test_four_nicks_including_spaced_digits(self):
        with tempfile.TemporaryDirectory() as d:
            s = tracker.Store(Path(d) / "db.sqlite")
            s.add(rows(1, "killer"), "TestSelf")
            s.add(all_named_killer_rows(), "TestSelf")
            tabs = s.tables()
            self.assertEqual(tabs["Матчи"][1][5:10], ["4K", 4, 0, "4/4", "4/4"])
            self.assertEqual(tabs["Матчи"][2][9], "2/4")
            encounters = [r[1] for r in tabs["Встречи"][1:] if r[8] == 2]
            self.assertEqual(set(encounters), {"TestPeer1", "1 2 3 4", "TestPeer3", "TestPeer4"})
            self.assertEqual(len(encounters), 4)
            self.assertIn("1 2 3 4", {r[0] for r in tabs["Игроки"][1:]})

    def test_migrate_existing_installation(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/"old"
            target=Path(d)/"new"
            source.mkdir()
            history=tracker.Store(source/"data"/"dbd.sqlite")
            history.add(all_named_killer_rows(), "TestSelf")
            key=source/"mock-key.json"
            key.write_text('{"type":"service_account","private_key":"NOT_A_REAL_KEY"}')
            config=source/"config.json"
            tracker.save_config({"my_nickname":"TestSelf","spreadsheet_id":"Example_123","service_account_file":key.name},config)
            before=config.read_bytes()
            overlay=source/"data"/"overlays"/"settings.json"
            overlay.parent.mkdir(parents=True)
            overlay.write_text('{"enabled":true}')
            reference=source/"perk-references.json"
            reference.write_text('{"samples":[]}')
            self.assertEqual(migrate(source,target),(1,True))
            self.assertEqual((target/"data"/"overlays"/"settings.json").read_bytes(),overlay.read_bytes())
            self.assertEqual((target/"perk-references.json").read_bytes(),reference.read_bytes())
            self.assertEqual(config.read_bytes(),before)
            self.assertEqual(tracker.Store(target/"data"/"dbd.sqlite").tables()["Матчи"][1][9],"4/4")
            new_config=tracker.config(target/"config.json")
            self.assertEqual(Path(new_config["service_account_file"]).read_bytes(),key.read_bytes())
            self.assertEqual(new_config["spreadsheet_id"],"Example_123")
            with self.assertRaisesRegex(ValueError,"уже есть"):
                migrate(source,target)


class SheetsTests(unittest.TestCase):
    def test_empty_history_never_syncs(self):
        with tempfile.TemporaryDirectory() as d:
            s=tracker.Store(Path(d)/"db.sqlite")
            self.assertIn("пуста",tracker.sync_google(s,{"spreadsheet_id":"TestSheet"}))
    def test_remote_guard_and_atomic_formatting(self):
        with tempfile.TemporaryDirectory() as d:
            s=tracker.Store(Path(d)/"db.sqlite");s.add(all_named_killer_rows(),"TestSelf")
            calls=[]
            meta={"sheets":[{"properties":{"sheetId":1,"title":"DBD_Матчи","index":3,"gridProperties":{"rowCount":1000,"columnCount":10}}}]}
            dates=s.tables()["Матчи"][1]
            # A native Sheets date serial must be accepted, but unrelated data must not.
            remote={"values":[["Матч","Дата"],[1,tracker.sheet_date(dates[1])]]}
            alternate_remote=None
            class Response:
                def __init__(self,value):self.value=value
                def raise_for_status(self):pass
                def json(self):return self.value
            class Cred:
                @classmethod
                def from_service_account_file(cls,*a,**kw):return object()
            class Session:
                def __init__(self,*a):pass
                def request(self,method,url,**kwargs):
                    calls.append((method,url,kwargs))
                    if "/values/" in url:
                        from urllib.parse import unquote
                        return Response(alternate_remote if alternate_remote is not None and "(убийца)" in unquote(url) else remote)
                    return Response(meta if method=="GET" else {})
            mods={name:types.ModuleType(name) for name in ["google","google.oauth2","google.oauth2.service_account","google.auth","google.auth.transport","google.auth.transport.requests"]}
            mods["google.oauth2.service_account"].Credentials=Cred
            mods["google.auth.transport.requests"].AuthorizedSession=Session
            cfg={"spreadsheet_id":"TestSheet","service_account_file":"fixture.json"}
            with patch.dict(sys.modules,mods):
                self.assertIn("обновлена",tracker.sync_google(s,cfg))
                self.assertEqual([x[0] for x in calls],["GET","GET","POST"])
                updates = [q["updateCells"] for q in calls[-1][2]["json"]["requests"]
                           if "updateCells" in q and q["updateCells"]["range"]["sheetId"] == 1]
                self.assertEqual(len(updates), 1)
                self.assertEqual(updates[0]["range"]["endColumnIndex"], 15)
                self.assertEqual(updates[0]["rows"][0]["values"][9]["userEnteredValue"]["stringValue"], "Ники других игроков")
                self.assertEqual(updates[0]["rows"][1]["values"][9]["userEnteredValue"]["stringValue"], "4/4")
                requests=calls[-1][2]["json"]["requests"]
                created={q["addSheet"]["properties"]["title"]:q["addSheet"]["properties"] for q in requests if "addSheet" in q}
                killer_id=created["DBD_Матчи (убийца)"]["sheetId"]
                survivor_id=created["DBD_Матчи (выживший)"]["sheetId"]
                self.assertNotEqual(killer_id,survivor_id)
                self.assertTrue(any(q.get("updateSheetProperties",{}).get("properties",{}).get("hidden") is True for q in requests))
                values={q["updateCells"]["range"]["sheetId"]:q["updateCells"]["rows"] for q in requests if "updateCells" in q}
                self.assertEqual(len(values[killer_id]),2)
                self.assertEqual(values[killer_id][1]["values"][0]["userEnteredValue"]["numberValue"],1)
                self.assertEqual(len(values[survivor_id]),1)
                self.assertIsInstance(values[killer_id][1]["values"][1]["userEnteredValue"]["numberValue"],float)
                remote["values"].append([99,tracker.sheet_date(dates[1])])
                calls.clear()
                with self.assertRaisesRegex(ValueError,"отсутствующие"):tracker.sync_google(s,cfg)
                self.assertEqual([x[0] for x in calls],["GET","GET"])
                # A foreign match on either split sheet cannot be overwritten.
                remote["values"].pop()
                meta["sheets"].append({"properties":{"sheetId":2,"title":"DBD_Матчи (убийца)","gridProperties":{"rowCount":1000,"columnCount":15}}})
                alternate_remote={"values":[["Матч","Дата"],[99,tracker.sheet_date(dates[1])]]}
                calls.clear()
                with self.assertRaisesRegex(ValueError,"отсутствующие"):tracker.sync_google(s,cfg)
                self.assertEqual([x[0] for x in calls],["GET","GET","GET"])
                # An explicitly deleted local ID is recognized only with its
                # original date; unknown records still block remote writes.
                alternate_remote=None
                s.add(rows(10,"killer"),"TestSelf")
                s.delete_match(1)
                calls.clear()
                self.assertIn("обновлена",tracker.sync_google(s,cfg))
                self.assertEqual(calls[-1][0],"POST")
                remote["values"][1][1]+=1
                calls.clear()
                with self.assertRaisesRegex(ValueError,"отсутствующие"):tracker.sync_google(s,cfg)
                self.assertTrue(all(x[0]=="GET" for x in calls))

if __name__=="__main__":
    unittest.main()
