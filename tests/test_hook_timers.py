import tempfile
import json
from pathlib import Path
import os
import sys
import unittest
from unittest.mock import Mock,patch
import numpy as np
from PIL import Image,ImageDraw
from dbd_tracker.hook_timers import (HudProfile,TimerSettings,Slot,TimerController,descriptor,
                         classify,core_box,STATES,adjust_box,suggested_profile,builtin_references,HudObservation,classify_observation)

def vector(index):
    a=np.zeros(128,dtype=np.float32);a[index]=1;return a

class HookTimerTests(unittest.TestCase):
    def test_profile_and_negative_monitor_coordinates(self):
        profile=HudProfile.from_box((80,400,136,666),1920,1080)
        self.assertEqual(profile.box((0,0,1920,1080)),(80,400,136,666))
        self.assertEqual(profile.box((-1920,0,0,1080)),(-1840,400,-1784,666))
        with self.assertRaises(ValueError):HudProfile.from_box((0,0,40,55),1920,1080)
        for c in profile.centres((-1920,0,0,1080)):
            x,y,d=c;box=core_box(c)
            self.assertLess(box[2]-box[0],d)
            self.assertLess(x-d/2,box[0])

    def test_calibration_drag_existing_frame_and_edges(self):
        box=(80,400,156,728)
        self.assertEqual(adjust_box(box,"move",20,-30,1920,1080),(100,370,176,698))
        self.assertEqual(adjust_box(box,"move",-200,2000,1920,1080),(0,752,76,1080))
        self.assertEqual(adjust_box(box,"e",8,0,1920,1080),(80,400,164,728))
        self.assertEqual(adjust_box(box,"s",0,20,1920,1080),(80,400,156,748))
        self.assertEqual(adjust_box(box,"nw",-5,-8,1920,1080),(75,392,156,728))
        self.assertEqual(suggested_profile().box((0,0,2048,1152)),(82,516,158,844))

    def test_builtin_reference_recognizes_held_out_hud_and_starts_only_second(self):
        # Coarse numerical features only: no original screenshot or game artwork.
        rows=json.loads((Path(__file__).parent/"fixtures"/"hud-states.json").read_text())
        refs=builtin_references()
        self.assertIn("hooked",refs)
        observations=[HudObservation(np.asarray(r["vector"],dtype=np.float32),r["portrait"],r["symbol"]) for r in rows]
        self.assertEqual([classify_observation(o,refs)[0] for o in observations],[r["expected"] for r in rows])
        with tempfile.TemporaryDirectory() as d:
            c=TimerController(Mock(),Path(d),lambda:None)
            c.settings.ds=c.settings.endurance=True
            c.settings.profiles["killer"]=suggested_profile()
            self.assertFalse(c.settings.references["hooked"])
            for t in (10.,10.2,10.4):c._observe({"killer":observations},t)
            self.assertEqual([slot.armed for slot in c.slots["killer"]],[False,True,False,False])
            transitioned=list(observations);transitioned[1]=observations[2]
            for t in (11.,11.2,11.4):c._observe({"killer":transitioned},t)
            self.assertAlmostEqual(c.slots["killer"][1].values(13.4,c.settings)[0],57.3)
            self.assertAlmostEqual(c.slots["killer"][1].values(13.4,c.settings)[1],7.3)
            self.assertTrue(all(slot.values(13.4,c.settings)==(0,0) for i,slot in enumerate(c.slots["killer"]) if i!=1))
            c.close()

    def test_pale_portrait_is_free(self):
        # Held-out shifted crop of the supplied pale portrait; numerical features only.
        o=HudObservation(np.asarray([0.24999600648880005, 0.0, 0.0, 0.0, 0.0, 0.0, 0.001366000040434301, 0.0, 0.12302599847316742, 0.17956100404262543, 0.048760998994112015, 0.04404899850487709, 0.029715999960899353, 0.05877099931240082, 0.04797700047492981, 0.06454399973154068, 0.044481001794338226, 0.012366999872028828, 0.019144000485539436, 0.013337000273168087, 0.03967199847102165, 0.030703000724315643, 0.07074400037527084, 0.2286980003118515, 0.05377199873328209, 0.021175000816583633, 0.0, 0.019673999398946762, 0.0, 0.05840200185775757, 0.22620399296283722, 0.06476300209760666, 0.24708999693393707, 0.0005210000090301037, 0.0006590000120922923, 0.0, 0.00023299999884329736, 0.0, 0.0008510000188834965, 0.03801700100302696, 0.0832889974117279, 0.060221001505851746, 0.08900599926710129, 0.05045999959111214, 0.07344699651002884, 0.050999999046325684, 0.10477200150489807, 0.14998500049114227, 0.04132299870252609, 0.022134000435471535, 0.022348999977111816, 0.010924000293016434, 0.023370999842882156, 0.01583399996161461, 0.22476400434970856, 0.0914750024676323, 0.09014800190925598, 0.0038850000128149986, 0.005295999813824892, 0.0022950000129640102, 0.007009999826550484, 0.015565999783575535, 0.024829000234603882, 0.2311210036277771, 0.1525689959526062, 0.0027830000035464764, 0.008654999546706676, 0.0610789991915226, 0.02387399971485138, 0.08757299929857254, 0.041467998176813126, 0.15953299403190613, 0.02420699968934059, 0.06608600169420242, 0.049313001334667206, 0.1731719970703125, 0.08045899868011475, 0.08437199890613556, 0.09686300158500671, 0.046386998146772385, 0.10942699760198593, 0.04314099997282028, 0.014554000459611416, 0.018063999712467194, 0.04100500047206879, 0.05505400151014328, 0.10951700061559677, 0.1772570013999939, 0.09125000238418579, 0.0034860000014305115, 0.002237000036984682, 0.003295999951660633, 0.007879000157117844, 0.004896000027656555, 0.12926100194454193, 0.19326399266719818, 0.0, 0.023787999525666237, 0.0, 0.0, 0.04414999857544899, 0.14177599549293518, 0.19861699640750885, 0.020867999643087387, 0.05384400114417076, 0.15370599925518036, 0.08573199808597565, 0.06637000292539597, 0.1343739926815033, 0.008938999846577644, 0.07727299630641937, 0.010626999661326408, 0.16552899777889252, 0.08611500263214111, 0.03407299891114235, 0.11610700190067291, 0.011757999658584595, 0.05496000126004219, 0.06706699728965759, 0.0733880028128624, 0.06492699682712555, 0.0, 0.02757200039923191, 0.0, 0.12463299930095673, 0.010041999630630016, 0.20084500312805176, 0.039388999342918396],dtype=np.float32),False,True)
        self.assertEqual(classify_observation(o,builtin_references())[0],"free")

    def test_unknown_white_symbol_is_not_a_portrait(self):
        refs=builtin_references()
        o=HudObservation(vector(0),False,True)
        self.assertIsNone(classify_observation(o,refs)[0])

    def test_settings_references_stay_private(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"data"/"hook-timers.json"
            cfg=TimerSettings(ds=True);cfg.profiles["killer"]=HudProfile.from_box((80,400,136,666),1920,1080)
            im=Image.new("RGB",(48,48),"#111111")
            ImageDraw.Draw(im).line((8,8,39,39),fill="white",width=5)
            cfg.add_sample("hooked",im);cfg.add_sample("hooked",im)
            self.assertEqual(len(cfg.references["hooked"]),1)
            cfg.save(path);loaded=TimerSettings.load(path)
            self.assertEqual(loaded.profiles,cfg.profiles)
            self.assertTrue(loaded.ds);self.assertFalse(loaded.endurance)
            self.assertEqual(len(loaded.references["hooked"][0]),128)
            self.assertEqual(list(path.parent.iterdir()),[path])
            self.assertIsNone(descriptor(Image.new("RGB",(48,48),"black")))

    def test_confident_classification_and_ambiguity(self):
        refs={s:[] for s in STATES}
        refs["hooked"]=[vector(0)];refs["free"]=[vector(1)]
        self.assertEqual(classify(vector(0),refs)[0],"hooked")
        self.assertEqual(classify(vector(1),refs)[0],"free")
        self.assertIsNone(classify(vector(2),refs)[0])
        refs["dead"]=[vector(0)]
        self.assertIsNone(classify(vector(0),refs)[0])

    def test_verified_ordinary_death_hint_supersedes_generic_symbol(self):
        from dbd_tracker.hook_timers import classify_live_icon
        from dbd_tracker.timeline_hud import ordinary_death_shape
        refs={state:[] for state in STATES}
        refs["sacrificed"]=[vector(0)]
        self.assertEqual(classify_live_icon(HudObservation(vector(0),False,True,("dead",.91)),refs)[0],"dead")
        self.assertEqual(classify_live_icon(HudObservation(vector(0),False,True,("dead",.78)),refs)[0],"sacrificed")
        im=Image.new("RGB",(48,48),"#222222")
        ImageDraw.Draw(im).ellipse((14,7,33,40),fill="white")
        self.assertFalse(ordinary_death_shape(im))
        self.assertFalse(ordinary_death_shape(Image.new("RGB",(48,48),"black")))

    def test_hook_unhook_delay_independent_timers_and_cancel(self):
        cfg=TimerSettings(ds=True,endurance=True,delay=2)
        a,b=Slot(),Slot()
        for t in (10.,10.2,10.4):a.observe("hooked",t,cfg.delay)
        self.assertTrue(a.armed)
        for t in (11.,11.2):self.assertFalse(a.observe("free",t,cfg.delay))
        self.assertTrue(a.observe("free",11.4,cfg.delay))
        self.assertEqual(a.values(12,cfg),(0,0))
        self.assertAlmostEqual(a.values(12.7,cfg)[0],60)
        self.assertAlmostEqual(a.values(13.4,cfg)[0],59.3)
        self.assertAlmostEqual(a.values(13.4,cfg)[1],9.3)
        self.assertAlmostEqual(a.values(18.4,cfg)[0],54.3)
        self.assertEqual(b.values(18.4,cfg),(0,0))
        self.assertEqual(a.values(24,cfg)[1],0)
        for t in (25.,25.2,25.4):a.observe("carried",t,cfg.delay)
        self.assertEqual(a.values(26,cfg),(0,0))
        for t in (30.,30.2,30.4):a.observe("hooked",t,cfg.delay)
        for t in (31.,31.2,31.4):a.observe("dead",t,cfg.delay)
        self.assertEqual(a.values(32,cfg),(0,0))
        self.assertFalse(a.armed)

    def test_exact_capture_transition_not_confirmation_or_processing_time(self):
        cfg=TimerSettings(ds=True,endurance=True)
        s=Slot()
        for t in (10,10.15,10.3,10.45):s.observe("hooked",t,cfg.delay)
        self.assertFalse(s.observe("injured",10.60,cfg.delay))
        self.assertFalse(s.observe("free",10.75,cfg.delay))
        self.assertTrue(s.observe("injured",10.90,cfg.delay))
        self.assertAlmostEqual(s.ds_start,10.525)
        self.assertAlmostEqual(s.end_start,10.525)
        self.assertAlmostEqual(s.values(11.25,cfg)[0],59.275)
        self.assertAlmostEqual(s.values(11.25,cfg)[1],9.275)
        self.assertAlmostEqual(s.values(20.525,cfg)[1],0)

    def test_unknown_transition_and_duplicate_frames_are_conservative(self):
        s=Slot()
        for t in (10,10.2,10.4):s.observe("hooked",t,0.)
        s.observe(None,10.6,0.)
        s.observe("free",10.8,0.)
        s.observe("free",10.8,0.) # same frame must not count twice
        self.assertFalse(s.observe("free",11.,0.))
        self.assertTrue(s.observe("injured",11.2,0.))
        self.assertAlmostEqual(s.ds_start,10.8)

    def test_recovery_endurance_uses_capture_time_and_does_not_restart_ds(self):
        cfg=TimerSettings(ds=True,endurance=True)
        s=Slot()
        def feed(state,times):
            return [s.observe(state,t,0.,revive_endurance=True) for t in times]
        feed("hooked",(10,10.15,10.3))
        feed("injured",(11,11.15,11.3))
        ds=s.ds_start
        feed("downed",(13,13.15,13.3))
        self.assertEqual(s.end_start,0)
        self.assertEqual(feed("injured",(13.45,13.6,13.75)),[False,False,True])
        self.assertEqual(s.ds_start,ds)
        self.assertEqual(s.end_source,"revive")
        self.assertAlmostEqual(s.end_start,13.375)
        self.assertAlmostEqual(s.values(13.75,cfg)[1],9.625)
        cfg.revive_endurance=False
        self.assertEqual(s.values(14,cfg)[1],0)
        cfg.revive_endurance=True
        feed("downed",(15,15.15,15.3))
        self.assertEqual(s.values(16,cfg)[1],0)
        feed("injured",(16,16.15,16.3))
        self.assertGreater(s.values(17,cfg)[1],0)
        s.reset()
        self.assertEqual(s.values(17,cfg),(0,0))

    def test_recovery_rejects_carry_free_stale_and_disabled(self):
        for intermediate,enabled in (("carried",True),("free",True),("dead",True),
                                    ("hooked",True),(None,True),("injured",False)):
            with self.subTest(intermediate=intermediate,enabled=enabled):
                s=Slot()
                for t in (10,10.2,10.4):s.observe("downed",t,0.,revive_endurance=enabled)
                # A carry observation alone invalidates the potential recovery.
                times=(11,) if intermediate in ("carried","hooked","dead") else (11,11.2,11.4)
                for t in times:s.observe(intermediate,t,0.,revive_endurance=enabled)
                for t in ((16,16.2,16.4) if intermediate is None else (12,12.2,12.4)):
                    s.observe("injured",t,0.,revive_endurance=enabled)
                self.assertEqual(s.end_start,0)
                self.assertEqual(s.ds_start,0)

    def test_recovery_auto_profile_with_builtin_timeline_references(self):
        from dbd_tracker.timeline_hud import references
        refs=references()
        def obs(state):
            return HudObservation(refs[state][0],False,True)
        with tempfile.TemporaryDirectory() as d:
            c=TimerController(Mock(),Path(d),lambda:None)
            c.settings.endurance=True;c.settings.ds=True
            c.settings.profiles["killer"]=suggested_profile()
            c.settings.profiles["survivor"]=HudProfile.from_box((90,240,146,506),1920,1080)
            for t in (10,10.15,10.3):
                c._observe({"killer":[obs("free"),obs("downed"),obs("free"),obs("free")],
                            "survivor":[None]*4},t)
            self.assertEqual(c.active,"killer")
            self.assertTrue(c._has_active_timer(10.3))
            for t in (10.45,10.6,10.75):
                c._observe({"killer":[obs("free"),obs("injured"),obs("free"),obs("free")]},t)
            self.assertAlmostEqual(c.slots["killer"][1].values(10.75,c.settings)[1],9.625)
            self.assertEqual(c.slots["killer"][1].ds_start,0)
            self.assertTrue(all(s.end_start==0 for i,s in enumerate(c.slots["killer"]) if i!=1))
            c.finish_match()
            self.assertFalse(c._has_active_timer(11))
            c.close()

    def test_default_migration_and_signed_offset(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"settings.json"
            p.write_text(json.dumps({"delay":2,"ds":True}))
            self.assertEqual(TimerSettings.load(p).delay,0.)
            self.assertTrue(TimerSettings.load(p).revive_endurance)
            cfg=TimerSettings(revive_endurance=False);cfg.save(p)
            self.assertFalse(TimerSettings.load(p).revive_endurance)
            p.write_text(json.dumps({"delay":1.5}))
            self.assertEqual(TimerSettings.load(p).delay,1.5)
            cfg=TimerSettings(delay=2.);cfg.save(p)
            self.assertEqual(TimerSettings.load(p).delay,2.)
            cfg.delay=-.4;cfg.save(p)
            self.assertEqual(TimerSettings.load(p).delay,-.4)

    def test_queued_capture_preserves_capture_time(self):
        with tempfile.TemporaryDirectory() as d:
            c=TimerController(Mock(),Path(d),lambda:None)
            c.results.put((c.generation,{"killer":[None]*4},"",10.))
            with patch("dbd_tracker.hook_timers.time.monotonic",return_value=10.6),patch.object(c,"_observe") as obs:
                c.tick()
                obs.assert_called_once_with({"killer":[None]*4},10.)
            c.results.put((c.generation,{"killer":[None]*4},"",9.))
            with patch("dbd_tracker.hook_timers.time.monotonic",return_value=11.),patch.object(c,"_observe") as obs:
                c.tick();obs.assert_not_called()

    def test_unknown_and_unconfirmed_frames_never_trigger(self):
        s=Slot()
        for t in (1.,1.2,1.4):s.observe("hooked",t,2)
        s.observe(None,8,2)
        for t in (9.,9.2,9.4):self.assertFalse(s.observe("free",t,2))
        self.assertEqual(s.ds_start,0)

    def test_auto_profile_and_reset(self):
        with tempfile.TemporaryDirectory() as d:
            c=TimerController(Mock(),Path(d),lambda:None)
            c.settings.ds=True
            c.settings.profiles["killer"]=HudProfile.from_box((80,400,136,666),1920,1080)
            c.settings.profiles["survivor"]=HudProfile.from_box((90,240,146,506),1920,1080)
            c.settings.references["hooked"]=[vector(0).tolist()]
            c.settings.references["free"]=[vector(1).tolist()]
            for t in (10.,10.2,10.4):
                c._observe({"killer":[vector(0),vector(1),vector(1),vector(1)],
                            "survivor":[vector(2)]*4},t)
            self.assertEqual(c.active,"killer")
            for t in (11.,11.2,11.4):c._observe({"killer":[vector(1)]*4},t)
            self.assertAlmostEqual(c.slots["killer"][0].values(13.4,c.settings)[0],57.3)
            self.assertEqual(c.slots["killer"][1].values(13.4,c.settings),(0,0))
            c.finish_match();self.assertIsNone(c.active)
            self.assertEqual(c.slots["killer"][0].values(14,c.settings),(0,0))
            c.close()

    def test_discovery_without_calibration_and_render_all_four_slots(self):
        from types import SimpleNamespace
        from dbd_tracker.timeline_hud import references
        refs=references()
        def obs(state):
            return HudObservation(refs[state][0],False,True,(state,.96))
        profile=suggested_profile()
        game=SimpleNamespace(bbox=(0,0,1920,1080))
        for index in range(4):
            with self.subTest(index=index),tempfile.TemporaryDirectory() as d:
                c=TimerController(Mock(),Path(d),lambda:game)
                c.settings.ds=c.settings.endurance=True
                c.worker=Mock();c.worker.is_alive.return_value=True
                c.window=Mock();c.window.visible=False
                c.phase=lambda:"lobby" # phase detector can lag behind verified live HUD
                hook=[obs("free") for _ in range(4)];hook[index]=obs("hooked")
                freed=[obs("free") for _ in range(4)];freed[index]=obs("injured")
                with patch("dbd_tracker.hook_timers.sys.platform","win32"),patch("dbd_tracker.hook_timers.time.monotonic") as clock:
                    for t in (10.,10.2,10.4):
                        c.results.put((c.generation,{"survivor":hook},"",t,("survivor",profile)))
                        clock.return_value=t;c.tick()
                    self.assertEqual(c.active,"survivor")
                    self.assertTrue(c.slots["survivor"][index].armed)
                    for t in (11.,11.2,11.4):
                        c.results.put((c.generation,{"survivor":freed},"",t))
                        clock.return_value=t;c.tick()
                    self.assertTrue(c.window.show.called)
                    values=c.window.show.call_args.args[1]
                    self.assertTrue(values[index][0] and values[index][1])
                    self.assertTrue(all(row[:2]==(None,None) for j,row in enumerate(values) if j!=index))
                    self.assertEqual(c.settings.profiles,{}) # automatic geometry is not a manual calibration
                    c.phase=lambda:"results";clock.return_value=12.;c.tick()
                    self.assertIsNone(c.active);c.window.hide.assert_called()

    def test_discovery_requires_objective_confirmation(self):
        from dbd_tracker.timeline_hud import references
        refs=references()
        profile=suggested_profile()
        image=Image.new("RGB",(1920,1080),"black")
        observation=HudObservation(refs["free"][0],True,False,("free",.97))
        with tempfile.TemporaryDirectory() as d:
            c=TimerController(Mock(),Path(d),lambda:None)
            with patch("dbd_tracker.hook_timers.timer_icon",return_value=observation),patch("dbd_tracker.timeline_hud.hud_objectives",return_value=(None,None,None)):
                self.assertIsNone(c._discover_profile(image,(0,0,1920,1080),(0,0,1920,1080),{}))
            with patch("dbd_tracker.hook_timers.timer_icon",return_value=observation),patch("dbd_tracker.timeline_hud.hud_objectives",return_value=("generator",None,"killer")):
                self.assertEqual(c._discover_profile(image,(0,0,1920,1080),(0,0,1920,1080),{"killer":profile})[:2],("killer",profile))

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires desktop")
    def test_native_timer_settings_and_preview(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker.hook_timer_view import open_timers
        from dbd_tracker.hook_timer_window import TimerWindow
        from dbd_tracker import desktop_theme as theme
        root=tk.Tk()
        try:
            theme.apply_theme(root);root.geometry("950x630")
            with tempfile.TemporaryDirectory() as d:
                c=TimerController(root,Path(d),lambda:None)
                p=open_timers(root,c,"ru");p.pack(fill="both",expand=True);root.update()
                def walk(w):
                    for ch in w.winfo_children():yield ch;yield from walk(ch)
                self.assertTrue(any(isinstance(w,ttk.Button) and w.cget("text")=="Снимок HUD (3 с)" and w.winfo_ismapped() for w in walk(p)))
                window=TimerWindow(root)
                window.show([(100,100+65*i,48) for i in range(4)],[(48,5),(0,0),(0,0),(0,0)],100,90)
                root.update()
                self.assertTrue(window.visible)
                self.assertGreater(len(window.canvas.find_all()),5)
                window.hide();self.assertFalse(window.visible)
                window.destroy();p.destroy();c.close()
        finally:root.destroy()
