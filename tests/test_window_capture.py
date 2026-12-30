import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dbd_tracker.window_capture import GameTarget, capture_window, _capture_native, FrameUnavailable


class WindowCaptureTests(unittest.TestCase):
    def test_window_identity_survives_minimize(self):
        game=SimpleNamespace(hwnd=42,bbox=(0,0,1600,900))
        minimized=SimpleNamespace(hwnd=42,bbox=(-32000,-32000,-30400,-31100))
        find=Mock(side_effect=[game,minimized,RuntimeError()])
        user32=Mock()
        user32.IsIconic.side_effect=[True,True]
        user32.IsWindow.return_value=True
        with patch("ctypes.windll",SimpleNamespace(user32=user32),create=True),patch("dbd_tracker.window_capture.time.monotonic",side_effect=[10,11,12]):
            target=GameTarget(find)
            self.assertIs(target(),game)
            self.assertIs(target(),game)
            self.assertIs(target(),game)

    def test_async_window_selection_never_waits_for_native_find(self):
        import threading
        entered,release=threading.Event(),threading.Event()
        game=SimpleNamespace(hwnd=42,bbox=(0,0,20,12))
        def find():
            entered.set()
            release.wait(2)
            return game
        with patch("ctypes.windll",SimpleNamespace(user32=Mock()),create=True):
            target=GameTarget(find,async_refresh=True)
            try:
                self.assertIsNone(target())
                self.assertTrue(entered.wait(1))
                self.assertIsNone(target())
            finally:
                release.set()
                target.worker.join(1)
            self.assertIs(target(),game)

    def test_capture_uses_exact_hwnd_and_no_desktop_fallback(self):
        import numpy as np
        callbacks={}
        capture=Mock()
        def event(fn):
            callbacks[fn.__name__]=fn
            return fn
        capture.event.side_effect=event
        control=Mock()
        control.is_finished.return_value=False
        frame=Mock()
        frame.convert_to_bgr.return_value.frame_buffer=np.full((12,20,3),100,dtype=np.uint8)
        def start():
            callbacks["on_frame_arrived"](frame,Mock())
            return control
        capture.start_free_threaded.side_effect=start
        factory=Mock(return_value=capture)
        game=SimpleNamespace(hwnd=42,bbox=(0,0,20,12))
        with patch.dict(sys.modules,{"windows_capture":SimpleNamespace(WindowsCapture=factory)}):
            image,_=_capture_native(game,lambda:True)
        self.assertEqual(image.size,(20,12))
        factory.assert_called_once_with(window_hwnd=42,cursor_capture=False,draw_border=False)
        control.stop.assert_called_once()

    def test_missing_frame_does_not_return_cached_image(self):
        capture=Mock()
        capture.start_free_threaded.return_value.is_finished.return_value=False
        with patch.dict(sys.modules,{"windows_capture":SimpleNamespace(WindowsCapture=Mock(return_value=capture))}):
            with self.assertRaises(FrameUnavailable):
                _capture_native(SimpleNamespace(hwnd=1),lambda:True,timeout=0)


    def test_isolated_capture_terminates_stalled_worker(self):
        context=Mock()
        receiver,sender=Mock(),Mock()
        receiver.poll.return_value=False
        context.Pipe.return_value=(receiver,sender)
        worker=context.Process.return_value
        worker.is_alive.return_value=True
        with patch("multiprocessing.get_context",return_value=context):
            with self.assertRaises(FrameUnavailable):
                capture_window(SimpleNamespace(hwnd=1),lambda:True,timeout=0)
        worker.start.assert_called_once()
        worker.terminate.assert_called_once()

    def test_background_capture_defaults_off_for_existing_settings(self):
        import tempfile,json
        from pathlib import Path
        from dbd_tracker.lobby_streamers import Settings
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"streamers.json"
            path.write_text(json.dumps({"enabled":True,"provider":"decapi"}))
            self.assertFalse(Settings.load(path).background_capture)
            Settings(background_capture=True).save(path)
            self.assertTrue(Settings.load(path).background_capture)
