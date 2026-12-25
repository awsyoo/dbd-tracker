from dataclasses import replace
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import tracker
from localization import translate
from player_directory import build_players, filter_players, encounter_outcome


def encounter(mid,nick,relation="ally",status="player",slot=1,date="2026-12-24T12:00:00+05:00",role="survivor"):
    return tracker.Encounter(date,nick,"LARA CROFT",role,relation,"survivor","STEVE HARRINGTON",1000,mid,"escaped",status,slot)


class PlayersTests(unittest.TestCase):
    def test_group_distinct_matches_and_preserve_names_and_seats(self):
        entries=[
            encounter(1,"Démo"),
            encounter(2,"DE\u0301MO","opponent",date="2026-12-25T12:00:00+05:00"),
            encounter(2,"démo","opponent",slot=2),
            encounter(1,"Hidden",status="anonymous"),
            encounter(1,"Skip",status="skip"),
            encounter(1,"Bot",status="bot"),
            encounter(1," "),
            encounter(2,"Other"),
        ]
        players=build_players(entries)
        p=next(p for p in players if p.key=="démo")
        self.assertEqual(p.nick,"DE\u0301MO")
        self.assertEqual((p.matches,p.ally_matches,p.opponent_matches,p.relation),(2,1,1,"both"))
        self.assertEqual(len(p.encounters),3)
        self.assertTrue(p.ambiguous)
        self.assertEqual(p.first,entries[0].date)
        self.assertEqual(p.last,entries[1].date)
        self.assertEqual(len(players),2)
        self.assertEqual(filter_players(players,"dé",repeats=True),[p])
        self.assertEqual(filter_players(players,relation="opponent"),[p])
        self.assertIn(p,filter_players(players,relation="ally"))
        self.assertEqual(filter_players(players,relation="both"),[p])
        self.assertEqual(filter_players(players,sort="matches",descending=False)[0].nick,"Other")
        self.assertEqual(filter_players(players)[0],p)

    def test_unknown_dates_outcomes_and_relations(self):
        p=build_players([encounter(1,"?",relation="unknown",date="bad")])[0]
        self.assertEqual((p.first,p.last,p.relation),("","","unknown"))
        self.assertEqual(filter_players([p],relation="unknown"),[p])
        k=encounter(1,"Killer",role="killer")
        m=tracker.MatchData(1,k.date,"survivor","STEVE HARRINGTON",100,"escaped",3,1,0,4)
        self.assertEqual(encounter_outcome(k,m),"3K")
        self.assertEqual(encounter_outcome(k,replace(m,known=2)),"partial")
        self.assertEqual(encounter_outcome(k,None),"unknown")

    def test_store_recalculates_after_edit_and_deletion(self):
        with tempfile.TemporaryDirectory() as d:
            store=tracker.Store(Path(d)/"db.sqlite")
            original=tracker.demo_match("TestUser")
            self.assertTrue(store.add(original,"TestUser"))
            second=[replace(r,score=12000+r.slot) for r in original]
            second[0]=replace(second[0],status="player",nickname="Another")
            second[4]=replace(second[4],status="self",nickname="TestUser")
            self.assertTrue(store.add(second,"TestUser"))
            entries,matches=store.player_history()
            self.assertEqual(len(matches),2)
            p=next(p for p in build_players(entries) if p.nick=="DemoScout")
            self.assertEqual((p.matches,p.ally_matches,p.opponent_matches,p.relation),(2,1,1,"both"))
            self.assertIn("Windows of Opportunity",tracker.decode_perks(p.encounters[0].perks_json,"survivor"))
            _,rows=store.load_match(2,"TestUser")
            rows[1]=replace(rows[1],nickname="Corrected")
            store.edit_match(2,rows,"TestUser")
            names={p.nick:p.matches for p in build_players(store.player_history()[0])}
            self.assertEqual(names["DemoScout"],1)
            self.assertEqual(names["Corrected"],1)
            store.delete_match(1)
            self.assertNotIn("DemoScout",{p.nick for p in build_players(store.player_history()[0])})

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires a desktop display")
    def test_native_players_profile_edit_and_refresh(self):
        import tkinter as tk
        from tkinter import ttk,messagebox
        for language in ("ru","en"):
            with self.subTest(language=language),tempfile.TemporaryDirectory() as d:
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
                    root.update();click(root,"Игроки");root.update()
                    win=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
                    directory,profile=[w for w in walk(win) if isinstance(w,ttk.Treeview)]
                    selected=next(i for i in directory.get_children() if directory.item(i,"values")[0]=="DemoScout")
                    self.assertEqual(int(directory.item(selected,"values")[1]),2)
                    directory.selection_set(selected);root.update();click(win,"Открыть профиль");root.update()
                    self.assertEqual(len(profile.get_children()),2)
                    self.assertTrue(any(w.cget("textvariable") and str(root.getvar(w.cget("textvariable")))==tracker.perk_display_name("Windows of Opportunity",language) for w in walk(win) if isinstance(w,ttk.Label)))
                    click(win,"Открыть матч");root.update()
                    editor=next(w for w in win.winfo_children() if isinstance(w,tk.Toplevel))
                    click(editor,"Отмена");root.update()
                    click(win,"Назад к игрокам");root.update()
                    click(root,"История матчей");root.update()
                    history=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel) and w is not win)
                    history_tree=next(w for w in walk(history) if isinstance(w,ttk.Treeview))
                    history_tree.selection_set("2");root.update()
                    click(history,"Удалить матч");root.update()
                    self.assertEqual(int(next(directory.item(i,"values")[1] for i in directory.get_children() if directory.item(i,"values")[0]=="DemoScout")),1)
                    click(history,"Закрыть");root.update()
                    self.assertFalse(errors,errors)
                with patch.object(tracker,"APP_HOME",home),patch.object(tracker,"DATA",home/"csv"),patch.object(tracker,"sync_google") as sync,patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"showerror") as error:
                    tracker.run_gui(cfg,store,preview_driver=driver)
                    sync.assert_not_called();error.assert_not_called()


if __name__=="__main__":
    unittest.main()
