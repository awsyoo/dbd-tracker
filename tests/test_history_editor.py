from contextlib import closing
from dataclasses import replace
from pathlib import Path
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import tracker
from localization import translate


class HistoryEditorTests(unittest.TestCase):
    def test_edit_existing_and_prevent_recapture_overwriting_manual_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            store=tracker.Store(Path(directory)/"db.sqlite")
            original=tracker.demo_match("TestUser")
            self.assertTrue(store.add(original,"TestUser"))
            before,rows=store.load_match(1,"TestUser")
            self.assertEqual([r.slot for r in rows],[1,2,3,4,5])
            self.assertEqual(rows[2].nickname,"") # hidden name never restored
            self.assertEqual(rows[2].status,"anonymous")
            rows[0]=replace(rows[0],character="Alucard",score=28000,outcome="dead",perks=("Kindred","Lithe","Adrenaline","Hyperfocus"))
            rows[1]=replace(rows[1],nickname="CorrectedScout",outcome="escaped",perks=("Bond","Lithe","Kindred","Resilience"))
            rows[3]=replace(rows[3],character="NEA KARLSSON",nickname="Recovered",status="player",score=15000,outcome="escaped")
            store.edit_match(1,rows,"TestUser")
            after,loaded=store.load_match(1,"TestUser")
            self.assertEqual(after.date,before.date)
            self.assertEqual(after.character,"TREVOR BELMONT")
            self.assertEqual(after.score,28000)
            self.assertEqual(after.my_outcome,"dead")
            self.assertEqual((after.dead,after.escaped,after.known),(2,2,4))
            self.assertEqual(loaded[1].nickname,"CorrectedScout")
            self.assertEqual(loaded[0].perks[0],"Kindred")
            self.assertEqual([m.id for m in store.list_matches("survivor","алуКард")],[1])
            self.assertEqual([m.id for m in store.list_matches(query="correctedscout")],[1])
            self.assertEqual(store.list_matches("killer"),[])
            self.assertFalse(store.add(original,"TestUser"))
            self.assertFalse(store.add(rows,"TestUser"))
            self.assertEqual(len(store.list_matches()),1)
            self.assertEqual(store.load_match(1,"TestUser")[1][1].nickname,"CorrectedScout")
            names=[r[0] for r in store.tables()["Игроки"][1:]]
            self.assertIn("CorrectedScout",names)
            self.assertNotIn("DemoScout",names)
            self.assertIn("Recovered",names)
            store.export(Path(directory)/"csv","ru")
            self.assertIn("Тревор Бельмонт",(Path(directory)/"csv"/"Матчи.csv").read_text(encoding="utf-8-sig"))

    def test_delete_all_dependents_and_never_reuse_id(self):
        with tempfile.TemporaryDirectory() as directory:
            store=tracker.Store(Path(directory)/"db.sqlite")
            first=tracker.demo_match("TestUser")
            second=[replace(r,score=1000+r.slot) for r in first]
            third=[replace(r,score=2000+r.slot) for r in first]
            store.add(first,"TestUser");store.add(second,"TestUser")
            before=store.list_matches()[0].date
            store.delete_match(2)
            self.assertEqual([m.id for m in store.list_matches()],[1])
            self.assertEqual(store.deleted_match_dates(),{"2":tracker.local_datetime(before)})
            self.assertTrue(store.add(third,"TestUser"))
            self.assertEqual([m.id for m in store.list_matches()],[3,1])
            with closing(sqlite3.connect(store.path)) as db, db:
                for tab in ("encounters","match_capture_aliases"):
                    self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {tab} WHERE match_id=2").fetchone()[0],0)
            store.delete_match(1);store.delete_match(3)
            self.assertEqual(store.list_matches(),[])
            self.assertEqual(len(store.tables()["Игроки"]),1)
            self.assertTrue(store.add(first,"TestUser"))
            self.assertEqual([m.id for m in store.list_matches()],[4])

    def test_atomic_edit_and_delete_on_error(self):
        with tempfile.TemporaryDirectory() as directory:
            store=tracker.Store(Path(directory)/"db.sqlite");store.add(tracker.demo_match("TestUser"),"TestUser")
            before,rows=store.load_match(1,"TestUser")
            rows[1]=replace(rows[1],nickname="Changed")
            with closing(sqlite3.connect(store.path)) as db, db:
                db.execute("CREATE TRIGGER reject_insert BEFORE INSERT ON encounters BEGIN SELECT RAISE(ABORT,'fixture'); END")
            with self.assertRaises(sqlite3.IntegrityError):store.edit_match(1,rows,"TestUser")
            self.assertEqual(store.load_match(1,"TestUser")[1][1].nickname,"DemoScout")
            with closing(sqlite3.connect(store.path)) as db, db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM match_capture_aliases").fetchone()[0],0)
                db.execute("CREATE TRIGGER reject_delete BEFORE DELETE ON matches BEGIN SELECT RAISE(ABORT,'fixture'); END")
            with self.assertRaises(sqlite3.IntegrityError):store.delete_match(1)
            self.assertEqual(len(store.list_matches()),1)
            self.assertEqual(store.deleted_match_dates(),{})
            self.assertEqual(len(store.load_match(1,"TestUser")[1]),5)

    def test_legacy_missing_rows_preserve_aggregate_on_unrelated_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            store=tracker.Store(Path(directory)/"db.sqlite");store.add(tracker.demo_match("TestUser"),"TestUser")
            with closing(sqlite3.connect(store.path)) as db, db:
                db.execute("DELETE FROM encounters WHERE slot IN (2,3)")
                db.execute("UPDATE matches SET my_slot=0,outcome_count=4,dead_count=2,escape_count=2,left_count=0")
            before,rows=store.load_match(1,"TestUser")
            self.assertEqual(len(rows),5)
            self.assertEqual(rows[0].status,"self")
            rows[4]=replace(rows[4],nickname="OtherKiller")
            store.edit_match(1,rows,"TestUser")
            after,_=store.load_match(1,"TestUser")
            self.assertEqual((after.known,after.dead,after.escaped),(4,2,2))

    def test_history_reassign_own_role(self):
        with tempfile.TemporaryDirectory() as directory:
            store=tracker.Store(Path(directory)/"db.sqlite");store.add(tracker.demo_match("TestUser"),"TestUser")
            _,rows=store.load_match(1,"TestUser")
            rows[0]=replace(rows[0],status="player",nickname="OriginalSurvivor")
            rows[4]=replace(rows[4],status="self",nickname="TestUser")
            store.edit_match(1,rows,"TestUser")
            m,loaded=store.load_match(1,"TestUser")
            self.assertEqual(m.role,"killer")
            self.assertEqual(loaded[4].status,"self")
            self.assertEqual(store.list_matches("survivor"),[])
            self.assertEqual(len(store.tables()["Матчи (убийца)"]),2)

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires a desktop display")
    def test_history_window_edit_and_delete(self):
        import tkinter as tk
        from tkinter import ttk, messagebox
        with tempfile.TemporaryDirectory() as directory:
            home=Path(directory);store=tracker.Store(home/"db.sqlite");store.add(tracker.demo_match("TestUser"),"TestUser")
            def walk(w):
                for child in w.winfo_children():
                    yield child
                    yield from walk(child)
            cfg={**tracker.DEFAULT_CONFIG,"my_nickname":"TestUser","language":"ru"}
            def driver(root,open_demo,edit_settings):
                exceptions=[]
                root.report_callback_exception=lambda *exc:exceptions.append(exc)
                root.update()
                next(w for w in walk(root) if isinstance(w,ttk.Button) and w.cget("text")=="История матчей").invoke()
                root.update()
                history=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
                tree=next(w for w in walk(history) if isinstance(w,ttk.Treeview))
                self.assertEqual(tree.get_children(),("1",))
                tree.selection_set("1");root.update()
                next(w for w in walk(history) if isinstance(w,ttk.Button) and w.cget("text")=="Открыть и изменить").invoke()
                root.update()
                edit=next(w for w in history.winfo_children() if isinstance(w,tk.Toplevel))
                entry=next(w for w in walk(edit) if type(w) is tk.Entry and w.get()=="DemoScout")
                entry.delete(0,"end");entry.insert(0,"Fixed")
                next(w for w in walk(edit) if isinstance(w,ttk.Button) and w.cget("text")=="Сохранить (Ctrl+Enter)").invoke()
                root.update()
                self.assertEqual(store.load_match(1,"TestUser")[1][1].nickname,"Fixed")
                tree.selection_set("1");root.update()
                next(w for w in walk(history) if isinstance(w,ttk.Button) and w.cget("text")=="Удалить матч").invoke()
                root.update()
                self.assertFalse(tree.get_children())
                self.assertEqual(store.list_matches(),[])
                next(w for w in walk(history) if isinstance(w,ttk.Button) and w.cget("text")=="Закрыть").invoke()
                root.update()
                self.assertFalse(exceptions,exceptions)
            with patch.object(tracker,"APP_HOME",home),patch.object(tracker,"DATA",home/"csv"),patch.object(tracker,"sync_google") as sync,patch.object(messagebox,"askyesno",return_value=True):
                tracker.run_gui(cfg,store,preview_driver=driver)
                sync.assert_not_called()


if __name__=="__main__":
    unittest.main()
