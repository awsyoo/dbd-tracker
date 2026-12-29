import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zipfile

from dbd_tracker import tracker
from dbd_tracker.artwork_import import DownloadWatch, import_local, is_artwork_pack, open_artwork_import, DEFAULT_PACK_PAGE
from dbd_tracker.character_artwork import CharacterArtwork
from dbd_tracker.perk_icons import PerkArtwork
from test_perk_icons import synthetic_png


def pack(path, both=True):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("Perks/iconPerks_Adrenaline.png", synthetic_png())
        if both:
            archive.writestr("CharPortraits/T_UI_S01_DwightFairfield_Portrait.png", synthetic_png())


def managers(folder):
    return (PerkArtwork(folder / "perks", tracker.canonical_perk, tracker.perk_icon_name),
            CharacterArtwork(folder / "portraits", tracker.CHARACTERS, tracker.canonical_character))


class ArtworkImportTests(unittest.TestCase):
    def test_only_new_completed_default_archives(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            pack(folder / "Default Icons old.zip")
            watch = DownloadWatch(folder)
            self.assertIsNone(watch.poll())
            pack(folder / "personal.zip")
            (folder / "Default.zip.crdownload").write_bytes(b"partial")
            pack(folder / "Default perks only.zip", both=False)
            (folder / "Default broken.zip").write_bytes(b"invalid")
            self.assertIsNone(watch.poll())
            self.assertIsNone(watch.poll())
            target = folder / "Default Icons (1).zip"
            pack(target)
            self.assertIsNone(watch.poll())
            self.assertEqual(watch.poll(), target)

    def test_replaced_archive_and_cancellation(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            archive = folder / "Default.zip"
            archive.write_bytes(b"old")
            watch = DownloadWatch(folder)
            pack(archive)
            self.assertIsNone(watch.poll())
            self.assertEqual(watch.poll(), archive)
            done = threading.Event()
            done.set()
            self.assertIsNone(watch.wait(done))

    def test_import_both_categories_without_mutating_live_caches(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            archive = folder / "Default.zip"
            pack(archive)
            self.assertTrue(is_artwork_pack(archive))
            a, p = managers(folder)
            self.assertIsNone(a.image("survivor", "Adrenaline"))
            self.assertEqual(import_local(a, p, archive), (1, 1))
            self.assertEqual(a.generation, 0)
            self.assertEqual(p.generation, 0)
            self.assertTrue(a.path("survivor", "Adrenaline").is_file())
            self.assertTrue(p.path("survivor", "DWIGHT FAIRFIELD").is_file())

    @unittest.skipUnless(sys.platform == "win32" or os.environ.get("DISPLAY"), "Requires desktop")
    def test_browser_action_imports_and_refreshes(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker import desktop_theme as theme
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            a, p = managers(folder)
            busy = threading.Event()
            messages = []
            root = tk.Tk()
            try:
                theme.apply_theme(root)
                with patch("dbd_tracker.artwork_import.downloads_folder", return_value=folder), patch(
                        "dbd_tracker.artwork_import.webbrowser.open", return_value=True) as browser:
                    dialog = open_artwork_import(root, "en", a, p, busy, messages.append)
                    self.assertIs(dialog, open_artwork_import(root, "en", a, p, busy, messages.append))
                    def walk(w):
                        for child in w.winfo_children():
                            yield child
                            yield from walk(child)
                    root.update()
                    next(w for w in walk(dialog) if isinstance(w, ttk.Button) and w.cget("text") == "Get default artwork").invoke()
                    browser.assert_called_once_with(DEFAULT_PACK_PAGE)
                    self.assertFalse(busy.is_set())
                    pack(folder / "Default.zip")
                    end = time.monotonic() + 8
                    while not messages and time.monotonic() < end:
                        root.update()
                        time.sleep(.025)
                    self.assertEqual(messages, ["Imported: 1 perks, 1 portraits."])
                    self.assertFalse(busy.is_set())
                    self.assertIsNotNone(a.image("survivor", "Adrenaline"))
                    self.assertIsNotNone(p.image("survivor", "DWIGHT FAIRFIELD"))
            finally:
                root.destroy()
