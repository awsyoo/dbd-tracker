import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dbd_tracker.window_capture import GameTarget, capture_window, FrameUnavailable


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
            image,_=capture_window(game,lambda:True)
        self.assertEqual(image.size,(20,12))
        factory.assert_called_once_with(window_hwnd=42,cursor_capture=False,draw_border=None)
        control.stop.assert_called_once()

    def test_missing_frame_does_not_return_cached_image(self):
        capture=Mock()
        capture.start_free_threaded.return_value.is_finished.return_value=False
        with patch.dict(sys.modules,{"windows_capture":SimpleNamespace(WindowsCapture=Mock(return_value=capture))}):
            with self.assertRaises(FrameUnavailable):
                capture_window(SimpleNamespace(hwnd=1),lambda:True,timeout=0)
