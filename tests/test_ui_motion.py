"""Desktop motion is finite, cancellable, and does not gate interaction."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from dbd_tracker.ui_motion import Motion, blend
from dbd_tracker import desktop_theme as theme


class FakeOwner:
    def __init__(self):
        self.jobs = {}
        self.serial = 0

    def bind(self, *_args, **_kwargs): pass
    def winfo_viewable(self): return True
    def focus_displayof(self): return self

    def after(self, ms, fn):
        self.serial += 1
        self.jobs[self.serial] = fn
        return self.serial

    def after_cancel(self, job):
        self.jobs.pop(job, None)

    def tick(self):
        for job in tuple(self.jobs):
            self.jobs.pop(job)()


class MotionLogicTests(unittest.TestCase):
    def test_color_endpoints_clamped(self):
        self.assertEqual(blend("#000000", "#ffffff", -1), "#000000")
        self.assertEqual(blend("#000000", "#ffffff", .5), "#808080")
        self.assertEqual(blend(theme.LINE, theme.ACCENT, 9), theme.ACCENT)

    @patch("dbd_tracker.ui_motion.system_motion_allowed", return_value=True)
    def test_cancellation_within_frame_does_not_reschedule(self, _):
        owner = FakeOwner()
        clock = [0.]
        motion = Motion(owner, clock=lambda: clock[0])
        def draw(p):
            if p > 0: motion.cancel("effect")
        motion.animate("effect", draw)
        clock[0] = .05
        owner.tick()
        self.assertFalse(owner.jobs)
        self.assertFalse(motion.tokens)

    @patch("dbd_tracker.ui_motion.system_motion_allowed", return_value=True)
    def test_disabled_during_animation_restores_end(self, _):
        owner = FakeOwner()
        enabled = [True]
        motion = Motion(owner, lambda: enabled[0], clock=lambda: 0.)
        frames = []
        motion.animate("effect", frames.append)
        enabled[0] = False
        owner.tick()
        self.assertEqual(frames, [0., 1.])
        self.assertFalse(owner.jobs)
        self.assertFalse(motion.tokens)


@unittest.skipUnless(sys.platform == "win32" or os.environ.get("DISPLAY"), "Requires desktop")
class DesktopMotionTests(unittest.TestCase):
    def test_switch_hover_and_immediate_interaction(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker.desktop_shell import Workspace
        root = tk.Tk()
        try:
            theme.apply_theme(root)
            root.geometry("1000x650")
            enabled = [True]
            ws = Workspace(root, lambda s: s, "", "test", tk.StringVar(), tk.StringVar(),
                           lambda: True, animations=lambda: enabled[0])
            clock = [0.]
            ws.motion.clock = lambda: clock[0]
            first, second = ttk.Frame(ws.content), ttk.Frame(ws.content)
            title = ttk.Label(first, text="First", style="Heading.TLabel")
            title.pack()
            other = ttk.Label(second, text="Second", style="Heading.TLabel")
            other.pack()
            clicks = []
            button = ttk.Button(first, text="Run", command=lambda: clicks.append(1))
            button.pack()
            ws.add_nav("overview", "First", lambda: ws.show("overview", first))
            ws.add_nav("history", "Second", lambda: ws.show("history", second))
            root.update()
            # Deterministic execution independent of OS reduced-motion settings.
            with patch.object(ws.motion, "allowed", side_effect=lambda: enabled[0]):
                ws.show("overview", first)
                root.update()
                self.assertTrue(first.winfo_ismapped())
                self.assertIn("section", ws.motion.jobs)
                self.assertTrue(str(title.cget("style")).startswith("MotionHeading"))
                geometry = button.winfo_geometry()
                ws.button_motion.enter(SimpleNamespace(widget=button))
                self.assertTrue(str(button.cget("style")).startswith("MotionHover"))
                root.update_idletasks()
                self.assertEqual(button.winfo_geometry(), geometry)
                style = ttk.Style(root)
                temp = button.cget("style")
                for state, option in ((("disabled",), "background"), (("pressed","active"), "background"),
                                      (("focus",), "bordercolor")):
                    self.assertEqual(style.lookup(temp, option, state), style.lookup("TButton", option, state))
                button.invoke()
                self.assertEqual(clicks, [1])
                ws.show("history", second)
                root.update()
                self.assertFalse(first.winfo_ismapped())
                self.assertTrue(second.winfo_ismapped())
                self.assertEqual(title.cget("style"), "Heading.TLabel")
                self.assertEqual(button.cget("style"), "")
                ws.show("overview", first)
                ws.show("history", second)
                enabled[0] = False
                ws.show("overview", first)
                root.update()
                self.assertEqual(title.cget("style"), "Heading.TLabel")
                self.assertEqual(other.cget("style"), "Heading.TLabel")
                self.assertFalse(ws.motion.jobs)
                self.assertEqual(ws.section_line.coords(ws.section_indicator), [0., 0., 0., 2.])
        finally:
            root.destroy()
