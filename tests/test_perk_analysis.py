from contextlib import closing
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sqlite3
import sys
import time
import unittest
from unittest.mock import patch

import tracker
from localization import translate
from perk_analysis import Observation, build_analysis, sort_usage

NOW=datetime.fromisoformat("2026-12-25T12:00:00+05:00")
RECENT="2026-12-24T12:00:00+05:00"


def obs(mid,perks,result=None,role="survivor",relation="self",date=RECENT):
    return Observation(mid,date,role,relation,perks,result)


class PerkAnalysisTests(unittest.TestCase):
    def test_complete_denominator_partial_positives_and_empty_slots(self):
        a=build_analysis([
            obs(1,("Bond","Lithe","",""),1),
            obs(2,("Lithe","","Bond",""),0),
            obs(3,("Bond",None,"Resilience",""),1),
            obs(4,("", "", "", ""),None),
            obs(5,(),0),
            obs(6,(None,None,None,None),None),
        ],now=NOW)
        self.assertEqual((a.matches,a.total,a.recorded,a.complete,a.known),(6,6,5,3,4))
        self.assertEqual(a.baseline,.5)
        p={r.perks[0]:r for r in a.perks}
        self.assertEqual((p["Bond"].confirmed,p["Bond"].complete_picks,p["Bond"].pick_rate,p["Bond"].known),(3,2,2/3,3))
        self.assertEqual(p["Bond"].result_rate,2/3)
        self.assertEqual(p["Resilience"].confirmed,1)
        self.assertEqual(p["Resilience"].pick_rate,0)
        self.assertEqual(len(a.builds),2)
        self.assertEqual(a.builds[0].perks,("Bond","Lithe","",""))
        self.assertEqual(a.builds[0].confirmed,2)
        self.assertEqual(a.builds[0].result_rate,.5)
        self.assertEqual(a.builds[1].perks,("","","",""))
        self.assertIsNone(a.builds[1].result_rate)

    def test_period_role_source_and_unique_match_count(self):
        data=[
            obs(1,("A","","",""),1,relation="ally"),
            obs(1,("A","","",""),0,relation="ally"),
            obs(1,("A","","",""),1,relation="self"),
            obs(2,("A","","",""),0,relation="opponent",date="2026-11-01T12:00:00+05:00"),
            obs(3,("B","","",""),.75,role="killer",relation="opponent"),
            obs(4,("A","","",""),None,relation="unknown",date="bad-date"),
        ]
        a=build_analysis(data,source="others",days=7,now=NOW)
        self.assertEqual((a.total,a.matches,a.perks[0].confirmed),(2,1,2))
        self.assertEqual(a.perks[0].result_rate,.5)
        self.assertEqual(build_analysis(data,source="all",now=NOW).total,5)
        self.assertEqual(build_analysis(data,source="opponent",role="killer",now=NOW).perks[0].result_rate,.75)
        self.assertEqual(build_analysis(data,source="unknown",now=NOW).total,1)
        self.assertEqual(build_analysis(data,source="self",days=30,now=NOW).total,1)

    def test_no_complete_builds_and_unknown_sort_last(self):
        a=build_analysis([obs(1,("A",None,None,None),None),obs(2,("B",None,None,None),0)],now=NOW)
        self.assertEqual(a.complete,0)
        self.assertFalse(a.builds)
        self.assertTrue(all(r.pick_rate is None for r in a.perks))
        for descending in (False,True):
            self.assertEqual(sort_usage(a.perks,"result",descending)[-1].perks,("A",))
        self.assertIsNone(build_analysis([],now=NOW).baseline)

    def test_store_anonymous_aliases_and_edits(self):
        with TemporaryDirectory() as d:
            store=tracker.Store(Path(d)/"db.sqlite")
            rows=tracker.demo_match("TestUser")
            self.assertTrue(store.add(rows,"TestUser"))
            data=store.perk_observations()
            self.assertEqual(len(data),5)
            self.assertEqual(build_analysis(data,source="others").total,3)
            a=build_analysis(data,source="ally")
            self.assertEqual(a.complete,1)  # anonymous participant's completed build
            self.assertIn("Sprint Burst",{r.perks[0] for r in a.perks})
            self.assertIn("Unbreakable",{r.perks[0] for r in a.perks}) # skipped nickname still contributes
            self.assertEqual(build_analysis(data,role="killer",source="opponent").known,0)
            _,loaded=store.load_match(1,"TestUser")
            loaded[0]=replace(loaded[0],perks=("Decisive Strike","Lithe","Adrenaline",""),outcome="dead")
            store.edit_match(1,loaded,"TestUser")
            a=build_analysis(store.perk_observations())
            canonical=tracker.canonical_perk("Will to Live","survivor")
            self.assertIn(canonical,{r.perks[0] for r in a.perks})
            self.assertNotIn("Bond",{r.perks[0] for r in a.perks})
            self.assertEqual(a.baseline,0)
            store.delete_match(1)
            self.assertEqual(build_analysis(store.perk_observations()).total,0)

    def test_killer_complete_results_and_legacy_absent_builds(self):
        with TemporaryDirectory() as d:
            store=tracker.Store(Path(d)/"db.sqlite")
            rows=tracker.demo_match("TestUser")
            rows=[replace(r,outcome="dead") if r.role=="survivor" else r for r in rows]
            store.add(rows,"TestUser")
            with closing(sqlite3.connect(store.path)) as db, db:
                db.execute("UPDATE encounters SET perks='[]' WHERE slot=2")
                db.execute("DELETE FROM encounters WHERE slot=3")
            data=store.perk_observations()
            a=build_analysis(data,source="ally")
            self.assertEqual(a.total,3)
            self.assertEqual(a.recorded,1) # legacy missing seat and explicitly absent build
            k=build_analysis(data,role="killer",source="opponent")
            self.assertEqual(k.baseline,1)
            self.assertTrue(all(r.result_rate==1 for r in k.perks))

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires a desktop display")
    def test_native_perk_filters_search_tabs_and_history_refresh(self):
        import tkinter as tk
        from tkinter import ttk,messagebox
        for language in ("ru","en"):
            with self.subTest(language=language),TemporaryDirectory() as d:
                home=Path(d);store=tracker.Store(home/"db.sqlite")
                rows=tracker.demo_match("TestUser")
                store.add(rows,"TestUser")
                store.add([replace(r,score=1000+r.slot) for r in rows],"TestUser")
                cfg={**tracker.DEFAULT_CONFIG,"my_nickname":"TestUser","language":language}
                L=lambda t:translate(language,t)
                def walk(widget):
                    for child in widget.winfo_children():
                        yield child
                        yield from walk(child)
                def click(widget,name):
                    next(w for w in walk(widget) if isinstance(w,ttk.Button) and w.cget("text")==L(name)).invoke()
                def driver(root,open_demo,edit_settings):
                    errors=[];root.report_callback_exception=lambda *exc:errors.append(exc)
                    root.update();click(root,"Перки и билды");root.update()
                    win=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
                    tree=next(w for w in walk(win) if isinstance(w,ttk.Treeview))
                    self.assertEqual(win._perk_analysis.total,2)
                    self.assertEqual(len(tree.get_children()),4)
                    click(win,"Билды");root.update()
                    self.assertEqual(len(tree.get_children()),1)
                    self.assertEqual(int(tree.item(tree.get_children()[0],"values")[1]),2)
                    click(win,"Перки");root.update()
                    combos=[w for w in walk(win) if isinstance(w,ttk.Combobox)]
                    combos[1].set(L("Союзники"));combos[1].event_generate("<<ComboboxSelected>>")
                    root.update()
                    self.assertEqual(win._perk_analysis.total,6)
                    entry=next(w for w in walk(win) if isinstance(w,ttk.Entry) and not isinstance(w,ttk.Combobox))
                    entry.insert(0,"Decisive Strike")
                    time.sleep(.18);root.update()
                    self.assertEqual(len(tree.get_children()),1)
                    self.assertEqual(tree.item(tree.get_children()[0],"values")[0],tracker.perk_display_name(tracker.canonical_perk("Will to Live","survivor"),language))
                    click(win,"Очистить");time.sleep(.18);root.update()
                    combos[0].set(L("Убийца"));combos[0].event_generate("<<ComboboxSelected>>")
                    combos[1].set(L("Противники"));combos[1].event_generate("<<ComboboxSelected>>")
                    root.update()
                    self.assertEqual(win._perk_analysis.total,2)
                    self.assertEqual(win._perk_analysis.complete,0)
                    click(root,"История матчей");root.update()
                    history=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel) and w is not win)
                    htree=next(w for w in walk(history) if isinstance(w,ttk.Treeview))
                    htree.selection_set("2");root.update()
                    click(history,"Удалить матч");root.update()
                    self.assertEqual(win._perk_analysis.total,1)
                    click(history,"Закрыть");root.update()
                    self.assertFalse(errors,errors)
                with patch.object(tracker,"APP_HOME",home),patch.object(tracker,"DATA",home/"csv"),patch.object(tracker,"sync_google") as sync,patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"showerror") as error:
                    tracker.run_gui(cfg,store,preview_driver=driver)
                    sync.assert_not_called();error.assert_not_called()


if __name__=="__main__":
    unittest.main()
