import unittest
from PIL import Image, ImageDraw, ImageEnhance
from dbd_tracker.scoreboard_layout import height_normalized, locate, FIRST, PITCH_X, PITCH_Y
from dbd_tracker.tracker import refine_perk_candidate
from dbd_tracker.hook_timers import suggested_profiles

class ScoreboardLayoutTests(unittest.TestCase):
    def test_standard_rows_win_over_decorative_banner_grid_and_hidden_killer_perks(self):
        from unittest.mock import patch
        from dbd_tracker.scoreboard_layout import standard_row_structure
        image=Image.new("RGB",(2048,1148),"#45484a")
        draw=ImageDraw.Draw(image)
        for row in range(5):
            y=274+116*row
            draw.rectangle((65,y,1100,y+115),fill="#364148" if row<4 else "#642525")
            if row<4:
                # Low-contrast genuine icons, compared with much brighter
                # repetitive decoration on the right side of each row.
                for x in (242,299,357,414):
                    cy=y+80;draw.polygon([(x-23,cy),(x,cy-23),(x+23,cy),(x,cy+23)],fill="#4b4353")
            for j in range(4):
                x=730+j*57;cy=y+80
                draw.polygon([(x-24,cy),(x,cy-24),(x+24,cy),(x,cy+24)],fill="#e640fe")
            draw.line((65,y,1100,y),fill="#15171b",width=3)
        draw.line((65,854,1100,854),fill="#15171b",width=3)
        self.assertTrue(standard_row_structure(image))
        with patch("dbd_tracker.scoreboard_layout._search",side_effect=AssertionError("Do not follow banners")):
            layout=locate(image)
        self.assertTrue(layout.verified)
        self.assertEqual((layout.scale,layout.x,layout.y),(1.,0.,0.))
        self.assertFalse(standard_row_structure(Image.new("RGB",(2048,1148),"#45484a")))

    def test_bad_colour_transform_is_reviewed_at_text_row_coordinates(self):
        from unittest.mock import patch
        from dbd_tracker.scoreboard_layout import ScoreboardLayout
        from dbd_tracker.recognition.detectors.scoreboard import reader_layout
        image=Image.new("RGB",(2048,1148))
        shifted=ScoreboardLayout(.90,470,15,True)
        with patch("dbd_tracker.recognition.detectors.scoreboard._bands",side_effect=[(5,5,5,90),(2,1,1,30)]):
            self.assertEqual(reader_layout(image,shifted),ScoreboardLayout())
        with patch("dbd_tracker.recognition.detectors.scoreboard._bands",side_effect=[(5,5,5,90),(5,5,5,90)]):
            self.assertEqual(reader_layout(image,shifted),shifted)

    def test_dim_scoreboard_with_dividers_requires_heading(self):
        from dbd_tracker.recognition.detectors.scoreboard import ScoreboardEvidence
        from dbd_tracker.scoreboard_layout import ScoreboardLayout
        evidence=ScoreboardEvidence(ScoreboardLayout(verified=True),2,2,2,True)
        self.assertTrue(evidence.candidate)
        self.assertFalse(evidence.strong)
        self.assertFalse(evidence.accepts(None))
        self.assertTrue(evidence.accepts(True))
        self.assertFalse(evidence.accepts(False))

    def scene(self,width,scale,dx,dy,colour="#9b51b0"):
        im=Image.new("RGB",(width,1148),"#22282d")
        draw=ImageDraw.Draw(im)
        for i in range(5):
            for j in range(4):
                x=dx+scale*(FIRST[0]+j*PITCH_X)
                y=dy+scale*(FIRST[1]+i*PITCH_Y)
                r=24*scale
                draw.polygon([(x-r,y),(x,y-r),(x+r,y),(x,y+r)],fill=colour)
                draw.line([(x-5*scale,y),(x,y+7*scale),(x+5*scale,y)],fill="#dfdfdf",width=3)
        return im
    def test_scaled_and_translated_grids(self):
        for width,scale,dx,dy in ((1530,.72,40,160),(2048,1,0,0),(2750,1.15,25,-90),(2048,.85,90,75)):
            with self.subTest(width=width,scale=scale):
                layout=locate(self.scene(width,scale,dx,dy))
                self.assertTrue(layout.verified)
                self.assertAlmostEqual(layout.scale,scale,delta=.025)
                self.assertAlmostEqual(layout.x,dx,delta=15)
                self.assertAlmostEqual(layout.y,dy,delta=15)
    def test_resolution_brightness_contrast_matrix(self):
        cases=((540,.85,.5,.7),(720,.75,.55,.8),(1080,.85,.25,1),
               (1080,1,1,1),(1440,1.15,.5,.8),(2160,1.2,1,.7),
               (2160,.7,.25,1),(1080,1,.18,.6),(720,1.15,.5,1))
        for height,scale,brightness,contrast in cases:
            with self.subTest(height=height,scale=scale,brightness=brightness,contrast=contrast):
                image=self.scene(2048,scale,20,30).resize((round(height*16/9),height),Image.Resampling.LANCZOS)
                image=ImageEnhance.Contrast(image).enhance(contrast)
                image=ImageEnhance.Brightness(image).enhance(brightness)
                layout=locate(height_normalized(image))
                self.assertTrue(layout.verified)
                self.assertAlmostEqual(layout.scale,scale,delta=.025)
                self.assertAlmostEqual(layout.x,20,delta=15)
                self.assertAlmostEqual(layout.y,30,delta=15)

    def test_uniform_frames_never_verify(self):
        for height in (540,1080,2160):
            for shade in ("#000000","#23222c","#b1a3bf"):
                with self.subTest(height=height,shade=shade):
                    frame=Image.new("RGB",(round(height*16/9),height),shade)
                    self.assertFalse(locate(height_normalized(frame)).verified)

    def test_blank_and_letterbox(self):
        self.assertFalse(locate(Image.new("RGB",(2048,1148),"#22282d")).verified)
        original=self.scene(2048,1,0,0)
        canvas=Image.new("RGB",(2048,1348));canvas.paste(original,(0,100))
        result=height_normalized(canvas)
        self.assertAlmostEqual(result.width,2048,delta=40)
        self.assertTrue(locate(result).verified)
    def test_green_tier_grid(self):
        self.assertTrue(locate(self.scene(2048,.85,40,80,"#43884c")).verified)
    def test_hud_defaults_preserve_physical_scale(self):
        normal=suggested_profiles((0,0,1920,1080))
        wide=suggested_profiles((100,50,2660,1130))
        self.assertEqual(len(normal),5)
        for a,b in zip(normal,wide):
            for (x,y,d),(xx,yy,dd) in zip(a.centres((0,0,1920,1080)),b.centres((100,50,2660,1130))):
                self.assertAlmostEqual(x,xx-100)
                self.assertAlmostEqual(y,yy-50)
                self.assertAlmostEqual(d,dd)

    def test_detail_can_resolve_but_not_override_conflict(self):
        shape=[("Bond",.89),("Lithe",.88)]
        frame=[("Lithe",.89),("Bond",.88)]
        detail=[("Bond",.92),("Lithe",.82)]
        self.assertEqual(refine_perk_candidate(None,shape,frame,detail),"Bond")
        self.assertIsNone(refine_perk_candidate("Lithe",shape,frame,detail))
        self.assertIsNone(refine_perk_candidate(None,shape,frame,[("Bond",.92),("Lithe",.91)]))

    def test_non_perk_frames_rejected_without_rejecting_lower_tier_diamonds(self):
        from dbd_tracker.scoreboard_layout import non_perk_shape
        for color in ("#c4a123","#43884c","#9b51b0"):
            for shape in ("diamond","hex","square"):
                im=Image.new("RGB",(52,52),"#19212b");draw=ImageDraw.Draw(im)
                if shape=="diamond":draw.polygon([(26,2),(49,26),(26,49),(2,26)],fill=color)
                elif shape=="hex":draw.polygon([(26,7),(42,16),(42,36),(26,45),(10,36),(10,16)],fill=color)
                else:draw.rectangle((4,4,48,48),fill=color)
                draw.rectangle((20,20,30,30),fill="white")
                if shape=="diamond" or shape=="square" or color!="#9b51b0":
                    self.assertEqual(non_perk_shape(im),shape!="diamond",(color,shape))
