import math
import unittest
from unittest.mock import Mock

from dbd_tracker.hook_timer_window import draw_slot, slot_geometry, _pulse, PURPLE
from dbd_tracker.hook_timers import Slot, TimerFace, TimerSettings, timer_face


class HookTimerVisualTests(unittest.TestCase):
    def test_geometry_avoids_recognition_core(self):
        for d in (16,32,48,76,108):
            for scale in (70,100,130):
                with self.subTest(d=d,scale=scale):
                    x,y=150,100
                    radius,width,bx,by,badge,cx,shield=slot_geometry(x,y,d,scale)
                    self.assertGreater(radius-(width+2)/2,math.sqrt(2)*d*.31)
                    self.assertGreater(bx-badge-.5,x+d*.31)
                    self.assertLess(cx+shield+1,x-d*.31)
                    self.assertLess(by+badge,y+d*.75)

    def test_left_edge_never_moves_shield_into_portrait(self):
        for x in (8,20,35,50,100):
            _,_,_,_,_,cx,r=slot_geometry(x,100,76,130)
            if r>=3.5:
                self.assertGreaterEqual(cx-r-1,0)
                self.assertLess(cx+r+1,x-76*.31)

    def test_round_badges_and_separate_text(self):
        canvas=Mock()
        draw_slot(canvas,100,100,76,56,6,now=1)
        canvas.create_rectangle.assert_not_called()
        self.assertEqual([c.kwargs['text'] for c in canvas.create_text.call_args_list],['~56','6'])
        self.assertEqual(canvas.create_polygon.call_count,1)
        self.assertEqual(canvas.create_polygon.call_args.kwargs['fill'],'')
        self.assertEqual(canvas.create_arc.call_count,2)

    def test_pulse_only_during_last_three_seconds(self):
        self.assertEqual(_pulse(PURPLE,4,0),PURPLE)
        self.assertNotEqual(_pulse(PURPLE,2,0),_pulse(PURPLE,2,.2))

    def test_fade_natural_expiry_only(self):
        cfg=TimerSettings(ds=True,endurance=True)
        s=Slot()
        s.ds_start=s.end_start=10.
        ds,end=s.visual_values(20.1,cfg)
        self.assertEqual(ds.remaining,49.9)
        self.assertAlmostEqual(end.opacity,.5)
        self.assertEqual(end.remaining,0)
        self.assertIsNone(s.visual_values(20.21,cfg)[1])
        self.assertEqual(s.values(20.1,cfg)[1],0)
        s.end_start=0
        self.assertIsNone(s.visual_values(20.12,cfg)[1])
        cfg.ds=False
        self.assertEqual(s.visual_values(20.12,cfg),(None,None))

    def test_fade_keeps_other_timer_full_opacity(self):
        canvas=Mock()
        draw_slot(canvas,100,100,76,40,TimerFace(0.,.5))
        text=canvas.create_text.call_args_list
        self.assertNotIn('stipple',text[0].kwargs)
        self.assertEqual(text[1].kwargs['stipple'],'gray50')
        self.assertIsNone(timer_face(-.21))
