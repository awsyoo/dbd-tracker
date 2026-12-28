import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from dbd_tracker.notifications import Notifications, LIMIT


class NotificationTests(unittest.TestCase):
    def test_persistence_read_filter_and_translation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"notifications.json"
            history=Notifications(path)
            history.post("match_saved",nickname="PRIVATE")
            history.post("update_available",version="v0.9.38",token="SECRET")
            history.post("sync_error",message="PRIVATE PATH")
            self.assertEqual(history.unread,3)
            self.assertEqual(len(history.filtered("errors")),1)
            text=path.read_text()
            self.assertNotIn("PRIVATE",text);self.assertNotIn("SECRET",text)
            history.mark_read(history.items[0].id)
            restored=Notifications(path)
            self.assertEqual(restored.unread,2)
            self.assertEqual(restored.items[1].text("en")[0],"Version 0.9.38 available")
            self.assertEqual(restored.items[1].text("ru")[0],"Доступна версия 0.9.38")
            self.assertFalse(restored.post("update_available",version="0.9.38"))
            restored.mark_read()
            self.assertEqual(restored.unread,0)
            restored.clear()
            self.assertEqual(Notifications(path).items,[])

    def test_repeat_errors_and_limit(self):
        now=[1700000000.]
        history=Notifications(clock=lambda:now[0])
        history.post("capture_error")
        ident=history.items[0].id
        history.mark_read(ident)
        now[0]+=10
        history.post("capture_error")
        self.assertEqual(history.items[0].id,ident)
        self.assertEqual(history.items[0].count,2)
        self.assertEqual(history.unread,1)
        now[0]+=61
        history.post("capture_error")
        self.assertEqual(len(history.items),2)
        for _ in range(LIMIT+5):history.post("match_saved")
        self.assertEqual(len(history.items),LIMIT)
        self.assertEqual(history.unread,LIMIT)

    def test_no_raw_data_and_storage_failure_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"notifications.json"
            path.write_text("{broken")
            history=Notifications(path)
            self.assertTrue(history.error)
            history.post("import_success",added=2,duplicates=1,timelines=0,api_key="SECRET")
            self.assertFalse(history.error)
            self.assertEqual(history.items[0].params,{"added":2,"duplicates":1,"timelines":0})
            with patch("dbd_tracker.notifications.os.replace",side_effect=OSError("disk full")):
                history.post("match_saved")
            self.assertTrue(history.error)
            self.assertEqual(history.unread,2)
            self.assertEqual(len(Notifications(path).items),1)
            with self.assertRaises(ValueError):history.post("update_available",version="https://example.com")
            self.assertFalse(history.post("unrecognized_event"))

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires desktop")
    def test_header_and_view(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker.desktop_shell import Workspace
        from dbd_tracker.notification_view import open_notifications
        from dbd_tracker import desktop_theme as theme
        root=tk.Tk()
        try:
            theme.apply_theme(root)
            history=Notifications();history.post("match_saved")
            ws=Workspace(root,lambda v:v,"","0.9.38",tk.StringVar(),tk.StringVar(),lambda:True)
            def changed():
                ws.set_notification_count(history.unread)
                page.refresh_notifications()
            page=open_notifications(ws.content,history,lambda:"en",changed,Mock(),lambda:True)
            ws.install_notifications(lambda:ws.show("notifications",page))
            changed()
            self.assertIn("1",ws.notification_button.cget("text"))
            ws.notification_button.invoke();root.update()
            self.assertEqual(ws.active,"notifications")
            self.assertTrue(page.winfo_ismapped())
            history.mark_read();changed()
            self.assertNotIn("1",ws.notification_button.cget("text"))
        finally:root.destroy()
