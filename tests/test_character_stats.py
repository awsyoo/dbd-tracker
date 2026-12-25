from dataclasses import replace
from contextlib import closing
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
from character_stats import build_character_stats,sort_characters
from perk_analysis import Observation

NOW=datetime.fromisoformat("2026-12-25T12:00:00+05:00")
DATE="2026-12-24T12:00:00+05:00"


def obs(mid,name,role="survivor",relation="self",result=None,score=-1,date=DATE,perks=("Bond","Lithe","",""),outcome="unknown"):
    return Observation(mid,date,role,relation,perks,result,name,score,outcome)


class CharacterStatsTests(unittest.TestCase):
    def test_pick_denominator_multiple_seats_unknown_and_unplayed(self):
        data=[obs(1,"STEVE HARRINGTON",relation="ally",result=0,score=1000),
              obs(1,"STEVE HARRINGTON",relation="ally",result=1,score=3000),
              obs(2,"STEVE HARRINGTON",relation="opponent",result=1,score=-1),
              obs(1,"",relation="ally"),obs(2,"THE SPIRIT",relation="opponent")]
        a=build_character_stats(data,tracker.CHARACTERS,source="others",now=NOW)
        self.assertEqual((a.matches,a.total,a.known_characters,a.unknown),(2,5,1,2))
        rows={r.name:r for r in a.rows}
        r=rows["STEVE HARRINGTON"]
        self.assertEqual((r.picks,r.matches,r.share,r.known,r.average_score),(3,2,.6,3,2000))
        self.assertAlmostEqual(r.result_rate,2/3)
        self.assertEqual(r.builds("survivor").builds[0].confirmed,3)
        self.assertEqual(rows[""].picks,2)
        self.assertEqual(rows["NEA KARLSSON"].picks,0)
        self.assertIsNone(rows["NEA KARLSSON"].result_rate)
        self.assertNotIn("THE SPIRIT",rows)
        self.assertEqual(sort_characters(a.rows,"picks",True,str)[0].name,"STEVE HARRINGTON")

    def test_role_source_period_and_unknown_results(self):
        a=build_character_stats([
            obs(1,"THE SPIRIT",role="killer",relation="opponent",result=.75),
            obs(2,"THE SPIRIT",role="killer",relation="opponent",result=None,perks=("Rancor",None,"","")),
            obs(3,"THE FIRST",role="killer",relation="self",result=1),
            obs(4,"THE SPIRIT",role="killer",relation="opponent",result=0,date="2026-10-01T12:00:00+05:00"),
        ],tracker.CHARACTERS,role="killer",source="opponent",days=7,now=NOW)
        r=next(r for r in a.rows if r.name=="THE SPIRIT")
        self.assertEqual((a.total,r.known,r.result_rate),(2,1,.75))
        self.assertEqual(r.builds("killer").complete,1)
        self.assertEqual(r.picks,2)
        self.assertEqual(r.last,DATE)
        self.assertEqual(sort_characters(a.rows,"rate",False,str)[0].name,"THE SPIRIT")

    def test_store_aliases_anonymous_and_local_updates(self):
        with TemporaryDirectory() as d:
            store=tracker.Store(Path(d)/"db.sqlite")
            rows=tracker.demo_match("TestUser")
            rows[0]=replace(rows[0],character="Alucard")
            rows[2]=replace(rows[2],character="Alucard",nickname="Alucard",status="anonymous")
            rows[4]=replace(rows[4],character="Henry Creel")
            self.assertTrue(store.add(rows,"TestUser"))
            # Historical raw aliases must also aggregate under the same catalog identity.
            with closing(sqlite3.connect(store.path)) as db, db:
                db.execute("UPDATE matches SET my_character='Алукард'")
                db.execute("UPDATE encounters SET character='Генри Крил' WHERE slot=5")
            data=store.perk_observations()
            a=build_character_stats(data,tracker.CHARACTERS,source="all")
            r=next(r for r in a.rows if r.name=="TREVOR BELMONT")
            self.assertEqual((r.picks,r.matches),(3,1))
            k=build_character_stats(data,tracker.CHARACTERS,role="killer",source="opponent")
            self.assertEqual(next(r for r in k.rows if r.name=="THE FIRST").picks,1)
            _,loaded=store.load_match(1,"TestUser")
            loaded[0]=replace(loaded[0],character="STEVE HARRINGTON")
            store.edit_match(1,loaded,"TestUser")
            a=build_character_stats(store.perk_observations(),tracker.CHARACTERS)
            self.assertEqual(next(r for r in a.rows if r.name=="TREVOR BELMONT").picks,0)
            self.assertEqual(next(r for r in a.rows if r.name=="STEVE HARRINGTON").picks,1)
            store.delete_match(1)
            self.assertEqual(build_character_stats(store.perk_observations(),tracker.CHARACTERS).total,0)

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires a desktop display")
    def test_native_character_profile_alias_search_builds_and_edit(self):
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
                        yield child;yield from walk(child)
                def click(widget,name):
                    next(w for w in walk(widget) if isinstance(w,ttk.Button) and w.cget("text")==L(name)).invoke()
                def driver(root,open_demo,edit_settings):
                    errors=[];root.report_callback_exception=lambda *exc:errors.append(exc)
                    root.update();click(root,"Персонажи");root.update()
                    win=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
                    directory,hist,builds=[w for w in walk(win) if isinstance(w,ttk.Treeview)]
                    self.assertEqual(win._character_summary.total,2)
                    self.assertEqual(len(directory.get_children()),1)
                    entry=next(w for w in walk(win) if isinstance(w,ttk.Entry) and not isinstance(w,ttk.Combobox))
                    entry.insert(0,"Джонатан Байерс");time.sleep(.16);root.update()
                    self.assertEqual(len(directory.get_children()),1)
                    selected=directory.get_children()[0]
                    self.assertEqual(directory.item(selected,"values")[0],tracker.character_display_name("STEVE HARRINGTON",language))
                    directory.selection_set(selected);root.update();click(win,"Открыть профиль");root.update()
                    self.assertEqual(len(hist.get_children()),2)
                    click(win,"Популярные билды");root.update()
                    self.assertEqual(len(builds.get_children()),1)
                    self.assertEqual(int(builds.item(builds.get_children()[0],"values")[1]),2)
                    click(win,"История матчей");root.update();click(win,"Открыть матч");root.update()
                    editor=next(w for w in win.winfo_children() if isinstance(w,tk.Toplevel))
                    click(editor,"Отмена");root.update()
                    click(win,"Назад к персонажам");root.update();click(win,"Очистить");time.sleep(.16);root.update()
                    combos=[w for w in walk(win) if isinstance(w,ttk.Combobox)]
                    combos[0].set(L("Убийца"));combos[0].event_generate("<<ComboboxSelected>>")
                    combos[1].set(L("Противники"));combos[1].event_generate("<<ComboboxSelected>>")
                    root.update()
                    self.assertEqual(win._character_summary.total,2)
                    self.assertEqual(directory.item(directory.get_children()[0],"values")[0],tracker.character_display_name("THE SPIRIT",language))
                    click(root,"История матчей");root.update()
                    history=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel) and w is not win)
                    htree=next(w for w in walk(history) if isinstance(w,ttk.Treeview))
                    htree.selection_set("2");root.update();click(history,"Удалить матч");root.update()
                    self.assertEqual(win._character_summary.total,1)
                    click(history,"Закрыть");root.update()
                    self.assertFalse(errors,errors)
                with patch.object(tracker,"APP_HOME",home),patch.object(tracker,"DATA",home/"csv"),patch.object(tracker,"sync_google") as sync,patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"showerror") as error:
                    tracker.run_gui(cfg,store,preview_driver=driver)
                    sync.assert_not_called();error.assert_not_called()


if __name__=="__main__":
    unittest.main()
