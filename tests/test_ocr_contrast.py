import unittest
from unittest.mock import Mock,patch
from PIL import Image,ImageDraw,ImageEnhance
import numpy as np
from dbd_tracker.digit_counter import counter_box,recognize_counter_robust
from dbd_tracker.timeline_hud import objective_descriptor,collapse_bar
from dbd_tracker.timeline_capture import digit_count,read_observation
from dbd_tracker.hook_timers import suggested_profile
from dbd_tracker.map_overlay import read_map_banner,read_end_label
from dbd_tracker.ocr_filters import local_text_contrast,filtered_bgr


class ContrastTests(unittest.TestCase):
    def test_brief_map_banner_exact_two_variants_not_fuzzy_or_conflicting(self):
        from dbd_tracker.map_overlay import read_map_banner_evidence
        from unittest.mock import Mock
        im=Image.new("RGB",(100,50))
        read=Mock(side_effect=[[("COAL TOWER",.98)],[("COAL TOWER",.95)]])
        self.assertEqual(read_map_banner_evidence(read,im),("coaltower",True))
        read=Mock(side_effect=[[("COAL TOWER",.98)],[("SHELTER WOODS",.95)]])
        self.assertEqual(read_map_banner_evidence(read,im),(None,False))
        read=Mock(side_effect=[[("COAL TOWER",.98)],[]])
        self.assertEqual(read_map_banner_evidence(read,im),("coaltower",False))

    def test_fading_banner_empty_raw_and_joined_realm(self):
        from dbd_tracker.map_overlay import read_map_banner_evidence
        im=Image.new("RGB",(100,50))
        read=Mock(side_effect=[[],[("COAL TOWER MACMILLAN ESTATE",.94)]])
        self.assertEqual(read_map_banner_evidence(read,im),("coaltower",True))
        read=Mock(side_effect=[[],[("MACMILLAN ESTATE",.99)]])
        self.assertEqual(read_map_banner_evidence(read,im),(None,False))
        read=Mock(side_effect=[[],[("COAL TOWER",.94)]])
        self.assertEqual(read_map_banner_evidence(read,im),("coaltower",False))

    def test_local_filter_preserves_neutral_strokes_and_does_not_invent_blank_text(self):
        im=Image.new("RGB",(120,30),(12,28,40))
        draw=ImageDraw.Draw(im)
        draw.rectangle((10,7,13,22),fill=(48,48,48))
        draw.rectangle((65,7,68,22),fill=(180,15,50))
        result=local_text_contrast(im)
        self.assertLess(result.getpixel((11,15)),result.getpixel((66,15)))
        self.assertEqual(result.size,im.size)
        self.assertEqual(local_text_contrast(Image.new("RGB",(80,30),"gray")).getextrema(),(255,255))
        bgr=filtered_bgr(np.asarray(im)[:,:,::-1])
        np.testing.assert_array_equal(bgr[:,:,0],np.asarray(result))

    def test_counter_geometry_and_neutral_agreement(self):
        self.assertAlmostEqual(sum(counter_box(100,100,100,"killer")[::2])/2,190)
        self.assertAlmostEqual(sum(counter_box(100,100,100,"survivor")[::2])/2,88)
        im=Image.new("RGB",(40,50))
        with patch("dbd_tracker.digit_counter.rank",side_effect=[[(.49,5),(.45,3)],[(.80,5),(.50,3)]]):
            self.assertEqual(recognize_counter_robust(im),5)
        with patch("dbd_tracker.digit_counter.rank",side_effect=[[(.49,5),(.45,3)],[(.80,3),(.50,5)]]):
            self.assertIsNone(recognize_counter_robust(im))
        self.assertIsNone(digit_count([("0",.99)]))
        self.assertIsNone(digit_count([("0",.99),("5",.99)]))

    def test_no_counter_ocr_without_visible_generator(self):
        rect=(0,0,1920,1080)
        p=suggested_profile()
        capture=lambda box:Image.new("RGB",tuple(max(1,round(box[i+2]-box[i])) for i in range(2)))
        for obj in (None,"exit","hatch"):
            ocr=Mock()
            with patch("dbd_tracker.timeline_capture.classify_state",return_value=("free",.95)),patch("dbd_tracker.timeline_capture.hud_objectives",return_value=(obj,None,None)),patch("dbd_tracker.timeline_capture.objective",return_value=None):
                obs,_,_=read_observation(1,rect,capture,ocr,[p],True,False,False,False,False,True)
                self.assertIsNone(obs.generators)
                ocr.read.assert_not_called()

    def test_dark_objective_and_collapse(self):
        im=Image.new("RGB",(60,60),(10,10,10))
        ImageDraw.Draw(im).rectangle((15,20,45,42),outline=(24,24,24),width=5)
        self.assertIsNotNone(objective_descriptor(im))
        self.assertIsNone(objective_descriptor(Image.new("RGB",(60,60),"#101010")))
        for color in ("#b0b0b0","#e22d19","#e8a323"):
            im=Image.new("RGB",(300,85),"#222222")
            ImageDraw.Draw(im).line((0,42,299,42),fill=color,width=2)
            self.assertTrue(collapse_bar(ImageEnhance.Brightness(im).enhance(.25)))
        self.assertFalse(collapse_bar(Image.new("RGB",(300,85),"#202020")))

    def test_map_and_end_retry_only_on_unresolved_text(self):
        im=Image.new("RGB",(120,50))
        read=Mock(side_effect=[[("Coa Tower",.56)],[("Coal Tower",.95)]])
        self.assertEqual(read_map_banner(read,im),"coaltower")
        read=Mock(return_value=[("Coal Tower",.99),("Blood Lodge",.98)])
        self.assertIsNone(read_map_banner(read,im));read.assert_called_once()
        read=Mock(return_value=[])
        self.assertFalse(read_end_label(read,im));read.assert_called_once()
        read=Mock(side_effect=[[("CONTlNUE",.65)],[("CONTINUE",.95)]])
        self.assertTrue(read_end_label(read,im))
