import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from dbd_tracker.changelog import SeenRelease, load_release_notes, parse_notes, search_notes
from dbd_tracker import tracker


class ReleaseHistoryTests(unittest.TestCase):
    def test_bundled_versions_and_localization(self):
        en = load_release_notes(tracker.ROOT, tracker.VERSION, "en")
        ru = load_release_notes(tracker.ROOT, tracker.VERSION, "ru")
        self.assertEqual(en[0].version, tracker.VERSION)
        self.assertEqual(en[0].language, "en")
        self.assertEqual(ru[0].language, "ru")
        self.assertGreater(len(en), 20)
        self.assertIn("ru", {note.language for note in en})
        self.assertEqual([n.version for n in en], [n.version for n in ru])
        self.assertIn("0.9.40", [note.version for note in search_notes(en, "release history")])
        self.assertTrue(search_notes(ru, "0.9.39"))
        self.assertEqual(search_notes(en, "not-a-real-release-123"), [])

    def test_missing_duplicate_future_and_sort(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "CHANGELOG.md").write_text("## 9.0.0\nFuture\n## 0.9.9\nOlder\n## 0.9.10\nNew\n## 0.9.10\nDuplicate", encoding="utf-8")
            notes = load_release_notes(root, "0.9.10", "en")
            self.assertEqual([n.version for n in notes], ["0.9.10", "0.9.9"])
            self.assertEqual(notes[0].body, "New")
            self.assertEqual(notes[0].language, "ru")
            (root / "CHANGELOG.md").unlink()
            self.assertEqual(load_release_notes(root, "0.9.10", "en"), [])

    def test_read_state_survives_restart_without_downgrade(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "state" / "seen.txt"
            seen = SeenRelease(path)
            self.assertTrue(seen.unread("0.9.39"))
            seen.mark_seen("0.9.39")
            self.assertFalse(SeenRelease(path).unread("0.9.39"))
            self.assertTrue(SeenRelease(path).unread("0.9.40"))
            seen.mark_seen("0.9.40")
            seen.mark_seen("0.9.39")
            self.assertEqual(SeenRelease(path).version, "0.9.40")
            path.write_text("invalid", encoding="ascii")
            self.assertTrue(SeenRelease(path).unread("0.9.40"))
            with patch("dbd_tracker.changelog.os.replace", side_effect=OSError):
                seen.mark_seen("0.9.41")
            self.assertFalse(seen.unread("0.9.41"))
            self.assertEqual(list(path.parent.iterdir()), [path])

    @unittest.skipUnless(sys.platform == "win32" or os.environ.get("DISPLAY"), "Requires desktop")
    def test_view_and_toolbar(self):
        import tkinter as tk
        from dbd_tracker import desktop_theme as theme
        from dbd_tracker.changelog_view import ChangelogView
        from dbd_tracker.desktop_shell import Workspace
        from dbd_tracker.localization import translate
        root = tk.Tk()
        try:
            theme.apply_theme(root)
            ws = Workspace(root, lambda s: translate("en", s), "", tracker.VERSION,
                           tk.StringVar(), tk.StringVar(), lambda: True)
            page = ChangelogView(ws.content, load_release_notes(tracker.ROOT, tracker.VERSION, "en"),
                                 tracker.VERSION, "en")
            def open_page():
                ws.show("changelog", page)
                ws.set_changelog_unread(False)
            ws.install_changelog(open_page, True)
            self.assertTrue(ws.changelog_unread)
            ws.changelog_button.invoke()
            self.assertEqual(ws.active, "changelog")
            self.assertFalse(ws.changelog_unread)
            for size in ("1000x630", "1260x800"):
                root.geometry(size)
                root.update()
                self.assertGreater(page.article.winfo_width(), 300)
                self.assertGreater(page.article.winfo_height(), 200)
            self.assertEqual(page.selected_version, tracker.VERSION)
            page.query.set("0.9.39")
            root.update()
            self.assertEqual(page.selected_version, "0.9.39")
            page.query.set("not-real-123")
            root.update()
            self.assertIsNone(page.selected_version)
            page.query.set("")
            root.update()
            self.assertEqual(page.selected_version, tracker.VERSION)
            self.assertEqual(str(page.article.cget("state")), "disabled")
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
