import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

from PIL import Image, ImageDraw
from dbd_tracker.template_calibration import TemplateCalibration
from dbd_tracker.lobby_streamers import LobbyOCR, StreamerController, Line, Characters, _normalized_box
from dbd_tracker.capture_broker import CaptureCancelled
from dbd_tracker.capture.adapter import CaptureAdapter
from dbd_tracker.capture.window_manager import Selection, WindowStatus
from dbd_tracker.capture.frame import WindowTarget


class IndependentLobbyTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/"calibration.json"
        self.cal=TemplateCalibration(self.path)
        self.size=(2560,1440)

    def test_independent_rectangle_replaces_old_transform_without_moving_other_slots(self):
        for role in ("killer","survivor"):
            name="lobby-"+role
            key=f"lobby.{role}.nick.1"
            self.cal.save_template(name,self.size,0,0,1,{key:(3,4)})
            before=self.cal.frozen()
            boxes=self.cal.lobby_rectangles(name,self.size)
            l,t,r,b=boxes[key]
            boxes[key]=(l-7,t+3,r+6,b+20)
            self.cal.save_lobby_rectangles(name,self.size,boxes)
            after=TemplateCalibration(self.path)
            self.assertFalse(after.error)
            self.assertEqual(after.lobby_rectangles(name,self.size),boxes)
            self.assertEqual(before.box(key,self.size),(l,t,r,b))
            self.assertEqual(after.box(key,self.size),boxes[key])
            for k in boxes:
                if k!=key:self.assertEqual(after.box(k,self.size),before.box(k,self.size))

    def test_reject_malformed_independent_rectangles_without_losing_previous_calibration(self):
        name="lobby-survivor"
        self.cal.save_template(name,self.size,0,0,1)
        original=self.path.read_bytes()
        boxes=self.cal.lobby_rectangles(name,self.size)
        key=next(iter(boxes))
        for changed in ((-1,0,20,20),(2,2,2,4),(0,0,100,1500)):
            with self.assertRaises(ValueError):
                self.cal.save_lobby_rectangles(name,self.size,{**boxes,key:changed})
        with self.assertRaises(ValueError):
            self.cal.save_lobby_rectangles(name,self.size,{key:boxes[key]})
        self.assertEqual(self.path.read_bytes(),original)

    def test_exact_nickname_crop_is_used_for_each_differently_sized_slot(self):
        self.cal.save_template("lobby-survivor",self.size,0,0,1)
        boxes=self.cal.lobby_rectangles("lobby-survivor",self.size)
        for i,(key,(l,t,r,b)) in enumerate(boxes.items()):
            boxes[key]=(l+i,t+i,r-i*2,b+i*3)
        self.cal.save_lobby_rectangles("lobby-survivor",self.size,boxes)
        image=Image.new("RGB",self.size,"black")
        draw=ImageDraw.Draw(image)
        for l,t,r,b in boxes.values():
            for x in range(l+4,r-5,9):draw.rectangle((x,t+8,x+2,b-8),fill="white")
        ocr=LobbyOCR.__new__(LobbyOCR);ocr.calibration=self.cal;ocr.language="en"
        zones=[_normalized_box(b,self.size) for b in boxes.values()]
        ocr.read_zone=Mock(side_effect=AssertionError("No general detector"))
        ocr.read_template_lines=Mock(side_effect=lambda im,slots,cat:[[Line(("Me","OtherOne","OtherTwo","OtherThree")[zones.index(z)],.99,z)] for z in (_normalized_box(b,self.size) for b in slots)])
        ok,players=ocr.scan(image,Characters({}),"Me")
        self.assertTrue(ok)
        self.assertEqual({p.nickname for p in players},{"OtherOne","OtherTwo","OtherThree"})
        self.assertEqual(ocr.read_template_lines.call_args.args[1],list(boxes.values()))
        ocr.read_zone.assert_not_called()


class CaptureRecoveryTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.game=WindowTarget(1,2,(0,0,1920,1080))
        self.selection=Selection(WindowStatus.AVAILABLE,self.game)
        self.broker=Mock()
        self.c=StreamerController(Mock(),folder.name,lambda:self.game,lambda:False,{},lambda:"Me",capture_broker=self.broker,
            foreground=lambda g:self.selection.is_foreground)
        self.c.settings.enabled=True;self.c.settings.background_capture=True
        self.c.game=self.game;self.c.ocr=Mock();self.c.ocr_language="en"
        self.c.scan_worker=Mock();self.c.scan_worker.is_alive.return_value=True

    def tick(self,now):
        with patch("dbd_tracker.lobby_streamers.sys.platform","win32"),patch("dbd_tracker.lobby_streamers.time.monotonic",return_value=now):
            self.c.tick()

    def test_foreground_missing_frame_reports_wait_instead_of_silent_cancellation(self):
        self.broker.capture.side_effect=CaptureCancelled("No fresh game frame")
        self.c._scan(self.c.generation,self.game,"en")
        self.assertEqual(self.c.messages.get_nowait()[0],"frame_wait")

    def test_wait_persists_until_actual_capture_and_recovers(self):
        self.c.messages.put(("frame_wait",self.c.generation))
        self.tick(100.)
        self.assertTrue(self.c.frame_wait)
        self.c.messages.put(("captured",self.c.generation,101.))
        self.tick(101.)
        self.assertFalse(self.c.frame_wait)
        self.assertNotEqual(self.c.status,"frame_wait")

    def test_background_unavailable_does_not_start_repeated_capture(self):
        self.selection=Selection(WindowStatus.BACKGROUND,self.game)
        self.broker.background_ready.return_value=False
        self.c.scan_worker.is_alive.return_value=False
        self.c.window_capture=Mock(side_effect=CaptureCancelled("No fresh game frame"))
        with patch("dbd_tracker.lobby_streamers.threading.Thread") as worker:
            self.tick(100.)
        worker.assert_not_called()
        self.assertEqual(self.c.status,"background_unavailable")

    def test_adapter_distinguishes_background_allowed_from_paused_or_minimized(self):
        adapter=CaptureAdapter(SimpleNamespace(selection=lambda:self.selection))
        self.selection=Selection(WindowStatus.AVAILABLE,self.game,foreground=False)
        self.assertTrue(adapter.background_ready(self.game))
        for status in (WindowStatus.BACKGROUND,WindowStatus.MINIMIZED):
            self.selection=Selection(status,self.game)
            self.assertFalse(adapter.background_ready(self.game))

    def test_slow_svg_ocr_submits_only_revalidated_fresh_frame_to_state_bridge(self):
        from dbd_tracker.streamer_journal import Observation
        from dbd_tracker.lobby_streamers import Player
        from dbd_tracker.game_state.observations import FrameStamp,FrameTime
        c=self.c
        c.calibration=SimpleNamespace(svg_templates=True,boxes=lambda *_:((0,0,100,30),)*4)
        at=[100.]
        image=Image.new("RGB",(1920,1080))
        first=FrameTime(FrameStamp("first",1,1,100.))
        fresh=FrameTime(FrameStamp("fresh",1,2,109.))
        self.broker.capture.side_effect=[(image,False,first),(image,False,fresh)]
        rows=[Observation("Me","","self",.99,(.1,.1,.2,.13)),Observation("Peer","","candidate",.99,(.3,.1,.4,.13))]
        def scan(image,cat,nick,audit):
            at[0]=109.
            c.ocr.on_controls()
            audit.extend(rows)
            return True,[Player("","Peer",rows[1].box)]
        c.ocr.scan.side_effect=scan
        c.ocr.lobby_role="survivor";c.ocr.gate_reason="lobby"
        c._track_label=lambda previous,current,o,*a,**kw:o
        with patch("dbd_tracker.lobby_streamers.time.monotonic",side_effect=lambda:at[0]):
            c._scan(c.generation,self.game,"en")
        messages=[]
        while not c.messages.empty():messages.append(c.messages.get_nowait())
        controls=[m[2] for m in messages if m[0]=="lobby_controls"]
        self.assertEqual(controls,[fresh])
        result=next(m for m in messages if m[0]=="scan")
        self.assertEqual(result[6],fresh)
        self.assertEqual(result[7],first)

    def test_negative_lobby_observation_updates_status_before_phase_confirmation(self):
        c=self.c
        c.clear()
        c.phase=lambda:"unknown"
        c.state_bridge=Mock()
        c.state_bridge.valid_lobby.return_value=False
        c.messages.put(("scan",c.generation,False,[],[],"lobby_role",100.))
        self.tick(100.1)
        self.assertEqual(c.journal.reason,"lobby_role")
        self.assertEqual(c.journal.processed_count,1)

    def test_two_confirmed_distinct_ocr_frames_schedule_twitch_without_self_or_anonymous(self):
        from dbd_tracker.game_state.engine import GameStateEngine
        from dbd_tracker.game_state.adapters import StateBridge
        from dbd_tracker.game_state.models import CaptureHealth
        from dbd_tracker.game_state.observations import FrameStamp,FrameTime
        from dbd_tracker.streamer_journal import Observation
        from dbd_tracker.lobby_streamers import Player
        c=self.c
        at=[100.]
        engine=GameStateEngine(clock=lambda:at[0])
        engine.set_capture(CaptureHealth.RUNNING,1)
        bridge=StateBridge(engine);c.state_bridge=bridge;c.phase=bridge.current
        c.calibration=SimpleNamespace(svg_templates=True,boxes=lambda *_:((0,0,100,30),)*4)
        c.network_worker=Mock();c.network_worker.is_alive.return_value=False
        c.window=Mock();c.window.show.return_value=0
        c.visual_worker=Mock();c.visual_worker.is_alive.return_value=True
        c._selected_resolver=Mock(return_value=Mock())
        c.ocr.lobby_role="survivor";c.ocr.gate_reason="lobby"
        rows=[Observation("Me","","self",.99,(.1,.1,.2,.13)),Observation("Peer","","candidate",.99,(.3,.1,.4,.13)),Observation("Anonymous","","anonymous",.99,(.5,.1,.6,.13))]
        def scan(image,cat,nick,audit):
            c.ocr.on_controls();audit.extend(rows);return True,[Player("","Peer",rows[1].box)]
        c.ocr.scan.side_effect=scan
        for index in range(1,4):
            at[0]=100.+index
            stamp=FrameTime(FrameStamp(str(index),1,index,at[0]))
            self.broker.capture.return_value=(Image.new("RGB",(1920,1080)),False,stamp)
            with patch("dbd_tracker.lobby_streamers.time.monotonic",side_effect=lambda:at[0]):
                c._scan(c.generation,self.game,"en")
                with patch("dbd_tracker.lobby_streamers.threading.Thread") as worker:
                    self.tick(at[0])
                    if index==1:
                        self.assertEqual(c.journal.reason,"confirming_lobby")
                        self.assertFalse(c.journal.active)
                        self.assertEqual({row.nickname for row in c.journal.rows},{"Me","Peer","Anonymous"})
                    if index<3:c._selected_resolver.assert_not_called()
                    else:
                        c._selected_resolver.assert_called_once()
                        self.assertEqual(worker.call_args.kwargs["target"],c._lookup)
                        self.assertEqual(set(worker.call_args.kwargs["args"][1]),{"Peer"})
        self.assertEqual(c.journal.role,"survivor")
        self.assertEqual({row.nickname:row.state for row in c.journal.rows},{"Me":"self","Peer":"checking","Anonymous":"anonymous"})


class LobbyEditorTests(unittest.TestCase):
    def test_each_rectangle_moves_and_resizes_and_non_lobby_scale_remains(self):
        import tkinter as tk
        from dbd_tracker.template_calibration_view import CalibrationPage
        try:root=tk.Tk()
        except tk.TclError:self.skipTest("Tk display unavailable")
        self.addCleanup(root.destroy)
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root.geometry("1200x900")
        store=TemplateCalibration(Path(folder.name)/"calibration.json")
        page=CalibrationPage(root,store,Mock(),Mock(),"en")
        page.pack(fill="both",expand=True);root.update()
        page.set_image(Image.new("RGB",(2560,1440)));root.update()
        self.assertFalse(page.scale_controls.winfo_ismapped())
        self.assertFalse(hasattr(page,"individual_button"))
        before=dict(page.rectangles)
        key=next(iter(before));l,t,r,b=before[key]
        def point(x,y):
            return SimpleNamespace(x=round(page.offset[0]+x*page.draw_scale),y=round(page.offset[1]+y*page.draw_scale))
        p=point((l+r)/2,(t+b)/2)
        page.press(p);page.move(SimpleNamespace(x=p.x+12,y=p.y-5));page.drag=None
        moved=page.rectangles[key]
        self.assertNotEqual(moved,before[key])
        self.assertEqual((moved[2]-moved[0],moved[3]-moved[1]),(r-l,b-t))
        p=point(moved[2],moved[3]);page.press(p)
        page.move(SimpleNamespace(x=p.x+7,y=p.y+6));page.drag=None
        resized=page.rectangles[key]
        self.assertGreater(resized[2]-resized[0],r-l)
        self.assertGreater(resized[3]-resized[1],b-t)
        self.assertEqual({k:v for k,v in page.rectangles.items() if k!=key},{k:v for k,v in before.items() if k!=key})
        current=dict(page.rectangles);page.wheel(SimpleNamespace(delta=120))
        self.assertEqual(page.rectangles,current)
        page.save()
        self.assertEqual(store.lobby_rectangles("lobby-killer",(2560,1440)),current)
        page.select.current(3);page.select_template();root.update()
        self.assertTrue(page.scale_controls.winfo_ismapped())
