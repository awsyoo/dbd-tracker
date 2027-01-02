"""Regression tests for calibrated HUD, TAB, F9 and overlay geometry."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

from PIL import Image, ImageDraw, ImageEnhance

from dbd_tracker.game_state.engine import GameStateEngine
from dbd_tracker.game_state.models import CaptureHealth as C, GamePhase as P
from dbd_tracker.game_state.observations import FrameStamp, FrameTime, Kind, Observation
from dbd_tracker.game_state.portraits import PortraitValidator
from dbd_tracker.recognition.detectors.portraits import PortraitDetector
from dbd_tracker.recognition.observations import PortraitReading
from dbd_tracker.storage.migrations import migrate
from dbd_tracker.storage.recognition_queue import RecognitionQueue, PersistentInbox, bind_live
from dbd_tracker.auto_record import ScoreboardSnapshot
from dbd_tracker.template_calibration import TemplateCalibration
from dbd_tracker.timeline import Observation as Hud, Recorder
from dbd_tracker.timeline_hud import injury_slash


class LiveFixes(unittest.TestCase):
    def test_tab_names_cannot_end_match_and_f9_keeps_map(self):
        now=[time.monotonic()]
        core=GameStateEngine(lambda:now[0])
        core.set_capture(C.RUNNING,1)
        seq=0
        def submit(kind, source, **kwargs):
            nonlocal seq
            seq+=1; now[0]+=.3
            frame=FrameStamp(str(seq),1,seq,now[0])
            core.observe(Observation(kind,frame,source,now[0],.95,**kwargs))
            return frame
        for _ in range(2):submit(Kind.PHASE,"phase",phase=P.MATCH)
        mid=core.snapshot().match_id
        for _ in range(2):submit(Kind.MAP,"map_tab",map_id="coaltower",map_exact=True)
        # No HUD for a prolonged TAB view. Even repeated roster OCR is not
        # a results screen or an independently verified lobby control.
        for _ in range(40):
            submit(Kind.PHASE,"phase",phase=P.UNKNOWN)
            submit(Kind.PHASE,"lobby_roster",phase=P.LOBBY)
        self.assertEqual(core.snapshot().match_id,mid)
        self.assertEqual(core.snapshot().phase,P.MATCH)
        frame=submit(Kind.SCOREBOARD,"scoreboard_watch",verified=True)
        owner=core.at_capture(FrameTime(frame))
        self.assertEqual((owner.match_id,owner.map_id),(mid,"coaltower"))
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"test.sqlite";migrate(path)
            q=RecognitionQueue(path);inbox=PersistentInbox(q)
            # The capture may be queued while the GUI is processing phase events.
            at=FrameTime(FrameStamp(frame.frame_id,1,frame.sequence,time.monotonic()))
            self.assertTrue(inbox.offer_manual(ScoreboardSnapshot(Image.new("RGB",(8,8)),at,owner.map_id,owner.match_id)))
            self.assertEqual(q.list()[0].map_id,"coaltower")
        for _ in range(2):submit(Kind.PHASE,"lobby_roster",phase=P.LOBBY)
        for _ in range(2):submit(Kind.PHASE,"phase",phase=P.MATCH)
        self.assertNotEqual(core.snapshot().match_id,mid)
        self.assertEqual(core.snapshot().session.map_id,"")
        self.assertEqual(core.at_capture(FrameTime(frame)).map_id,"coaltower")

    def test_map_backfills_already_bound_f9_job_without_cross_session_leak(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"test.sqlite";migrate(path);q=RecognitionQueue(path)
            mid,other=uuid4().hex,uuid4().hex
            stamp=FrameStamp("f",1,1,time.monotonic())
            one=q.enqueue(b"pixels",automatic=False,session_id=mid,stamp=stamp)
            two=q.enqueue(b"other",automatic=False,session_id=other,stamp=stamp)
            q.claim();q.record_result(one,"[]",True)
            bind_live(q,lambda at:(mid,"coaltower",True))
            self.assertEqual(q.get(one).map_id,"coaltower")
            self.assertIsNone(q.get(two).map_id)
            self.assertEqual(q.get(one).session_id,mid)
            q.fill_map(mid,"bloodlodge")
            self.assertEqual(q.get(one).map_id,"coaltower")

    def test_weak_healthy_fluctuations_do_not_log_heals(self):
        validator=PortraitValidator();r=Recorder(managed=True,shared_portraits=True)
        r.begin(1.,match_id="match");now=1.;seq=0
        def feed(state,count,strength=.95):
            nonlocal now,seq
            for _ in range(count):
                seq+=1;now+=.25
                frame=FrameStamp(str(seq),1,seq,now)
                result=validator.observe("match",frame,"hud",(PortraitReading(state,strength),)+(PortraitReading("free",.95),)*3)
                r.apply_portraits(result)
        feed("free",3);feed("injured",3)
        feed("free",12,.74) # false healthy runs >2s, but not sustained
        self.assertEqual(r.stable[0],"injured")
        feed("injured",3)
        feed("downed",2);feed("carried",2);feed("hooked",2)
        self.assertEqual([e.type for e in r.events if e.participant_id==0 and e.type in ("injured","downed","carried","hooked")],
                         ["injured","downed","carried","hooked"])
        self.assertFalse(any(e.type=="healed" for e in r.events))
        feed("injured",3);feed("free",10)
        self.assertEqual(sum(e.type=="healed" for e in r.events),1)

    def test_hud_pause_preserves_match_and_known_objective(self):
        v=PortraitValidator();r=Recorder(managed=True,shared_portraits=True)
        r.begin(1.,"coaltower",match_id="match")
        reads=(PortraitReading("injured",.95),)+(PortraitReading("free",.95),)*3
        for i in range(2):r.apply_portraits(v.observe("match",FrameStamp(str(i),1,i+1,1.2+i*.2),"hud",reads))
        r.gen=3
        r.observe(Hud(5.))
        self.assertEqual((r.id,r.status,r.gen,r.stable[0]),("match","recording",3,"injured"))
        self.assertTrue(r.gap);self.assertTrue(r.state_unknown[0])
        for i in range(2):r.apply_portraits(v.observe("match",FrameStamp(str(i+2),1,i+3,20.+i*.2),"hud",reads))
        self.assertFalse(r.gap)
        self.assertEqual(r.stable[0],"injured")
        self.assertFalse(any(e.type in ("healed","end","interrupted") for e in r.events))
        self.assertEqual(sum(e.type=="start" for e in r.events),1)

    def test_wide_retry_reads_only_the_confirmed_circle_and_overrides_false_healthy(self):
        d=PortraitDetector();d.read=Mock(side_effect=[PortraitReading("free",.8),PortraitReading("injured",.94)])
        roi=(50,50,150,150)
        def capture(box):
            self.assertTrue(roi[0]<=box[0]<box[2]<=roi[2] and roi[1]<=box[1]<box[3]<=roi[3])
            return Image.new("RGB",(box[2]-box[0],box[3]-box[1]))
        self.assertEqual(d.read_slot(capture,(100,100,100),wide=True).state,"injured")
        self.assertEqual(d.read.call_count,2)

    def test_exit_roi_can_move_without_changing_portraits_or_digit(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"calibration.json";s=TemplateCalibration(path);size=(2560,1440)
            s.save_template("match-hud",size,0,0,1)
            digit=s.box("hud.generators",size);portrait=s.box("hud.portrait.1",size)
            exit_before=s.box("hud.exit",size);hatch=s.box("hud.hatch",size)
            s.save_template("match-hud",size,0,0,1,{"hud.exit":(18,-9)})
            loaded=TemplateCalibration(path)
            self.assertEqual(loaded.box("hud.exit",size),tuple(x+(18 if i%2==0 else -9) for i,x in enumerate(exit_before)))
            self.assertEqual(loaded.box("hud.generators",size),digit)
            self.assertEqual(loaded.box("hud.portrait.1",size),portrait)
            self.assertEqual(loaded.box("hud.hatch",size),hatch)
            with self.assertRaises(ValueError):s.save_template("match-hud",size,0,0,1,{"hud.exit":(5000,0)})

    def test_slash_and_copper_color_at_different_exposures(self):
        for brightness in (.65,.85,1.,1.15):
            for shift in (-4,0,4):
                im=Image.new("RGB",(96,96),(35,37,30))
                d=ImageDraw.Draw(im);d.ellipse((15,8,80,87),fill=(155,82,54))
                d.ellipse((30,18,70,72),fill=(186,140,113))
                self.assertFalse(injury_slash(ImageEnhance.Brightness(im).enhance(brightness)))
                d.line((7,79+shift,89,17+shift),fill=(220,40,30),width=5)
                self.assertTrue(injury_slash(ImageEnhance.Brightness(im).enhance(brightness)))
