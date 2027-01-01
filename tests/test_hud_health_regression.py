"""Regression coverage without recorded game pixels or identifying data."""
import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw, ImageEnhance

from dbd_tracker.game_state.observations import FrameStamp
from dbd_tracker.game_state.portraits import PortraitValidator
from dbd_tracker.hook_timers import Slot, TimerSettings, core_box, HudObservation
from dbd_tracker.recognition.detectors.portraits import PortraitDetector
from dbd_tracker.recognition.observations import PortraitReading
from dbd_tracker.timeline import Observation, Recorder
from dbd_tracker.timeline_hud import classify_state


class HudHealthRegression(unittest.TestCase):
    def test_injury_reference_cannot_override_a_healthy_copper_portrait(self):
        image=Image.new("RGB",(96,96),(35,37,30));draw=ImageDraw.Draw(image)
        draw.ellipse((15,8,80,87),fill=(155,82,54))
        draw.ellipse((30,18,70,72),fill=(186,140,113))
        draw.line((15,73,80,29),fill=(151,100,66),width=5)
        from dbd_tracker.timeline_hud import injury_slash
        self.assertFalse(injury_slash(image))
        obs=HudObservation(None,True,False)
        with patch("dbd_tracker.timeline_hud.references",return_value={"injured":"injury","free":"face"}), \
             patch("dbd_tracker.timeline_hud.score_bank",side_effect=lambda _,bank:{"injury":.94,"face":.81}.get(bank,-1) if isinstance(bank,str) else -1), \
             patch("dbd_tracker.timeline_hud.classify_observation",return_value=("injured",.95)):
            self.assertEqual(classify_state(image,obs)[0],"free")
            draw.line((8,77,88,17),fill=(230,40,30),width=5)
            self.assertTrue(injury_slash(image))
            self.assertEqual(classify_state(image,obs)[0],"injured")
            self.assertIsNone(classify_state(Image.new("RGB",(96,96)),HudObservation(None,False,True))[0])

    def test_outer_ring_and_yellow_marker_do_not_create_injury(self):
        im=Image.new("RGB",(96,96),(22,29,33))
        draw=ImageDraw.Draw(im)
        draw.ellipse((22,14,74,81),fill=(124,87,64))
        draw.ellipse((27,20,70,66),fill=(168,119,92))
        draw.rectangle((32,37,39,42),fill=(54,36,25))
        draw.rectangle((55,37,62,42),fill=(54,36,25))
        draw.line((38,62,56,61),fill=(100,62,50),width=3)
        draw.ellipse((5,5,91,91),outline="white",width=8)
        detector=PortraitDetector()
        core=core_box((48,48,96))
        reading=detector.read(im.crop(core))
        self.assertEqual(reading.state,"free")
        self.assertFalse(hasattr(reading,"deep_wound"))
        for offset in (-4,2,8):
            draw.line((5,78+offset,91,15+offset),fill=(220,55,42),width=3)
        self.assertEqual(detector.read(im.crop(core)).state,"injured")

    def test_central_hook_can_override_blood_and_skull_similarity(self):
        image=Image.new("RGB",(48,48),"#222222")
        with patch("dbd_tracker.timeline_hud.references",return_value={"hooked":"hook","sacrificed":"skull"}), \
             patch("dbd_tracker.timeline_hud.score_bank",side_effect=lambda _,bank:{"hook":.82,"skull":.86}.get(bank,-1) if isinstance(bank,str) else -1), \
             patch("dbd_tracker.timeline_hud.classify_observation",return_value=(None,.86)), \
             patch("dbd_tracker.timeline_hud.central_hook_shape",return_value=True), \
             patch("dbd_tracker.timeline_hud.injury_slash",return_value=True):
            self.assertEqual(classify_state(image,HudObservation(None,False,True))[0],"hooked")

    def test_schematic_skull_with_paired_red_hollows_is_terminal_at_low_exposure(self):
        # Generic geometric test fixture, not a game artwork or captured HUD.
        im=Image.new("RGB",(90,90),(31,22,17));draw=ImageDraw.Draw(im)
        draw.ellipse((22,13,68,55),fill=(225,225,225))
        draw.rectangle((33,41,57,73),fill=(220,220,220))
        draw.ellipse((27,34,40,46),fill=(160,24,25))
        draw.ellipse((50,34,63,46),fill=(160,24,25))
        draw.rectangle((43,55,47,66),fill=(80,20,20))
        draw.rectangle((34,64,56,66),fill=(80,20,20))
        for exposure in (.5,1.,1.3):
            state,score=classify_state(ImageEnhance.Brightness(im).enhance(exposure))
            self.assertEqual(state,"dead");self.assertGreaterEqual(score,.90)
        # A pale disk without the paired cavities is not a confirmed death.
        disk=Image.new("RGB",(90,90),(31,22,17))
        ImageDraw.Draw(disk).ellipse((22,13,68,73),fill=(225,225,225))
        self.assertNotEqual(classify_state(disk)[0],"dead")

    def test_pickup_flashes_and_duplicate_frames_do_not_log_false_transitions(self):
        v=PortraitValidator();r=Recorder(managed=True,shared_portraits=True)
        r.begin(1.,match_id="test");timer=Slot()
        transitions=[];seq=0;ts=1.
        def feed(state,n=1):
            nonlocal seq,ts
            for _ in range(n):
                seq+=1;ts+=.2
                stamp=FrameStamp(str(seq),1,seq,ts)
                reads=(PortraitReading(state,.95),)+(PortraitReading("free",.95),)*3
                result=v.observe("test",stamp,"layout",reads)
                r.apply_portraits(result)
                for t in result.transitions:
                    if t.slot==0:
                        transitions.append(t.kind);timer.apply_confirmed(t,0.)
                self.assertIsNone(v.observe("test",stamp,"layout",reads))
        feed("free",2);feed("injured",2);feed("free",2)
        feed("injured",3);feed("downed",2)
        feed("injured",2);feed("carried",2);feed("hooked",2)
        self.assertEqual(timer.ds_start,0.)
        feed("injured",2);feed("injured",3)
        self.assertEqual(transitions,["observed","injured","downed","carried","hooked","unhook"])
        for name in ("injured","downed","carried","hooked","unhook"):
            self.assertEqual(sum(e.type==name for e in r.events),1)
        self.assertFalse(any(e.type in ("healed","released") for e in r.events))
        ds,endurance=timer.values(ts,TimerSettings(ds=True,endurance=True))
        self.assertGreater(ds,0.);self.assertGreater(endurance,0.)

    def test_live_portrait_is_retained_in_memory_through_hook_and_replaced_by_healthy(self):
        r=Recorder();r.begin(1.,"map")
        tile=b"x"*(40*42*3);other=b"y"*(40*42*3)
        def sample(now,state,data=None):
            r.observe(Observation(now,True,(state,"free","free","free"),confidence=(.95,)*4,portrait_tiles=(data,None,None,None)))
        sample(1.2,"injured",tile);sample(1.4,"injured",tile)
        self.assertEqual(r.portrait_tiles[0],tile)
        sample(2.,"hooked");sample(2.2,"hooked")
        self.assertEqual(r.portrait_tiles[0],tile)
        sample(3.,"free",other);sample(3.2,"free",other)
        self.assertEqual(r.portrait_tiles[0],other)
        self.assertTrue(all("portrait" not in e.payload for e in r.events))
        self.assertEqual(Recorder().portrait_tiles,[None]*4)
