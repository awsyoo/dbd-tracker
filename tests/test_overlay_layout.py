import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from dbd_tracker.map_stats import MapVisit
from dbd_tracker.map_catalog import MAPS
from dbd_tracker.map_overlay import OverlayController,fit_rect
from dbd_tracker.overlay_layout_view import map_position,open_layout
from dbd_tracker.streamer_window import badge_anchor
from dbd_tracker.lobby_streamers import Settings
from dbd_tracker.hook_timers import TimerController
from dbd_tracker.game_phase import PhaseController,Evidence


class LayoutTests(unittest.TestCase):
    def test_map_position_roundtrip_and_clamping(self):
        rect=(-1920,0,0,1080)
        x,y,w,h=fit_rect(rect,(180,160),23,.42,.7)
        a,b=map_position(rect,(180,160),23,x,y)
        self.assertAlmostEqual(a,.42,places=2);self.assertAlmostEqual(b,.7,places=2)
        self.assertEqual(map_position(rect,(180,160),23,-3000,5000),(0,1))

    def test_streamer_placement_relative_to_detected_nickname(self):
        box=(.3,.4,.4,.5)
        self.assertEqual(badge_anchor((-1920,0,0,1080),box),(-1144,486))
        self.assertEqual(badge_anchor((-1920,0,0,1080),box,.05,-.05),(-1048,432))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"settings.json"
            Settings(badge_x=.05,badge_y=-.05,badge_scale=125).save(p)
            loaded=Settings.load(p)
            self.assertEqual((loaded.badge_x,loaded.badge_y,loaded.badge_scale),(.05,-.05,125))

    def test_map_survives_temporary_hud_loss_but_not_new_match(self):
        visit=MapVisit();m=MAPS[0].id
        visit.observe("loading",m,1);visit.observe("match","",3)
        visit.observe("unknown","",20);visit.observe("match","",50)
        self.assertEqual(visit.candidate(65),m)
        visit.observe("results","",70)
        self.assertEqual(visit.candidate(72),m)
        visit.observe("loading","",75);visit.observe("match","",80)
        self.assertEqual(visit.candidate(81),"")

    def test_phase_reads_intro_with_overlay_disabled_and_hud_visible(self):
        m=MAPS[0].id
        root=Mock();game=Mock()
        c=PhaseController(root,Path("."),lambda:game,lambda:False,lambda:True,lambda:[],lambda:"en",Mock())
        c.track_maps=lambda:True;c.game=game
        c.state.observe(Evidence("match"),9);c.state.observe(Evidence("match"),10)
        c.map_visit.observe("match","",10)
        with patch("dbd_tracker.game_phase.sys.platform","win32"),patch("dbd_tracker.game_phase.time.monotonic",return_value=11),patch("dbd_tracker.game_phase.threading.Thread") as worker:
            c.tick()
            self.assertTrue(worker.call_args.kwargs["args"][-1])
        c.close()


@unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Native Tk display required")
class LayoutUI(unittest.TestCase):
    def test_editor_switches_all_modes_without_game(self):
        import tkinter as tk
        from tkinter import ttk
        root=tk.Tk()
        try:
            root.geometry("1000x650")
            errors=[];root.report_callback_exception=lambda *args:errors.append(args)
            with tempfile.TemporaryDirectory() as d:
                m=OverlayController(root,d,lambda:None)
                t=TimerController(root,d,lambda:None)
                s=Mock();s.settings=Settings();s.path=Path(d)/"streamers.json"
                page=open_layout(root,m,t,s,"en");page.pack(fill="both",expand=True);root.update()
                combo=next(w for w in page.winfo_children()[2].winfo_children() if isinstance(w,ttk.Combobox))
                self.assertEqual(len(combo.cget('values')),3)
                self.assertNotIn('Twitch',combo.cget('values'))
                for i in range(3):
                    combo.current(i);combo.event_generate("<<ComboboxSelected>>");root.update()
                self.assertEqual(errors,[])
                self.assertFalse(m.settings.enabled)
                self.assertFalse(t.settings.enabled)
                self.assertFalse(s.settings.enabled)
                page.destroy()
        finally:root.destroy()
