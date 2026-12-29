import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from types import SimpleNamespace
import numpy as np
from PIL import Image,ImageDraw
from dbd_tracker.hook_stage import read_hook_bar,BarReading,HookStageTracker,HookFace
from dbd_tracker.hook_timers import TimerController,TimerSettings,suggested_profile
from dbd_tracker.hook_timer_window import draw_slot,hook_badge_geometry

def image_bar(a,b,width=112,height=24,background=(164,150,119),color=(180,64,58)):
    im=Image.new("RGB",(width,height),background)
    draw=ImageDraw.Draw(im)
    for (x0,x1),fraction in zip(((.73,1.35),(1.39,2.01)),(a,b)):
        l=round((x0-.65)/1.47*width)
        r=round((x1-.65)/1.47*width)
        y0=round(height*.32);y1=round(height*.64)
        draw.rectangle((l,y0-1,r-1,y1+1),fill=(83,75,68))
        if fraction:
            n=max(1,round((r-l)*fraction))
            draw.rectangle((l,y0,l+n-1,y1),fill=color)
    return im

def series(clock,start,duration,base,speed=1.,step=.25,quant=.02,stage=1):
    for i in range(round(duration/step)+1):
        t=i*step
        value=max(0.,min(1.,round((base-t*speed/70)/quant)*quant))
        clock.observe(BarReading((value+(stage==1))/2,quant),start+t)

class HookStageTests(unittest.TestCase):
    def test_bar_reads_two_stages_and_scales(self):
        for w,h in ((75,16),(112,24),(150,32)):
            for a,b in ((1,1),(1,.6),(.6,1),(0,.7),(.35,0)):
                with self.subTest(w=w,a=a,b=b):
                    sample=read_hook_bar(image_bar(a,b,w,h))
                    self.assertIsNotNone(sample)
                    self.assertAlmostEqual(sample.fraction,(a+b)/2,delta=.035)

    def test_bar_rejects_background_and_invalid_fill(self):
        for color in ("red","grey","orange","black"):
            self.assertIsNone(read_hook_bar(Image.new("RGB",(112,24),color)))
        self.assertIsNone(read_hook_bar(image_bar(.45,.5)))
        self.assertIsNone(read_hook_bar(image_bar(0,0)))
        self.assertIsNotNone(read_hook_bar(image_bar(1,.4,color=(165,120,101))))
        self.assertIsNotNone(read_hook_bar(image_bar(.06,0)))

    def test_elapsed_uses_fraction_and_rate_not_hook_timestamp(self):
        clock=HookStageTracker()
        series(clock,10,8,.8,1.)
        face=clock.face(18)
        self.assertEqual(face.stage,1)
        self.assertTrue(face.measured)
        self.assertAlmostEqual(face.remaining,48,delta=4)
        self.assertFalse(face.paused)

    def test_half_speed_and_pause_resume(self):
        clock=HookStageTracker()
        series(clock,10,8,.7,.5)
        face=clock.face(18)
        self.assertTrue(face.measured)
        self.assertGreater(face.remaining,65)
        # no movement for long enough to disambiguate from pixel quantization
        base=clock.fraction
        series(clock,18.25,8,base,0.)
        face=clock.face(26.25)
        self.assertTrue(face.paused)
        self.assertAlmostEqual(face.remaining,base*70,delta=2)
        series(clock,26.5,8,base,1.)
        face=clock.face(34.5)
        self.assertFalse(face.paused)
        self.assertAlmostEqual(face.remaining,base*70-8,delta=5)

    def test_stage_change_penalty_and_missing_hud(self):
        clock=HookStageTracker()
        series(clock,10,3,.12,1.)
        clock.observe(BarReading(.49,.02),13.25)
        self.assertIsNone(clock.face(13.25))
        clock.observe(BarReading(.49,.02),13.5)
        self.assertEqual(clock.face(13.5).stage,2)
        self.assertAlmostEqual(clock.face(13.5).remaining,68.6)
        clock.observe(BarReading(.34,.02),14.)
        self.assertIsNone(clock.face(14))
        clock.observe(BarReading(.34,.02),14.25)
        self.assertAlmostEqual(clock.face(14.25).remaining,47.6)
        self.assertFalse(clock.face(14.25).measured)
        self.assertIsNone(clock.face(16))
        clock.observe(None,16)
        self.assertIsNone(clock.face(16))
        # no stale prediction after reappearance.
        clock.observe(BarReading(.2,.02),17)
        clock.observe(BarReading(.2,.02),17.25)
        self.assertAlmostEqual(clock.face(17.25).remaining,28)

    def test_ui_and_independent_setting(self):
        cfg=TimerSettings(hook_stage=True)
        self.assertTrue(cfg.enabled)
        self.assertFalse(TimerSettings().enabled)
        canvas=Mock()
        draw_slot(canvas,100,100,76,None,None,hook=HookFace(2,30,True,False,.5))
        texts=[c.kwargs['text'] for c in canvas.create_text.call_args_list]
        self.assertEqual(texts,["‖ ~30"])
        canvas.reset_mock()
        draw_slot(canvas,100,100,76,None,None,hook=HookFace(1,36,False,True,.52))
        self.assertEqual([c.kwargs['text'] for c in canvas.create_text.call_args_list],["~36"])

    def test_badge_is_outside_bar_and_has_text_padding(self):
        from dbd_tracker.hook_stage import bar_box
        for d in (24,42,76,108):
            for scale in (70,100,130):
                for h in (HookFace(1,8),HookFace(1,68),HookFace(2,599,True)):
                    x,y=120,100
                    left,cy,w,height,size,text=hook_badge_geometry(x,y,d,h,scale)
                    self.assertGreater(left,bar_box((x,y,d))[2]+1)
                    self.assertGreaterEqual(w,size*.78*len(text)+6)
                    self.assertGreater(height,size)
                    self.assertAlmostEqual(cy,y+d*.36)
                    canvas=Mock()
                    draw_slot(canvas,x,y,d,None,None,scale,hook=h,max_x=left+w-1)
                    canvas.create_text.assert_not_called()
                    draw_slot(canvas,x,y,d,None,None,scale,hook=h,max_x=left+w+2)
                    canvas.create_text.assert_called_once()
                    self.assertEqual(canvas.create_text.call_args.args,(left+w/2,cy))
                    self.assertEqual(canvas.create_line.call_count,2)

    def test_controller_only_uses_bar_for_confirmed_hook(self):
        def vec(i):
            v=np.zeros(128,dtype=np.float32);v[i]=1;return v
        with tempfile.TemporaryDirectory() as d:
            c=TimerController(Mock(),Path(d),lambda:None)
            c.settings.hook_stage=True;c.settings.profiles["killer"]=suggested_profile()
            c.settings.references["hooked"]=[vec(0).tolist()]
            c.settings.references["free"]=[vec(1).tolist()]
            for t in (10,10.2,10.4,10.6):
                c._observe({"killer":[(vec(0),BarReading(.8,.02))]+[(vec(1),BarReading(.8,.02))]*3},t)
            self.assertEqual(c.active,"killer")
            self.assertIsNotNone(c.slots["killer"][0].hook_clock.face(10.6))
            self.assertTrue(all(s.hook_clock.face(10.6) is None for s in c.slots["killer"][1:]))
            c._observe({"killer":[(vec(1),None)]*4},10.8)
            self.assertIsNone(c.slots["killer"][0].hook_clock.face(10.8))
            c.finish_match();c.close()

    def test_scan_reuses_one_capture_for_bars_and_portraits(self):
        from dbd_tracker.hook_stage import bar_box
        game=SimpleNamespace(bbox=(0,0,2048,1152))
        profile=suggested_profile()
        im=Image.new("RGB",(2048,1152),"#444444")
        x0,y0,x1,y1=bar_box(profile.centres(game.bbox)[1])
        im.paste(image_bar(1,.5,x1-x0,y1-y0),(x0,y0))
        broker=Mock()
        broker.capture.side_effect=lambda game,consumer,region,valid,**kw:(im.crop(region),True,10.)
        with tempfile.TemporaryDirectory() as d:
            c=TimerController(Mock(),Path(d),lambda:game,capture_broker=broker)
            c.settings.hook_stage=True
            c._scan(c.generation,game,{"killer":profile})
            _,result,error,at=c.results.get_nowait()
            self.assertEqual(error,"")
            self.assertEqual(at,10.)
            self.assertEqual(broker.capture.call_count,1)
            self.assertAlmostEqual(result["killer"][1][1].fraction,.75,delta=.035)
            self.assertIsNone(result["killer"][0][1])
            c.close()

class DimHookBarTests(unittest.TestCase):
    def test_dim_nearly_full_cell_and_missed_frame(self):
        # In the supplied 1440p clip the full cell covered 52 of 58 pixels.
        self.assertIsNotNone(read_hook_bar(image_bar(.90,.82,139,31,background=(42,48,50),color=(72,31,36))))
        clock=HookStageTracker()
        clock.observe(BarReading(.90,.02),10)
        clock.observe(BarReading(.90,.02),10.2)
        clock.observe(None,10.3)
        self.assertIsNotNone(clock.face(10.3))
        self.assertIsNone(clock.face(12))

    def test_confirmed_hook_without_bar_has_placeholder(self):
        canvas=Mock()
        draw_slot(canvas,100,100,76,None,None,hook=HookFace(0,None))
        self.assertEqual(canvas.create_text.call_args.kwargs["text"],"···")
