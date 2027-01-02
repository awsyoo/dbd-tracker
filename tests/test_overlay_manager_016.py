"""State-driven presentation must be independent of native failures and OCR."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dbd_tracker.game_state.models import Snapshot, Session, GamePhase as P
from dbd_tracker.overlays.manager import OverlayManager
from dbd_tracker.overlays.models import Context, Decision, Lifecycle as L, RenderFrame
from dbd_tracker.overlays.visibility import visibility
from dbd_tracker.overlays.components.map_overlay import MapComponent
from dbd_tracker.overlays.components.hook_timers import TimerComponent
from dbd_tracker.overlays.components.twitch_overlay import TwitchComponent
from dbd_tracker.map_overlay import OverlayController
from dbd_tracker.hook_timers import TimerController, suggested_profile
from dbd_tracker.lobby_streamers import Player, Settings
from dbd_tracker.streamer_journal import LobbyJournal, JournalRow


class FakeComponent:
    def __init__(self, name):
        self.name = name
        self.enabled = True
        self.ready = True
        self.preview = False
        self.count = None
        self.error = False
        self.key = 1

    def cancel_preview(self):
        self.preview = False

    def presented(self, count, error):
        self.count, self.error = count, error

    def plan(self, context):
        decision = visibility(self.name, context, enabled=self.enabled, preview=self.preview)
        if decision.state not in (L.VISIBLE, L.PREVIEW):
            return decision
        if not self.ready:
            return Decision(L.WAITING, "no_data")
        return Decision(decision.state, decision.reason, RenderFrame(("data",), self.key))


class FakeWindow:
    def __init__(self):
        self.show = Mock()
        self.hide = Mock()
        self.destroy = Mock()
        self.last_error = False


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.
        self.game = SimpleNamespace(bbox=(-1920, 0, 0, 1080))
        self.snapshot = Snapshot(phase=P.MENU)
        self.root = Mock()
        self.engine = SimpleNamespace(snapshot=lambda:self.snapshot)
        self.manager = OverlayManager(self.root, self.engine, lambda:self.game, clock=lambda:self.now)
        self.components = {}
        self.windows = {}
        for name in ("maps", "timers", "streamers"):
            c = FakeComponent(name)
            w = FakeWindow()
            self.components[name] = c
            self.windows[name] = w
            self.manager.register(name, c, lambda root, w=w:w)

    def state(self, phase):
        self.snapshot = Snapshot(phase=phase)
        self.manager.refresh()

    def test_visibility_matrix_and_focus_preserves_data(self):
        for phase in (P.MENU,P.SEARCH,P.LOADING,P.RESULTS):
            self.state(phase)
            self.assertTrue(all(not w.show.called for w in self.windows.values()))
        self.state(P.LOBBY)
        self.windows["streamers"].show.assert_called_once()
        self.state(P.MATCH_START)
        self.windows["streamers"].hide.assert_called_once()
        self.windows["maps"].show.assert_called_once()
        self.windows["timers"].show.assert_called_once()
        self.state(P.MATCH)
        self.windows["maps"].show.assert_called_once()  # unchanged layout
        self.game = None
        self.manager.refresh()
        self.assertEqual(self.manager.states["maps"].state,L.HIDDEN)
        self.game = SimpleNamespace(bbox=(-1920,0,0,1080))
        self.manager.refresh()
        self.assertEqual(self.windows["maps"].show.call_count,2)
        self.manager.toggle_visibility()
        self.assertEqual(self.manager.states["timers"].reason,"hotkey")
        self.manager.toggle_visibility()
        self.assertEqual(self.manager.states["timers"].state,L.VISIBLE)

    def test_new_native_process_cannot_reuse_old_match(self):
        old=Session("old",1.,1,1,map_id="coaltower")
        self.game=SimpleNamespace(bbox=(0,0,1920,1080),hwnd=1,pid=1)
        self.snapshot=Snapshot(phase=P.MATCH,session=old)
        self.manager.refresh()
        self.assertEqual(self.manager.states["maps"].state,L.VISIBLE)
        self.game=SimpleNamespace(bbox=(0,0,1920,1080),hwnd=2,pid=2)
        self.manager.refresh()
        self.assertEqual(self.manager.states["maps"].state,L.HIDDEN)
        self.snapshot=Snapshot(phase=P.MATCH,session=Session("new",20.,2,2))
        self.manager.refresh()
        self.assertEqual(self.manager.states["maps"].state,L.VISIBLE)

    def test_native_failure_is_isolated_and_recovers(self):
        w = self.windows["maps"]
        w.show.side_effect = [OSError("bad native window"), None]
        self.state(P.MATCH)
        self.assertEqual(self.manager.states["maps"].state,L.ERROR)
        self.assertEqual(self.manager.states["timers"].state,L.VISIBLE)
        w.destroy.assert_called_once()
        self.now += .5
        self.manager.refresh()
        self.assertEqual(self.manager.states["maps"].state,L.RECOVERING)
        self.now += .6
        self.manager.refresh()
        self.assertEqual(self.manager.states["maps"].state,L.VISIBLE)
        self.assertEqual(self.manager.diagnostics()["maps"]["recoveries"],1)

    def test_previews_work_without_game_and_are_cancelled_by_f10(self):
        self.game = None
        self.components["timers"].enabled = False
        self.components["timers"].preview = True
        self.manager.refresh()
        self.assertEqual(self.manager.states["timers"].state,L.PREVIEW)
        self.manager.toggle_visibility()
        self.assertFalse(self.components["timers"].preview)
        self.manager.toggle_visibility()
        self.assertEqual(self.manager.states["timers"].state,L.DISABLED)

    def test_close_cancels_schedule_and_destroys_windows(self):
        self.state(P.MATCH)
        self.manager.start()
        self.manager.close()
        self.root.after_cancel.assert_called_once()
        self.windows["timers"].destroy.assert_called_once()


class FastPhaseTests(unittest.TestCase):
    def test_phase_uses_english_until_optional_russian_model_is_available(self):
        from dbd_tracker.game_phase import PhaseController, Evidence
        from PIL import Image
        game=SimpleNamespace(bbox=(0,0,1920,1080))
        image=Image.new("RGB",(48,24))
        broker=Mock()
        broker.capture.return_value=(image,True,10.)
        reader=Mock()
        reader.read.return_value=[("READY",.99)]
        def probe(rect,capture,read,*args,**kwargs):
            self.assertEqual(read(image),[("READY",.99)])
            return Evidence("lobby")
        with TemporaryDirectory() as d:
            c=PhaseController(Mock(),Path(d),lambda:game,lambda:False,lambda:True,lambda:[],lambda:"ru",broker)
            with patch("dbd_tracker.nickname_ocr.request_cyrillic_model") as request,                  patch("dbd_tracker.game_phase.Ocr",return_value=reader) as factory,                  patch("dbd_tracker.game_phase.probe",side_effect=probe):
                c.scan(c.generation,game,[],"ru",False)
                self.assertEqual(c.results.get_nowait()[2].phase,"lobby")
                self.assertEqual(factory.call_args.args[1],"en")
                request.assert_called_once_with(Path(d))
                (Path(d)/"cyrillic.onnx").touch()
                c.scan(c.generation,game,[],"ru",False)
                self.assertEqual(c.results.get_nowait()[2].phase,"lobby")
                self.assertEqual(factory.call_args.args[1],"ru")

    def test_confirmed_hud_does_not_wait_for_map_or_control_ocr(self):
        from dbd_tracker.game_phase import PhaseController, Evidence
        from PIL import Image
        game=SimpleNamespace(bbox=(0,0,1920,1080))
        broker=Mock();broker.capture.return_value=(Image.new("RGB",(1920,1080)),True,10.)
        bridge=Mock();bridge.current.return_value="loading"
        c=PhaseController(Mock(),Path("."),lambda:game,lambda:False,lambda:True,lambda:[],lambda:"en",broker,bridge=bridge)
        c.scoreboard_detector=Mock()
        c.scoreboard_detector.inspect.return_value=SimpleNamespace(candidate=False)
        with patch("dbd_tracker.game_phase.probe_hud",return_value=Evidence("match",role="killer")),patch("dbd_tracker.game_phase.probe",side_effect=AssertionError("slow OCR must not run")):
            c.scan(c.generation,game,[],"en",True)
        _,at,evidence,error=c.results.get_nowait()
        self.assertEqual((at,evidence.phase,evidence.role,error),(10.,"match","killer",""))


class ComponentsTests(unittest.TestCase):
    def setUp(self):
        self.game = SimpleNamespace(bbox=(-1920,0,0,1080))
        self.session = Session("m", 1., 1, 1, map_id="coaltower")
        self.snapshot = Snapshot(phase=P.MATCH, session=self.session)
        self.context = Context(self.snapshot,self.game,14.,False)

    def test_manual_map_does_not_change_recognized_session(self):
        with TemporaryDirectory() as d:
            c=OverlayController(Mock(),d,lambda:None)
            c.settings.enabled=True
            c.manual="bloodlodge"
            path=Path(d)/"map.png";path.touch()
            c.library.available=Mock(return_value=True)
            c.library.image_path=Mock(return_value=path)
            component=MapComponent(c)
            plan=component.plan(self.context)
            self.assertEqual(plan.state,L.VISIBLE)
            self.assertEqual(c.state.current,"bloodlodge")
            self.assertEqual(self.snapshot.session.map_id,"coaltower")
            self.assertEqual(c.automatic_map[0],"coaltower")
            c.library.image_path.assert_called_with("bloodlodge")
            self.assertEqual(component.plan(Context(Snapshot(phase=P.LOADING,session=self.session),self.game,14.,False)).state,L.VISIBLE)
            self.assertEqual(component.plan(Context(Snapshot(phase=P.LOADING),self.game,14.,False)).state,L.WAITING)

    def test_map_shortcut_hides_only_map_preserving_match(self):
        with TemporaryDirectory() as d:
            c=OverlayController(Mock(),d,lambda:None)
            c.settings.enabled=True
            path=Path(d)/"map.png";path.touch()
            c.library.available=Mock(return_value=True)
            c.library.image_path=Mock(return_value=path)
            component=MapComponent(c,lambda:"ru")
            root=Mock()
            current_game=[self.game]
            manager=OverlayManager(root,SimpleNamespace(snapshot=lambda:self.snapshot),
                                   lambda:current_game[0],clock=lambda:14.)
            map_window,timer_window=FakeWindow(),FakeWindow()
            manager.register("maps",component,lambda _:map_window)
            manager.register("timers",FakeComponent("timers"),lambda _:timer_window)
            manager.set_map_hotkeys("Ctrl+Alt+F11",True)
            self.assertEqual(map_window.show.call_args.args[-1],"Ctrl+Alt+F11 · Скрыть / показать  |  F10 · Все оверлеи")
            manager.toggle_map_visibility()
            self.assertEqual(manager.states["maps"].reason,"map_hotkey")
            self.assertEqual(manager.states["timers"].state,L.VISIBLE)
            timer_window.hide.assert_not_called()
            self.assertEqual(c.state.current,"coaltower")
            self.assertEqual(self.snapshot.session.map_id,"coaltower")
            manager.toggle_visibility()
            manager.toggle_visibility()
            self.assertEqual(manager.states["maps"].reason,"map_hotkey")
            current_game[0]=None
            manager.toggle_map_visibility()
            self.assertTrue(component.hidden)
            current_game[0]=self.game
            manager.toggle_map_visibility()
            self.assertFalse(component.hidden)
            self.assertEqual(manager.states["maps"].state,L.VISIBLE)
            manager.set_map_hotkeys(False,True)
            self.assertEqual(map_window.show.call_args.args[-1],"F10 · Все оверлеи")
            manager.close()

    def test_countdown_survives_missing_hud_and_focus(self):
        with TemporaryDirectory() as d:
            c=TimerController(Mock(),d,lambda:None)
            c.state_bridge=Mock()
            c.settings.ds=c.settings.endurance=True
            c.settings.profiles={"killer":suggested_profile()}
            c.active="killer";c.match_id="m";c.hud_last_seen=8.
            c.slots["killer"][0].ds_start=c.slots["killer"][0].end_start=10.
            c.expire_missing_hud(14.)
            self.assertEqual(c.slots["killer"][0].ds_start,10.)
            component=TimerComponent(c)
            self.assertEqual(component.plan(Context(self.snapshot,None,14.,False)).state,L.HIDDEN)
            result=component.plan(self.context)
            self.assertEqual(result.frame.count,2)
            self.assertEqual(result.frame.arguments[1][0][0].remaining,56.)
            resumed=component.plan(Context(self.snapshot,self.game,21.,False))
            self.assertEqual(resumed.frame.arguments[1][0][0].remaining,49.)
            self.assertIsNone(resumed.frame.arguments[1][0][1])
            self.assertEqual(component.plan(Context(Snapshot(phase=P.MATCH,session=Session("other",20.,2,1)),self.game,21.,False)).reason,"no_match_timer_data")

    def test_twitch_is_dynamic_and_epoch_scoped(self):
        c=SimpleNamespace(settings=Settings(enabled=True,badge_x=.1,badge_y=.1),
                          journal=LobbyJournal(),positions={"p":Player("YUI","p",(.3,.4,.4,.45))},
                          lobby_epoch=5,badges_visible=lambda:True,notify=Mock())
        c.journal.rows=(JournalRow("p","YUI","queued",.96,meetings=3),)
        component=TwitchComponent(c)
        state=Snapshot(phase=P.LOBBY,lobby_epoch=5)
        first=component.plan(Context(state,self.game,10.,False))
        self.assertEqual(first.state,L.VISIBLE)
        self.assertFalse(hasattr(first.frame.arguments[-1],"badge_x"))
        c.positions={"p":Player("YUI","p",(.4,.4,.5,.45))}
        moved=component.plan(Context(state,self.game,10.1,False))
        self.assertNotEqual(first.frame.key,moved.frame.key)
        self.assertEqual(component.plan(Context(Snapshot(phase=P.LOBBY,lobby_epoch=6),self.game,10.2,False)).state,L.WAITING)


if __name__=="__main__":
    unittest.main()
