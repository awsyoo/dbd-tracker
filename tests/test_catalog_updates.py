import copy
import json
import os
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from dbd_tracker import tracker as t
from dbd_tracker import catalog_updates as c


class CatalogUpdates(unittest.TestCase):
    def setUp(self):
        self.base = c.validate(c.read(t.CATALOG_PATH), t.BASE_CATALOG)
        self.new = copy.deepcopy(self.base)
        self.new["revision"] += 1
        self.new["perks"]["survivor"].append("Test Perk")
        self.new["perk_ru"]["Test Perk"] = "Тестовый навык"
        self.new["characters"]["TEST SURVIVOR"] = {
            "role": "survivor", "ru": "Тестовый персонаж", "aliases": ["TEST OUTFIT"]}

    def test_bundled_snapshot_and_new_metadata(self):
        self.assertEqual(c.validate(self.new, self.base), self.new)
        self.assertIn("Decisive Strike", self.new["perks"]["survivor"])

    def test_cache_atomic_offline_and_no_redundant_download_write(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "catalog.json"
            self.assertEqual(c.check(t.CATALOG_PATH, cache, self.base, fetch=lambda: self.new), (self.new, True))
            self.assertEqual(c.load(t.CATALOG_PATH, cache, t.BASE_CATALOG), self.new)
            stored = cache.read_bytes()
            self.assertEqual(c.check(t.CATALOG_PATH, cache, self.base, fetch=lambda: self.new), (self.new, False))
            with self.assertRaises(ValueError):
                c.check(t.CATALOG_PATH, cache, self.base, fetch=lambda: self.base)
            with self.assertRaises(OSError):
                c.check(t.CATALOG_PATH, cache, self.base, fetch=lambda: (_ for _ in ()).throw(OSError()))
            self.assertEqual(cache.read_bytes(), stored)
            cache.write_bytes(b"corrupt")
            self.assertEqual(c.load(t.CATALOG_PATH, cache, t.BASE_CATALOG), self.base)

    def test_cached_catalog_drives_runtime_indices_on_next_start(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "data" / "catalog.json"
            c.check(t.CATALOG_PATH, cache, self.base, fetch=lambda: self.new)
            result = subprocess.run([sys.executable, "-c",
                "from dbd_tracker import tracker as t;"
                "assert t.canonical_character('TEST OUTFIT')=='TEST SURVIVOR';"
                "assert t.character_display_name('TEST SURVIVOR','ru')=='Тестовый персонаж';"
                "assert t.canonical_perk('Тестовый навык','survivor')=='Test Perk';"
                "assert t.canonical_perk('Decisive Strike','survivor')==t.WILL_TO_LIVE"],
                env={**os.environ, "DBD_TRACKER_HOME": directory}, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_reject_deletion_role_change_alias_collision_and_same_revision_mutation(self):
        for change in (
            lambda d: d["perks"]["survivor"].remove("Bond"),
            lambda d: d["characters"]["DWIGHT FAIRFIELD"].update(role="killer"),
            lambda d: d["characters"]["TEST SURVIVOR"]["aliases"].append("Dwight Fairfield"),
            lambda d: d["perk_ru"].update({"Test Perk": d["perk_ru"]["Bond"]}),
            lambda d: d.update(revision=self.base["revision"]),
            lambda d: d.update(schema=2),
            lambda d: d["renames"].pop(),
            lambda d: d.update(extra="not allowed"),
        ):
            with self.subTest(change=change):
                doc = copy.deepcopy(self.new)
                change(doc)
                with self.assertRaises(ValueError):
                    c.validate(doc, self.base)

    def test_rename_existing_perk_preserves_previous_label(self):
        doc = copy.deepcopy(self.new)
        doc["perks"]["survivor"].append("Test Bond Rename")
        doc["perk_ru"]["Test Bond Rename"] = "Тестовое новое имя"
        doc["renames"].append(["survivor", "Test Bond Rename", "Bond"])
        self.assertEqual(c.validate(doc, self.base), doc)

    def test_malformed_or_oversized_download(self):
        for bad in (b'{"schema":1,"schema":2}', b' '*(c.LIMIT+1), b'\xff'):
            with self.assertRaises(ValueError):
                c.parse(bad)

    def test_write_failure_retains_valid_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "catalog.json"
            cache.write_text(json.dumps(self.base), encoding="utf-8")
            before = cache.read_bytes()
            with patch.object(c.os, "replace", side_effect=OSError("locked")):
                with self.assertRaises(OSError):
                    c.check(t.CATALOG_PATH, cache, self.base, fetch=lambda: self.new)
            self.assertEqual(cache.read_bytes(), before)
            self.assertEqual(list(cache.parent.glob("*.tmp")), [])
