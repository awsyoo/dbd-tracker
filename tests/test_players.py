from dataclasses import replace
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

from dbd_tracker import tracker
from dbd_tracker.localization import translate
from dbd_tracker.player_directory import build_players, filter_players, encounter_outcome, profile_stats, player_timeline, co_players


def encounter(mid,nick,relation="ally",status="player",slot=1,date="2026-12-24T12:00:00+05:00",role="survivor"):
    return tracker.Encounter(date,nick,"LARA CROFT",role,relation,"survivor","STEVE HARRINGTON",1000,mid,"escaped",status,slot)


class PlayersTests(unittest.TestCase):
    def test_group_distinct_matches_and_preserve_names_and_seats(self):
        entries=[
            encounter(1,"Démo"),
            encounter(2,"DE\u0301MO","opponent",date="2026-12-25T12:00:00+05:00"),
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
        self.assertEqual(len(p.encounters),2)
        self.assertFalse(p.ambiguous)
        self.assertEqual(p.first,entries[0].date)
        self.assertEqual(p.last,entries[1].date)
        self.assertEqual(len(players),2)
        self.assertEqual(filter_players(players,"dé",repeats=True),[p])
        self.assertEqual(filter_players(players,relation="opponent"),[p])
        self.assertIn(p,filter_players(players,relation="ally"))
        self.assertEqual(filter_players(players,relation="both"),[p])
        self.assertEqual(filter_players(players,sort="matches",descending=False)[0].nick,"Other")
        self.assertEqual(filter_players(players)[0],p)

    def test_duplicate_nickname_seats_are_separate_until_labeled(self):
        a=encounter(1,"Same")
        b=encounter(2,"SAME",slot=1)
        c=encounter(2,"same",slot=2)
        players=build_players([a,b,c])
        self.assertEqual(len(players),3)
        self.assertEqual(len({p.key for p in players}),3)
        self.assertTrue(all(p.ambiguous and p.matches==1 for p in players))
        labeled=build_players([replace(a,identity="Account A"),replace(b,identity="account a"),replace(c,identity="Account B")])
        self.assertEqual(sorted(p.matches for p in labeled),[1,2])
        self.assertEqual(len(co_players(next(p for p in labeled if p.matches==2),labeled)),1)
        conflicting=build_players([replace(b,identity="A"),replace(c,identity="A")])
        self.assertEqual(len(conflicting),2)
        self.assertTrue(all(not p.identity for p in conflicting))

    def test_loadouts_complete_builds_and_timeline_attribution(self):
        e=replace(encounter(1,"A"),perks_json='["Bond","Lithe","",""]')
        e2=replace(encounter(2,"A"),perks_json='["Lithe","","Bond",""]')
        e3=replace(encounter(3,"A"),perks_json='["Bond",null,null,null]')
        p=build_players([e,e2,e3])[0]
        stats=profile_stats(p,{},tracker.decode_perks)
        self.assertEqual(stats["complete_builds"]["survivor"],2)
        self.assertEqual(stats["builds"]["survivor",("","","Bond","Lithe")],2)
        self.assertEqual(stats["perks"]["survivor","Bond"],3)
        self.assertEqual(stats["known_perks"]["survivor"],3)
        events=[
            dict(type="chase_interval",participant_id=0,duration_ms=7000,payload={"complete":True}),
            dict(type="repair_interval",participant_id=0,duration_ms=5000,payload={"complete":False}),
            dict(type="injured",participant_id=0,payload={"initial":True}),
            dict(type="hooked",participant_id=0,payload={}),
            dict(type="hooked",participant_id=1,payload={}),
            dict(type="generator",participant_id=None,payload={"count":1}),
        ]
        data={1:dict(participants={"0":{"slot":1,"nickname":"A"}},partial=True,events=events),
              2:dict(participants={"0":{"slot":1,"nickname":"Wrong"}},partial=False,events=events),
              3:dict(participants={"0":{"slot":1,"nickname":"A"}},partial=False,events=events)}
        result=player_timeline(p,data.get,{(3,1)})
        self.assertEqual(result["observed"],1)
        self.assertEqual(result["partial"],1)
        self.assertEqual(result["durations"],{"chase_interval":7000})
        self.assertEqual(result["counts"],{"hooked":1})
        events.append(dict(type="bot_present",participant_id=0,timestamp_ms=8000,payload={}))
        events.append(dict(type="hooked",participant_id=0,timestamp_ms=9000,payload={}))
        result=player_timeline(p,data.get,{(3,1)})
        self.assertEqual(result["counts"],{"hooked":1,"bot_present":1})

    def test_identity_and_twitch_metadata_survive_safe_edits(self):
        with tempfile.TemporaryDirectory() as d:
            store=tracker.Store(Path(d)/"db.sqlite")
            rows=tracker.demo_match("TestUser")
            store.add(rows,"TestUser")
            entry=next(e for e in store.player_history()[0] if e.nick=="DemoScout")
            store.set_player_identity(entry.match_id,entry.slot,entry.nick,"Account A")
            self.assertIsNone(store.encounter_counts(["DemoScout"])["DemoScout"])
            store.remember_twitch({"DemoScout":("demoscout",123),"UnknownVisitor":("unknownvisitor",123)})
            self.assertEqual(store.player_twitch("DemoScout"),[("demoscout",123.0)])
            self.assertFalse(store.player_twitch("UnknownVisitor"))
            _,edited=store.load_match(entry.match_id,"TestUser")
            edited[entry.slot-1]=replace(edited[entry.slot-1],score=30000)
            store.edit_match(entry.match_id,edited,"TestUser")
            self.assertEqual(next(e.identity for e in store.player_history()[0] if e.nick=="DemoScout"),"Account A")
            edited[entry.slot-1]=replace(edited[entry.slot-1],nickname="Renamed")
            store.edit_match(entry.match_id,edited,"TestUser")
            self.assertEqual(next(e.identity for e in store.player_history()[0] if e.nick=="Renamed"),"")
            self.assertFalse(store.player_twitch("DemoScout"))

    def test_streamer_candidates_only_from_active_lookup(self):
        from dbd_tracker.lobby_streamers import StreamerController
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as d:
            saved=Mock()
            controller=StreamerController(Mock(),d,lambda:None,lambda:False,{},lambda:"",remember_twitch=saved)
            controller.members.update(["one","two"],["one","two"])
            batch=controller.members.pending(["one","two"])
            controller.members.started(batch)
            controller.remember_lookup(batch,{"one":("offline","one"),"two":("ambiguous","")})
            self.assertEqual(set(controller.recent_candidates()),{"one"})
            self.assertEqual(set(saved.call_args.args[0]),{"one"})
            saved.reset_mock()
            controller.members.reset()
            controller.remember_lookup(batch,{"one":("live","one")})
            saved.assert_not_called()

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
                    next(w for w in walk(widget) if isinstance(w,ttk.Button) and w.winfo_ismapped() and w.cget("text")==L(name)).invoke()
                def driver(root,open_demo,edit_settings):
                    errors=[];root.report_callback_exception=lambda *exc:errors.append(exc)
                    root.update();click(root,"Игроки");root.update()
                    win=root._workspace.pages["players"]
                    directory,profile=[w for w in walk(win) if isinstance(w,ttk.Treeview)]
                    selected=next(i for i in directory.get_children() if directory.item(i,"values")[0]=="DemoScout")
                    self.assertEqual(int(directory.item(selected,"values")[1]),2)
                    # The directory controls must remain reachable even on compact displays.
                    original_geometry=root.geometry()
                    width,height=root.minsize()
                    root.geometry(f"{width}x{height}");root.update()
                    directory.selection_set(selected);root.update();click(win,"Открыть профиль");root.update()
                    root.geometry(original_geometry);root.update()
                    self.assertEqual(len(profile.get_children()),2)
                    self.assertTrue(any(w.cget("textvariable") and str(root.getvar(w.cget("textvariable")))==tracker.perk_display_name("Windows of Opportunity",language) for w in walk(win) if isinstance(w,ttk.Label)))
                    click(win,"Открыть матч");root.update()
                    editor=next(w for w in win.winfo_children() if isinstance(w,tk.Toplevel))
                    click(editor,"Отмена");root.update()
                    click(win,"Граф знакомств" if language=="ru" else "Encounter graph");root.update()
                    self.assertTrue(any(isinstance(w,tk.Canvas) and w.winfo_ismapped() for w in walk(win)))
                    click(win,"Открыть полный граф" if language=="ru" else "Open full graph");root.update()
                    self.assertEqual(root._workspace.active,"graph")
                    import time
                    graph=root._workspace.pages["graph"]
                    deadline=time.monotonic()+4
                    while graph.graph_state["loading"] and time.monotonic()<deadline:
                        root.update();time.sleep(.02)
                    self.assertEqual(graph.graph_state["node"],"demoscout")
                    click(graph,"Карточка игрока" if language=="ru" else "Player card");root.update()
                    self.assertEqual(root._workspace.active,"players")
                    click(win,"Матчи" if language=="ru" else "Matches");root.update()
                    click(win,"В историю матчей" if language=="ru" else "Go to match history");root.update()
                    history=root._workspace.pages["history"]
                    history_tree=next(w for w in walk(history) if isinstance(w,ttk.Treeview))
                    history_tree.selection_set("2");root.update()
                    menu_button=next(w for w in walk(history) if isinstance(w,ttk.Menubutton))
                    menu=history.nametowidget(str(menu_button.cget("menu")))
                    menu.tk.call(menu.cget("postcommand"))
                    index=next(i for i in range(menu.index("end")+1) if "DemoScout" in menu.entrycget(i,"label"))
                    menu.invoke(index);root.update()
                    self.assertEqual(root._workspace.active,"players")
                    click(win,"Назад к игрокам");root.update()
                    click(root,"История матчей");root.update()
                    history_tree.selection_set("2");root.update()
                    click(history,"Удалить матч");root.update()
                    self.assertEqual(int(next(directory.item(i,"values")[1] for i in directory.get_children() if directory.item(i,"values")[0]=="DemoScout")),1)
                    root._workspace.nav["players"][0].invoke();root.update()
                    self.assertFalse(errors,errors)
                with patch.object(tracker,"APP_HOME",home),patch.object(tracker,"DATA",home/"csv"),patch.object(tracker,"sync_google") as sync,patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"showerror") as error:
                    tracker.run_gui(cfg,store,preview_driver=driver)
                    sync.assert_not_called();error.assert_not_called()


if __name__=="__main__":
    unittest.main()
