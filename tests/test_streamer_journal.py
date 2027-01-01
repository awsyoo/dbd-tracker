import json
import unittest
import os
import sys
from pathlib import Path
from unittest.mock import Mock, patch
from dbd_tracker.lobby_streamers import Characters, LobbyOCR, Line
from dbd_tracker.streamer_journal import LobbyJournal, Observation, LobbyMembership
from dbd_tracker.twitch_api import candidates

CAT=Characters(json.loads((Path(__file__).resolve().parents[1]/"assets"/"characters.json").read_text(encoding="utf-8")))

def labels(character,nickname,x=.4,y=.42):
    return [Line(character,.97,(x-.04,y,x+.04,y+.01)),
            Line(nickname,.95,(x-.038,y+.014,x+.038,y+.024))]


class PublicLobbyTests(unittest.TestCase):
    def test_gray_killer_emblem_with_visible_killer_name(self):
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.read_control=Mock(side_effect=["READY","THE SPIRIT","BACK"])
        ocr.read_zone=Mock(return_value=labels("DWIGHT FAIRFIELD","Dwight Fairfield",.39,.36)+
             labels("YUI KIMURA","PlayerTTV",.36,.45)+
             labels("RENATO LYRA","25*",.47,.38)+
             labels("TAURIE CAIN","Taurie Cain",.44,.47))
        audit=[]
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=False):
            lobby,players=ocr.scan(None,CAT,"",audit)
        self.assertTrue(lobby)
        self.assertEqual({p.nickname for p in players},{"PlayerTTV","25*"})
        self.assertEqual([p.state for p in audit],["anonymous","candidate","candidate","anonymous"])
        self.assertEqual(candidates("25*"),("25",))
        ocr.read_zone.assert_called_once()

    def test_countdown_without_role_text_uses_visible_distant_labels(self):
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.read_control=Mock(side_effect=["READY","","BACK"])
        ocr.read_zone=Mock(side_effect=[[],labels("DWIGHT FAIRFIELD","PlayerOne",.39,.36)+
                                            labels("YUI KIMURA","PlayerTwo",.36,.45)])
        audit=[]
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=False):
            lobby,players=ocr.scan(None,CAT,"SelfPlayer",audit)
        self.assertTrue(lobby)
        self.assertEqual({p.nickname for p in players},{"PlayerOne","PlayerTwo"})

    def test_slow_lobby_frame_requires_current_visible_names_and_controls(self):
        from PIL import Image,ImageDraw
        from dbd_tracker.lobby_streamers import lobby_labels_unchanged
        image=Image.new("RGB",(1280,720),(25,25,25))
        draw=ImageDraw.Draw(image)
        draw.text((970,655),"READY",fill="white")
        draw.text((65,673),"BACK",fill="white")
        draw.text((500,300),"PlayerTTV",fill="white")
        audit=[Observation("PlayerTTV","YUI KIMURA","candidate",.98,(.38,.41,.47,.44))]
        self.assertTrue(lobby_labels_unchanged(image,image.copy(),audit))
        changed=image.copy()
        ImageDraw.Draw(changed).rectangle((486,295,601,317),fill=(25,25,25))
        self.assertFalse(lobby_labels_unchanged(image,changed,audit))
        changed=image.copy()
        ImageDraw.Draw(changed).rectangle((960,648,1139,684),fill=(25,25,25))
        self.assertFalse(lobby_labels_unchanged(image,changed,audit))

    def test_visual_exit_uses_live_labels_and_ready_not_background(self):
        from PIL import Image,ImageDraw
        from dbd_tracker.lobby_streamers import lobby_visual_evidence
        image=Image.new("RGB",(1280,720),(25,25,25))
        draw=ImageDraw.Draw(image)
        draw.text((970,655),"READY",fill="white")
        draw.text((65,673),"BACK",fill="white")
        draw.text((500,300),"PlayerTTV",fill="white")
        draw.text((620,330),"SecondPlayer",fill="white")
        rows=[Observation("PlayerTTV","YUI KIMURA","candidate",.98,(.38,.41,.47,.44)),
              Observation("SecondPlayer","MEG THOMAS","candidate",.98,(.48,.45,.56,.48))]
        self.assertEqual(lobby_visual_evidence(image,image.copy(),rows),"lobby")
        changed=image.copy()
        ImageDraw.Draw(changed).rectangle((486,290,600,320),fill=(25,25,25))
        self.assertEqual(lobby_visual_evidence(image,changed,rows),"lobby")
        loading=Image.new("RGB",image.size,(12,12,12))
        self.assertEqual(lobby_visual_evidence(image,loading,rows),"departed")
        # Main menu still has Back in the same spot.
        ImageDraw.Draw(loading).text((65,673),"BACK",fill="white")
        self.assertEqual(lobby_visual_evidence(image,loading,rows),"departed")

    def test_red_emblem_does_not_hide_survivor_lobby(self):
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.read_control=Mock(side_effect=["READY","","BACK"])
        ocr.read_zone=Mock(return_value=labels("STEVE HARRINGTON","SelfPlayer",.82,.16)+
                          labels("JAKE PARK","PlayerOne",.42,.17)+
                          labels("JILL VALENTINE","PlayerTwo",.65,.20))
        audit=[]
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=True):
            lobby,players=ocr.scan(None,CAT,"SelfPlayer",audit)
        self.assertTrue(lobby)
        self.assertEqual({p.nickname for p in players},{"PlayerOne","PlayerTwo"})
        self.assertTrue(any(o.state=="self" for o in audit))

    def test_survivor_recovery_retains_anonymous_fourth_slot(self):
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.survivor_pass=1
        ocr.read_control=Mock(side_effect=["READY","","BACK"])
        all_labels=(labels("STEVE HARRINGTON","SelfPlayer",.82,.16)+
                    labels("LARA CROFT","FirstPlayer",.42,.19)+
                    labels("YUI KIMURA","SecondPlayer",.55,.20))
        anonymous=labels("MIKAELA REID","Mikaela Reid",.68,.21)
        ocr.read_zone=Mock(side_effect=[all_labels+anonymous[:1],anonymous[1:]])
        ocr.preview=Mock()
        audit=[]
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=False):
            lobby,players=ocr.scan(object(),CAT,"SelfPlayer",audit)
        self.assertTrue(lobby)
        self.assertEqual(len(audit),4)
        self.assertEqual({p.nickname for p in players},{"FirstPlayer","SecondPlayer"})
        self.assertEqual(audit[-1].state,"anonymous")
        self.assertEqual(len(ocr.preview.call_args.args[0]),4)
        self.assertEqual(ocr.preview.call_args.args[0][-1].state,"unreadable")

    def test_play_menu_never_scans_names(self):
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.read_control=Mock(return_value="PLAY")
        ocr.read_zone=Mock()
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=True):
            self.assertEqual(ocr.scan(None,CAT,""),(False,[]))
        self.assertEqual(ocr.gate_reason,"main_menu")
        ocr.read_zone.assert_not_called()

    def test_partial_labels_use_fast_initial_passes(self):
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.read_control=Mock(side_effect=["READY","BACK"]*3)
        ocr.read_zone=Mock(return_value=labels("YUI KIMURA","PlayerTTV"))
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=True):
            for _ in range(2):
                lobby,players=ocr.scan(None,CAT,"")
                self.assertTrue(lobby)
                self.assertEqual([p.nickname for p in players],["PlayerTTV"])
            self.assertEqual(ocr.read_zone.call_count,2)
            ocr.scan(None,CAT,"")
            self.assertEqual(ocr.read_zone.call_count,3)
            self.assertEqual(ocr.read_zone.call_args.args[1],(.24,.28,.65,.67))

    def test_survivor_lobby_requires_visible_own_name(self):
        ocr=LobbyOCR.__new__(LobbyOCR)
        ocr.read_control=Mock(side_effect=["READY","","BACK"])
        ocr.read_zone=Mock(return_value=labels("STEVE HARRINGTON","SelfPlayer",.825,.16)+
                          labels("MEG THOMAS","OtherPlayer",.65,.22))
        audit=[]
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=False):
            lobby,players=ocr.scan(None,CAT,"SelfPlayer",audit)
        self.assertTrue(lobby)
        self.assertEqual([p.nickname for p in players],["OtherPlayer"])
        self.assertEqual([a.state for a in audit],["self","candidate"])
        ocr.read_control=Mock(side_effect=["READY","","BACK"])
        with patch("dbd_tracker.lobby_streamers.killer_button",return_value=False):
            self.assertEqual(ocr.scan(None,CAT,"Missing"),(False,[]))


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.j=LobbyJournal()
        self.player=Observation("PlayerTTV","YUI KIMURA","candidate",.95)
        self.anon=Observation("Dwight Fairfield","DWIGHT FAIRFIELD","anonymous",.94)

    def test_pending_to_result_and_pause(self):
        self.j.scan([self.player,self.anon],{},1)
        self.assertEqual([r.state for r in self.j.rows],["recognizing","anonymous"])
        self.j.scan([self.player,self.anon],{"PlayerTTV"},2)
        self.assertEqual(self.j.rows[0].state,"queued")
        self.j.started(["PlayerTTV"])
        self.assertEqual(self.j.rows[0].state,"checking")
        self.j.finished(["PlayerTTV"],{"PlayerTTV":("offline","player")},3)
        self.assertEqual(self.j.rows[0].channel,"player")
        self.j.started(["PlayerTTV"])
        self.assertTrue(self.j.rows[0].refreshing)
        self.j.freeze("paused")
        self.assertFalse(self.j.active)
        self.assertFalse(self.j.rows[0].refreshing)
        self.assertEqual(self.j.rows[0].state,"offline")
        self.j.scan([self.player],{},4)
        self.assertEqual(self.j.rows[0].state,"recognizing")

    def test_replacement_and_late_result(self):
        self.j.scan([self.player],{"PlayerTTV"},1)
        self.j.started(["PlayerTTV"])
        other=Observation("Other","RENATO LYRA","candidate",.98)
        self.j.scan([other],{"Other"},2)
        self.j.finished(["PlayerTTV"],{"PlayerTTV":("live","player")},3)
        self.assertEqual(self.j.rows[0].nickname,"Other")
        self.assertEqual(self.j.rows[0].state,"queued")

    def test_unknown_and_no_channel_are_distinct(self):
        for state in ("no_channel","unknown","error"):
            self.j.scan([self.player],{"PlayerTTV"},1)
            self.j.started(["PlayerTTV"])
            self.j.finished(["PlayerTTV"],{"PlayerTTV":(state,"")},2)
            self.assertEqual(self.j.rows[0].state,state)
            self.j.freeze()


class MembershipTests(unittest.TestCase):
    def test_only_new_players_or_failed_status_are_rechecked(self):
        m=LobbyMembership()
        m.update(["one"],["one"])
        batch=m.pending(["one"],now=1);m.started(batch);m.finished(batch,{"one":("offline","one")},1)
        for _ in range(30):
            m.update(["one"],["one"])
            self.assertEqual(m.pending(["one"],now=30),{})
        m.update(["one","two"],["one","two"])
        self.assertEqual(set(m.pending(["one","two"],now=40)),{"two"})
        m.interrupt()
        self.assertEqual(set(m.pending(["one","two"],now=40)),{"two"})
        self.assertEqual(set(m.pending(["one","two"],now=122)),{"two"})

    def test_departure_and_rejoin_rejects_late_result(self):
        m=LobbyMembership();m.update(["one"],["one"])
        old=m.pending(["one"]);m.started(old)
        for _ in range(2):m.update([],[])
        m.update(["one"],["one"])
        self.assertEqual(m.pending(["one"]),{})
        for _ in range(3):m.update([],[])
        m.update(["one"],["one"])
        new=m.pending(["one"]);m.started(new)
        self.assertNotEqual(old,new)
        m.finished(old,{"one":("live","one")},2)
        self.assertNotIn("one",m.results)
        m.finished(new,{"one":("offline","one")},3)
        self.assertEqual(m.results["one"],("offline","one",3))

    def test_cached_status_and_count_restored_after_focus(self):
        m=LobbyMembership();m.update(["one"],["one"])
        batch=m.pending(["one"]);m.started(batch);m.finished(batch,{"one":("offline","one")},1)
        m.meetings["one"]=3;m.interrupt()
        j=LobbyJournal();j.scan([Observation("one","YUI KIMURA","candidate",.9)],{},2)
        m.apply(j)
        self.assertEqual((j.rows[0].state,j.rows[0].meetings),("offline",3))

class JournalInteractionTests(unittest.TestCase):
    def test_tooltip_stays_on_cursor_monitor(self):
        from dbd_tracker.journal_view import tooltip_position
        cases=[
            ((2200,300),(250,100),(1920,0,3840,1040),(2214,320)),
            ((-1600,300),(250,100),(-1920,0,0,1040),(-1586,320)),
            ((-4,1030),(250,100),(-1920,0,0,1040),(-268,918)),
            ((100,-30),(250,100),(0,-1080,1920,0),(114,-142)),
        ]
        for cursor,size,area,expected in cases:
            self.assertEqual(tooltip_position(cursor,size,area),expected)

    def test_badges_distinguish_advertised_unverified_and_verified_offline(self):
        from dbd_tracker.streamer_window import StreamerWindow
        from dbd_tracker.lobby_streamers import Player
        w=StreamerWindow(Mock())
        name="Palych/TTV ()"
        players={name:Player("VITTORIO TOSCANO",name,(.3,.4,.35,.42))}
        with patch("dbd_tracker.streamer_window.Badge") as badge:
            w.show((0,0,1920,1080),players,{name:("no_channel","")},True)
            self.assertEqual(badge.return_value.show.call_args.args[0],"TV?")
            w.show((0,0,1920,1080),players,{name:("offline","palych")},True)
            self.assertEqual(badge.return_value.show.call_args.args[:2],("TV","#4a4a50"))
            w.show((0,0,1920,1080),players,{name:("live","palych")},True)
            self.assertEqual(badge.return_value.show.call_args.args[:2],("TV","#ad2439"))

    def test_live_channels_only_and_fixed_twitch_host(self):
        from dbd_tracker.journal_view import stream_url
        for state in ("live","live_dbd","live_cached","live_dbd_cached"):
            self.assertEqual(stream_url(state,"Player_42"),"https://www.twitch.tv/player_42")
        for state in ("offline","no_channel","unknown","anonymous","ambiguous","checking"):
            self.assertEqual(stream_url(state,"player"),"")
        for channel in ("","evil.com","../player","https://example.com","a?b"):
            self.assertEqual(stream_url("live",channel),"")

@unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Native Tk display required")
class OverlayUI(unittest.TestCase):
    def test_icons_use_own_tk_interpreter(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker.overlay_workspace import OverlayTabs
        a=tk.Tk()
        try:
            a.withdraw()
            b=tk.Tk()
            try:
                b.withdraw()
                tabs=OverlayTabs(b,"en",[(n,ttk.Frame) for n in ("maps","timers","streamers")])
                tabs.buttons["streamers"].invoke()
                self.assertEqual(tabs.active,"streamers")
            finally:b.destroy()
        finally:a.destroy()

    def test_tabs_and_journal(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker import desktop_theme
        from dbd_tracker.overlay_workspace import OverlayTabs
        from dbd_tracker.journal_view import JournalPanel
        root=tk.Tk()
        try:
            root.withdraw();desktop_theme.apply_theme(root)
            tabs=OverlayTabs(root,"en",[(n,ttk.Frame) for n in ("maps","timers","streamers")])
            tabs.buttons["streamers"].invoke()
            self.assertEqual(tabs.active,"streamers")
            self.assertEqual(tabs.buttons["streamers"].cget("style"),"TabActive.TButton")
            panel=JournalPanel(tabs.pages["streamers"],"en")
            journal=LobbyJournal()
            journal.scan([Observation("PlayerTTV","YUI KIMURA","candidate",.95)],{"PlayerTTV"},1)
            journal.started(["PlayerTTV"])
            journal.finished(["PlayerTTV"],{"PlayerTTV":("live","player")},2)
            panel.render(journal)
            self.assertEqual(panel.rows[0][0].cget("text"),"TV")
            self.assertIn("@player",panel.rows[0][3].text)
            self.assertEqual(panel.count.get(),"1/4")
            self.assertIn("@player",panel.rows[0][2].cget("text"))
            self.assertEqual(panel.rows[0][2].cget("cursor"),"hand2")
            with patch("dbd_tracker.journal_view.webbrowser.open") as launch:
                panel.open_stream(0)
                launch.assert_called_once_with("https://www.twitch.tv/player",new=2)
                journal.scan([],{},3);panel.render(journal)
                self.assertEqual(panel.links[0],"")
                panel.open_stream(0)
                self.assertEqual(launch.call_count,1)
            marked="Palych/TTV ()"
            journal.scan([Observation(marked,"VITTORIO TOSCANO","candidate",.95)],{marked},4)
            journal.started([marked]);journal.finished([marked],{marked:("unknown","")},5)
            panel.render(journal)
            self.assertEqual(panel.rows[0][0].cget("text"),"TV?")
            self.assertIn("palych",panel.rows[0][3].text)
            self.assertEqual(panel.links[0],"")
            tabs.show("maps");tabs.show("streamers")
            self.assertIs(panel.master,tabs.pages["streamers"])
            from dbd_tracker.streamer_window import Badge
            badge=Badge(root)
            badge.show("TV (2)","#ad2439",100,100,500)
            root.update_idletasks()
            self.assertTrue(badge.visible)
            self.assertTrue(badge.win.winfo_viewable())
            badge.destroy()
        finally:root.destroy()


@unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Native Tk display required")
class NativeShutdownTest(unittest.TestCase):
    def test_quit_closes_active_badge_before_tk_destroy(self):
        import tkinter as tk
        import threading
        import tempfile
        from dbd_tracker import tracker
        from dbd_tracker.lobby_streamers import StreamerController
        from dbd_tracker.streamer_window import StreamerWindow, Badge
        root=tk.Tk()
        with tempfile.TemporaryDirectory() as d:
            controller=StreamerController(root,d,lambda:None,lambda:False,{},lambda:"")
            controller.window=StreamerWindow(root)
            badge=Badge(root);controller.window.badges["test"]=badge
            badge.show("TV","#ad2439",100,100,500)
            root.after(5,root.quit);root.mainloop()
            stop=threading.Event()
            tracker.shutdown_gui(root,stop,(controller,))
            self.assertTrue(stop.is_set())
            self.assertTrue(controller.closed)
            self.assertIsNone(controller.window)

class StableRosterTests(unittest.TestCase):
    def test_partial_and_empty_scan_keeps_positions(self):
        from dbd_tracker.lobby_streamers import LobbyRoster
        roster=LobbyRoster()
        a=Observation("one","YUI KIMURA","candidate",.95,(.3,.4,.35,.42))
        b=Observation("two","ADA WONG","candidate",.95,(.5,.4,.55,.42))
        roster.update([a,b],[],0)
        self.assertEqual(set(roster.update([],[],1)),{a,b})
        self.assertEqual(set(roster.update([a],[],2)),{a,b})
        self.assertEqual(set(roster.update([a],[],3)),{a,b})
        self.assertEqual(set(roster.update([a],[],60)),{a,b})
        # Only repeated positive evidence of a blank label clears it.
        self.assertEqual(set(roster.update([a],[],61,vacant={"two"})),{a,b})
        self.assertEqual(set(roster.update([a],[],63,vacant={"two"})),{a,b})
        self.assertEqual(roster.update([a],[],66,vacant={"two"}),[a])
        roster.clear();self.assertEqual(roster.update([],[]),[])

    def test_cyrillic_download_retries_after_failure_without_duplicate_workers(self):
        from tempfile import TemporaryDirectory
        from dbd_tracker import nickname_ocr
        with TemporaryDirectory() as d, patch.object(nickname_ocr,"_model_requests",{}),              patch.object(nickname_ocr.threading,"Thread") as thread,              patch.object(nickname_ocr.time,"monotonic") as clock:
            clock.return_value=100.
            thread.return_value.is_alive.return_value=True
            nickname_ocr.request_cyrillic_model(d)
            nickname_ocr.request_cyrillic_model(d)
            self.assertEqual(thread.call_count,1)
            thread.return_value.is_alive.return_value=False
            clock.return_value=120.
            nickname_ocr.request_cyrillic_model(d)
            self.assertEqual(thread.call_count,1)
            clock.return_value=161.
            nickname_ocr.request_cyrillic_model(d)
            self.assertEqual(thread.call_count,2)

    def test_nickname_cyrillic_and_spaces(self):
        from dbd_tracker.nickname_ocr import choose_name
        self.assertEqual(choose_name("Mr.o6poe cepAue",.94,[("Mгr.Добpоe сepдце",.85)])[0],"Mr.Доброе сердце")
        self.assertEqual(choose_name("Kissmyass",.95,[("Kiss my ass",.91)])[0],"Kiss my ass")
        self.assertEqual(choose_name("Hacker",.99,[("Хакер",.5)])[0],"Hacker")


class LobbyExitTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from types import SimpleNamespace
        from dbd_tracker.lobby_streamers import StreamerController, Player
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        game=SimpleNamespace(bbox=(0,0,1920,1080))
        c=self.controller=StreamerController(Mock(),folder.name,lambda:game,lambda:False,{},lambda:"")
        c.settings.enabled=True
        c.game=game
        c.window=Mock()
        c.window.show.return_value=1
        c.scan_worker=Mock()
        c.network_worker=Mock()
        c.last_lobby_frame=100.
        c.last_scan=100.
        c.lobby=True
        self.observation=Observation("player","YUI KIMURA","candidate",.98,(.3,.4,.35,.42))
        self.player=Player("YUI KIMURA","player",self.observation.box)
        c.roster.update([self.observation],[self.player],100.)
        c.journal.scan([self.observation],{"player"})
        c.positions={"player":self.player}
        c.journal.overlay_count=1

    def tick(self,now):
        with patch("dbd_tracker.lobby_streamers.sys.platform","win32"),patch("dbd_tracker.lobby_streamers.time.monotonic",return_value=now):
            self.controller.tick()

    def scan(self,now,lobby=False,reason="lobby_controls"):
        c=self.controller
        c.messages.put(("scan",c.generation,lobby,[self.player] if lobby else [],
                        [self.observation] if lobby else [],reason,now))

    def test_cached_menu_does_not_block_fresh_lobby_lookup(self):
        c=self.controller
        c.clear("main_menu")
        c.phase=lambda:"menu"
        c.last_phase="menu"
        c.last_scan=100.
        c.scan_worker.is_alive.return_value=False
        c.network_worker.is_alive.return_value=False
        c._selected_resolver=Mock(return_value=Mock())
        with patch("dbd_tracker.lobby_streamers.threading.Thread") as worker:
            self.tick(101.)
            self.assertEqual(worker.call_args.kwargs["target"],c._scan)
            self.scan(101.1,True,"lobby")
            self.tick(101.2)
            self.assertEqual(c.journal.rows[0].state,"recognizing")
            c._selected_resolver.assert_not_called()
            # The same captured frame cannot confirm an identity twice.
            self.scan(101.1,True,"lobby")
            self.tick(101.3)
            c._selected_resolver.assert_not_called()
            self.scan(102.1,True,"lobby")
            self.tick(102.2)
            c._selected_resolver.assert_called_once()
            self.assertEqual(c.journal.rows[0].state,"checking")

    def test_new_game_window_immediately_scans_and_reports_progress(self):
        c=self.controller
        c.clear()
        c.game=None
        c.last_scan=100.
        c.scan_worker.is_alive.return_value=False
        with patch("dbd_tracker.lobby_streamers.threading.Thread") as worker:
            self.tick(100.1)
        self.assertEqual(worker.call_args.kwargs["target"],c._scan)
        self.assertEqual(c.journal.reason,"scanning")

    def test_preview_draws_badge_without_authorizing_lookup(self):
        c=self.controller
        c.clear()
        c.network_worker.is_alive.return_value=False
        c._selected_resolver=Mock(return_value=Mock())
        c.messages.put(("preview",c.generation,101.,[self.observation]))
        with patch("dbd_tracker.lobby_streamers.threading.Thread"):
            self.tick(101.2)
        self.assertEqual(c.journal.rows[0].state,"recognizing")
        self.assertEqual(c.journal.processed_count,0)
        c.window.show.assert_called()
        c._selected_resolver.assert_not_called()
        self.assertEqual(c.members.pending(c.presence.visible),{})

    def test_background_hides_badges_without_resetting_lobby(self):
        c=self.controller
        generation=c.generation
        c.foreground=lambda game:False
        c.settings.background_capture=True
        c.window_capture=Mock()
        self.scan(101.,True,"lobby")
        self.tick(101.)
        self.assertTrue(c.lobby)
        self.assertEqual(c.generation,generation)
        self.assertEqual(c.journal.rows[0].nickname,"player")
        c.window.show.assert_not_called()
        c.window.hide.assert_called()
        c.messages.put(("frame_wait",generation))
        self.tick(102.)
        self.assertEqual(c.journal.reason,"frame_wait")
        self.assertFalse(c.lobby_visible(102.))
        self.assertTrue(c.roster.rows)

    def test_gameplay_clears_and_invalidates_queued_lobby_results(self):
        c=self.controller
        self.scan(101.,True,"lobby")
        c.confirmed_gameplay=lambda:True
        c.phase=lambda:"match"
        self.tick(101.)
        c.window.hide.assert_called()
        c.window.show.assert_not_called()
        self.assertFalse(c.lobby)
        self.assertFalse(c.journal.active)
        self.assertFalse(c.roster.rows)
        self.assertEqual(c.journal.rows[0].nickname,"player")
        self.assertEqual(c.journal.overlay_count,0)

    def test_loading_clears_even_when_timeline_disabled(self):
        c=self.controller
        c.phase=lambda:"loading"
        self.tick(101.)
        self.assertFalse(c.journal.active)
        c.window.hide.assert_called()
        c.window.show.assert_not_called()

    def test_live_ocr_guard_admits_killer_and_survivor_scans(self):
        from PIL import Image
        from dbd_tracker.recognition.ocr import OCRPool
        from dbd_tracker.recognition.scheduler import PriorityScheduler
        c=self.controller
        c.ocr_pool=OCRPool(PriorityScheduler())
        c.catalog=CAT
        c.my_nick=lambda:"SelfPlayer"
        image=Image.new("RGB",(1920,1080))
        for killer,role,lines,expected in (
            (True,"THE SPIRIT",labels("YUI KIMURA","PlayerTTV",.39,.36)+
                labels("JEFF JOHANSEN","Jeff Johansen_01",.46,.44),{"PlayerTTV"}),
            (False,"",labels("STEVE HARRINGTON","SelfPlayer",.82,.16)+
                labels("YUI KIMURA","OtherPlayer",.65,.20)+
                labels("JEFF JOHANSEN","Jeff Johansen_01",.44,.22),{"OtherPlayer"}),
        ):
            with self.subTest(killer=killer):
                c.clear()
                c.ocr=ocr=LobbyOCR.__new__(LobbyOCR)
                c.ocr_language="en"
                engine=c.ocr_pool.get("regression",lambda:lambda value:value)
                controls=iter(["READY",role,"BACK"])
                ocr.read_control=lambda *_:engine(next(controls))
                ocr.read_zone=lambda *_args,**_kwargs:engine(lines)
                c.latest_visual=(c.generation,c.game,101.,image)
                with patch("dbd_tracker.lobby_streamers.time.monotonic",return_value=101.1),                      patch("dbd_tracker.lobby_streamers.killer_button",return_value=killer):
                    c._scan(c.generation,c.game,"en")
                messages=[]
                while not c.messages.empty():messages.append(c.messages.get_nowait())
                scans=[m for m in messages if m[0]=="scan"]
                self.assertEqual(len(scans),1,[m[0] for m in messages])
                self.assertTrue(scans[0][2])
                self.assertEqual({p.nickname for p in scans[0][3]},expected)
                self.assertTrue(any(o.state=="anonymous" for o in scans[0][4]))

    def test_ocr_failure_recreates_reader_and_recovers_next_frame(self):
        from PIL import Image
        c=self.controller
        c.clear()
        c.ocr=broken=Mock()
        c.ocr_language="en"
        broken.scan.side_effect=RuntimeError("native OCR unavailable")
        image=Image.new("RGB",(1920,1080))
        c.latest_visual=(c.generation,c.game,101.,image)
        with patch("dbd_tracker.lobby_streamers.time.monotonic",return_value=101.1):
            c._scan(c.generation,c.game,"en")
        self.assertIsNone(c.ocr)
        self.assertIsNone(c.ocr_language)
        self.assertEqual(c.messages.get_nowait()[0],"scan_error")
        recovered=Mock()
        recovered.scan.return_value=(True,[])
        recovered.gate_reason="lobby"
        c.latest_visual=(c.generation,c.game,102.,image)
        with patch("dbd_tracker.lobby_streamers.time.monotonic",return_value=102.1),              patch("dbd_tracker.lobby_streamers.LobbyOCR",return_value=recovered) as factory:
            c._scan(c.generation,c.game,"en")
        factory.assert_called_once()
        self.assertEqual(c.messages.get_nowait()[0],"scan")

    def test_stable_full_roster_reuses_visual_evidence_without_ocr(self):
        from PIL import Image
        c=self.controller
        rows=[Observation(f"player{i}","YUI KIMURA","candidate",.98,(.3+i*.1,.4,.35+i*.1,.42)) for i in range(4)]
        image=Image.new("RGB",(1920,1080))
        c.ocr=Mock();c.ocr_language="en";c.last_full_ocr=100.
        c.visual_reference=(100.,image,tuple(rows))
        c.members.update([o.nickname for o in rows],[o.nickname for o in rows])
        c.latest_visual=(c.generation,c.game,101.,image)
        with patch("dbd_tracker.lobby_streamers.time.monotonic",return_value=101.1),patch("dbd_tracker.lobby_streamers.lobby_labels_unchanged",return_value=True):
            c._scan(c.generation,c.game,"en")
        c.ocr.scan.assert_not_called()
        message=c.messages.get_nowait()
        self.assertEqual(message[0],"scan")
        self.assertEqual(message[4],rows)

    def test_visual_motion_updates_badge_without_new_lookup_and_old_ocr_does_not_rewind(self):
        from dataclasses import replace
        from PIL import Image
        c=self.controller
        im=Image.new("RGB",(1920,1080))
        old=self.observation
        new=replace(old,box=(.305,.40,.355,.42))
        c.visual_reference=(100.,im,(old,))
        c.messages.put(("visual",c.generation,101.,100.,"lobby",[new]))
        with patch("dbd_tracker.lobby_streamers.threading.Thread"):
            self.tick(101.)
            self.assertEqual(c.positions["player"].box,new.box)
            self.assertEqual(c.journal.request_count,0)
            self.scan(100.9,True,"lobby")
            self.tick(101.1)
        self.assertEqual(c.positions["player"].box,new.box)

    def test_independent_visual_exit_invalidates_pending_ocr(self):
        c=self.controller
        c.visual_reference=(100.,None,(self.observation,))
        generation=c.generation
        c.messages.put(("visual",generation,101.,100.,"departed"))
        with patch("dbd_tracker.lobby_streamers.threading.Thread"):
            self.tick(101.)
            self.assertTrue(c.lobby)
            c.messages.put(("visual",generation,101.5,100.,"departed"))
            self.scan(101.6,True,"lobby")
            self.tick(101.6)
        self.assertFalse(c.lobby)
        self.assertGreater(c.generation,generation)
        self.assertEqual(c.journal.overlay_count,0)
        c.window.hide.assert_called()

    def test_visual_miss_is_not_exit_if_lobby_returns(self):
        c=self.controller
        c.visual_reference=(100.,None,(self.observation,))
        with patch("dbd_tracker.lobby_streamers.threading.Thread"):
            for now,evidence in ((101.,"departed"),(101.5,"lobby"),(102.,"departed")):
                c.messages.put(("visual",c.generation,now,100.,evidence))
                self.tick(now)
        self.assertTrue(c.lobby)
        self.assertEqual(c.visual_misses,1)

    def test_early_loading_hides_before_confirmed_phase(self):
        c=self.controller
        c.early_exit=lambda:True
        self.tick(101.)
        self.assertFalse(c.lobby)
        c.window.hide.assert_called()

    def test_unknown_phase_and_repeated_ocr_misses_keep_badges(self):
        c=self.controller
        for now in (101.,102.,103.,120.):
            self.scan(now)
            self.tick(now)
        self.assertEqual(c.window.show.call_count,4)
        c.window.hide.assert_not_called()
        self.assertTrue(c.lobby)
        self.assertTrue(c.roster.rows)
        self.assertEqual(c.journal.overlay_count,1)
        c.phase=lambda:"match"
        self.tick(121.)
        c.window.hide.assert_called()
        self.assertFalse(c.lobby)

    def test_recent_lobby_beats_single_false_hud_hint(self):
        c=self.controller
        c.confirmed_gameplay=lambda:True
        self.tick(101.)
        c.window.show.assert_called_once()
        c.window.hide.assert_not_called()

    def test_transient_focus_loss_and_busy_do_not_reset_roster(self):
        c=self.controller
        generation=c.generation
        c.foreground=lambda game:False
        self.tick(101.)
        c.window.hide.assert_called()
        self.assertEqual(c.status,"background_paused")
        c.foreground=lambda game:True
        c.blocked=lambda:True
        self.tick(108.)
        c.window.show.assert_called_once()
        self.assertEqual(c.generation,generation)
        self.assertTrue(c.roster.rows)

    def test_capture_and_stale_scan_are_visible_in_journal(self):
        c=self.controller
        c.clear()
        c.messages.put(("captured",c.generation,100.))
        self.scan(100.,True,"lobby")
        self.tick(106.)
        self.assertEqual(c.journal.capture_count,1)
        self.assertEqual(c.journal.processed_count,1)
        self.assertEqual(c.journal.stale_count,1)
        self.assertEqual(c.journal.reason,"stale")
        c.window.show.assert_not_called()

    def test_slow_ocr_cannot_remove_existing_overlay(self):
        c=self.controller
        self.scan(100.,True,"lobby")
        self.tick(106.)
        c.window.show.assert_called_once()
        c.window.hide.assert_not_called()
        self.assertEqual(c.journal.overlay_count,1)
        self.assertEqual(c.last_lobby_frame,100.)
        self.scan(107.,True,"lobby")
        self.tick(107.)
        self.assertEqual(c.window.show.call_count,2)

    def test_confirmed_lobby_retains_badges_during_ocr_gap(self):
        c=self.controller
        c.phase=lambda:"lobby"
        for now in (101.,102.,110.):
            self.scan(now)
            self.tick(now)
        self.assertEqual(c.window.show.call_count,3)
        self.assertTrue(c.lobby)
        self.assertTrue(c.roster.rows)


class PersistentBadgeTests(unittest.TestCase):
    def test_badges_for_every_detected_player_even_without_status_or_offline(self):
        from dbd_tracker.streamer_window import StreamerWindow
        from dbd_tracker.lobby_streamers import Player
        w=StreamerWindow(Mock())
        players={name:Player("YUI KIMURA",name,(.3+i*.15,.4,.35+i*.15,.42)) for i,name in enumerate(("one","two","three"))}
        with patch("dbd_tracker.streamer_window.Badge") as badge:
            self.assertEqual(w.show((0,0,1920,1080),players,{"one":("offline","one"),"two":("checking","")},False),3)
            self.assertEqual(len(w.badges),3)
            self.assertEqual([c.args[0] for c in badge.return_value.show.call_args_list],["·","…","…"])

    def test_failed_badge_does_not_hide_other_players(self):
        from dbd_tracker.streamer_window import StreamerWindow
        from dbd_tracker.lobby_streamers import Player
        w=StreamerWindow(Mock())
        players={name:Player("YUI KIMURA",name,(.3+i*.15,.4,.35+i*.15,.42)) for i,name in enumerate(("one","two"))}
        bad,good=Mock(),Mock()
        bad.show.side_effect=OSError("native failure")
        with patch("dbd_tracker.streamer_window.Badge",side_effect=[bad,good]):
            self.assertEqual(w.show((0,0,1920,1080),players,{},True),1)
            self.assertTrue(w.last_error)
            good.show.assert_called_once()
            good.hide.assert_not_called()

