import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageEnhance
from dbd_tracker.timeline_hud import hook_skull_shape, classify_state, chase_marker, activity


class HudDisambiguationTests(unittest.TestCase):
    def glyph(self, kind):
        im=Image.new("RGB",(36,36),"#202020")
        d=ImageDraw.Draw(im)
        if kind=="hooked":
            d.line([(27,3),(23,7),(22,13),(21,21),(18,29),(12,31),(7,28),(7,23)],fill="white",width=3)
        else:
            d.ellipse((8,5,28,22),fill="white")
            d.rectangle((14,20,22,29),fill="white")
            d.ellipse((12,12,16,16),fill="#202020")
            d.ellipse((20,12,24,16),fill="#202020")
        return im

    def test_hook_and_skull_shape_at_different_brightness(self):
        for kind in ("hooked","sacrificed"):
            for factor in (1,.5,.25):
                self.assertEqual(hook_skull_shape(ImageEnhance.Brightness(self.glyph(kind)).enhance(factor)),kind)
        self.assertIsNone(hook_skull_shape(Image.new("RGB",(36,36),"#444444")))

    def test_hook_is_not_terminal_even_if_skull_reference_ranks_first(self):
        with patch("dbd_tracker.timeline_hud.references",return_value={"hooked":.87,"sacrificed":.94}), \
             patch("dbd_tracker.timeline_hud.score_bank",side_effect=lambda vec,bank:bank if isinstance(bank,float) else -1):
            self.assertEqual(classify_state(self.glyph("hooked"))[0],"hooked")
            self.assertEqual(classify_state(self.glyph("sacrificed"))[0],"sacrificed")

    def test_ambiguous_colored_portraits_cannot_become_hook_or_sacrifice(self):
        from dbd_tracker.hook_timers import HudObservation
        im=Image.new("RGB",(36,36),"#996c43")
        for wrong in ("hooked","sacrificed"):
            with patch("dbd_tracker.timeline_hud.references",return_value={wrong:.94}), \
                 patch("dbd_tracker.timeline_hud.score_bank",side_effect=lambda vec,bank:bank if isinstance(bank,float) else -1), \
                 patch("dbd_tracker.timeline_hud.classify_observation",return_value=(wrong,.94)):
                self.assertIsNone(classify_state(im,HudObservation(None,True,False))[0])

    def arms(self,colour):
        im=Image.new("RGB",(126,95),"#171717")
        d=ImageDraw.Draw(im)
        d.line([(30,10),(14,38),(18,69),(32,82)],fill=colour,width=5)
        d.line([(96,10),(112,38),(108,69),(94,82)],fill=colour,width=5)
        return im

    def test_obsession_brightening_and_end_without_scene_motion(self):
        h={}
        for colour in ("#888888","#999999","#eeeeee","#eeeeee","#888888"):
            self.assertFalse(chase_marker(self.arms(colour),h))
        self.assertTrue(h["obsession"])

    def test_obsession_requires_bilateral_motion_and_expires(self):
        h={}
        def moved(shift):
            im=Image.new("RGB",(126,95),"#171717")
            d=ImageDraw.Draw(im)
            points=[(30,10),(14+shift,38),(18+shift,69),(32,82)]
            d.line(points,fill="white",width=5)
            d.line([(126-x,y) for x,y in points],fill="white",width=5)
            return im
        results=[]
        for i,shift in enumerate((0,8,0,8)):
            h["at"]=i*.25
            results.append(chase_marker(moved(shift),h))
        self.assertEqual(results,[False,False,True,True])
        for i in range(4,13):
            h["at"]=i*.25
            result=chase_marker(moved(8),h)
        self.assertFalse(result)

    def test_circular_power_marker_is_not_chase(self):
        im=Image.new("RGB",(126,95),"#171717")
        ImageDraw.Draw(im).ellipse((19,4,107,91),outline="white",width=6)
        self.assertIsNone(chase_marker(im,{}))

    def test_inactive_portrait_and_uniform_activity_are_not_actions(self):
        im=Image.new("RGB",(126,95),"#171717")
        self.assertFalse(chase_marker(im,{}))
        self.assertIsNone(activity(Image.new("RGB",(40,40),"#171717")))

    def test_ambiguous_activity_needs_agreement_between_filters(self):
        refs={"activity_symbol_recover_dying":"recover","activity_symbol_repair":"repair"}
        def evaluate(second):
            def score(v,bank):
                return ({"recover":.805,"repair":.72} if v=="raw" else second).get(bank,-1) if isinstance(bank,str) else -1
            with patch("dbd_tracker.timeline_hud.references",return_value=refs), \
                 patch("dbd_tracker.timeline_hud.activity_shape",side_effect=["raw","detail"]), \
                 patch("dbd_tracker.timeline_hud.match_feature",return_value=None), \
                 patch("dbd_tracker.timeline_hud.score_bank",side_effect=score):
                return activity(Image.new("RGB",(40,40)))
        self.assertEqual(evaluate({"recover":.775,"repair":.74}),"recover_dying")
        self.assertIsNone(evaluate({"recover":.74,"repair":.80}))


if __name__=="__main__":
    unittest.main()
