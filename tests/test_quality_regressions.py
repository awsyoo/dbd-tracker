import ast
import ctypes
from ctypes import wintypes
from pathlib import Path
import re
import threading
import unittest
from unittest.mock import Mock
from types import SimpleNamespace
from dbd_tracker.ui_controls import VisibleRefresh
from dbd_tracker.performance_monitor import PerformanceMonitor, ProcessSampler
from dbd_tracker.localization import translate
from dbd_tracker.tracker import hotkey_messages

class QualityRegressions(unittest.TestCase):
    def test_literal_russian_ui_labels_have_english_translation(self):
        missing=[]
        for path in (Path(__file__).resolve().parents[1]/"dbd_tracker").glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node,ast.Call) or not isinstance(node.func,ast.Name) or node.func.id!="L" or len(node.args)!=1:continue
                arg=node.args[0]
                if isinstance(arg,ast.Constant) and isinstance(arg.value,str) and re.search("[А-Яа-яЁё]",arg.value) and translate("en",arg.value)==arg.value:
                    missing.append((path.name,node.lineno,arg.value))
        self.assertEqual(missing,[])

    def test_hidden_refresh_does_not_schedule_periodic_work(self):
        widget=Mock()
        widget.master=None
        widget.winfo_viewable.return_value=False
        callback=Mock(return_value=500)
        loop=VisibleRefresh(widget,callback)
        loop._run()
        callback.assert_not_called()
        widget.after.assert_not_called()
        widget.winfo_viewable.return_value=True
        loop._mapped(SimpleNamespace(widget=widget));loop._run()
        callback.assert_called_once()
        widget.after.assert_called_once_with(500,loop._run)
        loop._unmapped(SimpleNamespace(widget=widget))
        self.assertIsNone(loop.job)
        loop._destroyed(SimpleNamespace(widget=widget))
        self.assertTrue(loop.closed)

    def test_diagnostics_history_is_bounded_and_reports_threads(self):
        monitor=PerformanceMonitor()
        for _ in range(1500):
            monitor.capture("maps",True,1)
            monitor.scan("maps",2)
        self.assertEqual(len(monitor.captures["maps"]),512)
        self.assertEqual(len(monitor.scans["maps"]),256)
        self.assertEqual(ProcessSampler().sample()["python_threads"],threading.active_count())

    def test_hotkeys_stop_without_an_incoming_message(self):
        stop=threading.Event()
        api=Mock()
        api.MsgWaitForMultipleObjects.side_effect=lambda *args:stop.set()
        self.assertEqual(list(hotkey_messages(api,stop,wintypes.MSG())),[])
        api.PeekMessageW.assert_not_called()

    def test_hotkeys_handle_message_then_quit(self):
        stop=threading.Event();api=Mock();msg=wintypes.MSG()
        def peek(*_):
            msg.message=messages.pop(0)
            return 1
        messages=[0x0312,0x0012]
        api.PeekMessageW.side_effect=peek
        self.assertEqual([m.message for m in hotkey_messages(api,stop,msg)],[0x0312])
