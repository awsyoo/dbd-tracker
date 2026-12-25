import tempfile
import json
from pathlib import Path
import os
import sys
import unittest
from unittest.mock import Mock,patch
import numpy as np
from PIL import Image,ImageDraw
from hook_timers import (HudProfile,TimerSettings,Slot,TimerController,descriptor,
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
            self.assertEqual([slot.values(13.4,c.settings) for slot in c.slots["killer"]],[(0,0),(60,10),(0,0),(0,0)])
            c.close()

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

    def test_hook_unhook_delay_independent_timers_and_cancel(self):
        cfg=TimerSettings(ds=True,endurance=True,delay=2)
        a,b=Slot(),Slot()
        for t in (10.,10.2,10.4):a.observe("hooked",t,cfg.delay)
        self.assertTrue(a.armed)
        for t in (11.,11.2):self.assertFalse(a.observe("free",t,cfg.delay))
        self.assertTrue(a.observe("free",11.4,cfg.delay))
        self.assertEqual(a.values(12,cfg),(0,0))
        self.assertEqual(a.values(13.4,cfg),(60,10))
        self.assertAlmostEqual(a.values(18.4,cfg)[0],55)
        self.assertEqual(b.values(18.4,cfg),(0,0))
        self.assertEqual(a.values(24,cfg)[1],0)
        for t in (25.,25.2,25.4):a.observe("carried",t,cfg.delay)
        self.assertEqual(a.values(26,cfg),(0,0))
        for t in (30.,30.2,30.4):a.observe("hooked",t,cfg.delay)
        for t in (31.,31.2,31.4):a.observe("dead",t,cfg.delay)
        self.assertEqual(a.values(32,cfg),(0,0))
        self.assertFalse(a.armed)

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
            self.assertEqual(c.slots["killer"][0].values(13.4,c.settings),(60,0))
            self.assertEqual(c.slots["killer"][1].values(13.4,c.settings),(0,0))
            c.finish_match();self.assertIsNone(c.active)
            self.assertEqual(c.slots["killer"][0].values(14,c.settings),(0,0))
            c.close()

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires desktop")
    def test_native_timer_settings_and_preview(self):
        import tkinter as tk
        from tkinter import ttk
        from hook_timer_view import open_timers
        from hook_timer_window import TimerWindow
        import desktop_theme as theme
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
