import ctypes
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dbd_tracker.capture.backends.gdi import PrintWindowSession
from dbd_tracker.capture.frame import WindowTarget
from dbd_tracker.capture.window_manager import Selection, WindowStatus


class PrintWindowTests(unittest.TestCase):
    def setUp(self):
        self.target = WindowTarget(42, 51, (-2, 4, 2, 7))
        self.session = PrintWindowSession(self.target, 12)
        self.memory = ctypes.create_string_buffer(self.target.width*self.target.height*4)
        self.session.bits = ctypes.cast(self.memory, ctypes.c_void_p)
        self.session.dc = 99
        self.u, self.g = Mock(), Mock()
        def print_window(hwnd, dc, flags):
            ctypes.memmove(self.memory, bytes([30, 60, 90, 0])*12, 48)
            return True
        self.u.PrintWindow.side_effect = print_window
        self.g.GdiFlush.return_value = True
        self.native = SimpleNamespace(user32=self.u, gdi32=self.g)

    def test_exact_hwnd_client_only_and_rgb(self):
        with patch("ctypes.windll", self.native, create=True), patch(
                "dbd_tracker.capture.backends.gdi.probe_native",
                return_value=Selection(WindowStatus.AVAILABLE, self.target)):
            result = self.session.read(.1)
        self.u.PrintWindow.assert_called_once_with(42, 99, 1)
        self.assertEqual(result.rgb[:3], bytes([90, 60, 30]))

    def test_no_capture_when_background_or_identity_changes(self):
        with patch("ctypes.windll", self.native, create=True), patch(
                "dbd_tracker.capture.backends.gdi.probe_native",
                return_value=Selection(WindowStatus.BACKGROUND, self.target)):
            self.assertIsNone(self.session.read(.1))
        self.u.PrintWindow.assert_not_called()
        with patch("ctypes.windll", self.native, create=True), patch(
                "dbd_tracker.capture.backends.gdi.probe_native",
                side_effect=[Selection(WindowStatus.AVAILABLE, self.target),
                             Selection(WindowStatus.UNVERIFIED)]):
            self.assertIsNone(self.session.read(.1))

    def test_blank_success_does_not_reuse_old_pixels(self):
        self.u.PrintWindow.side_effect = None
        self.u.PrintWindow.return_value = True
        ctypes.memset(self.memory, 100, 48)
        with patch("ctypes.windll", self.native, create=True), patch(
                "dbd_tracker.capture.backends.gdi.probe_native",
                return_value=Selection(WindowStatus.AVAILABLE, self.target)):
            self.assertIsNone(self.session.read(.1))

    def test_cleanup_restores_selected_object_and_is_idempotent(self):
        self.session.bitmap, self.session.previous = 10, 20
        with patch("ctypes.windll", self.native, create=True):
            self.session.close()
            self.session.close()
        self.g.SelectObject.assert_called_once_with(99, 20)
        self.g.DeleteObject.assert_called_once_with(10)
        self.g.DeleteDC.assert_called_once_with(99)
