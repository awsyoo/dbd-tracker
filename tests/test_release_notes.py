import unittest

from scripts import release_notes
from scripts.build_installer import app_version


class ReleaseNotesTests(unittest.TestCase):
    def test_current_release_has_both_languages(self):
        root = release_notes.ROOT
        version = app_version()
        en = (root / "CHANGELOG.en.md").read_text(encoding="utf-8")
        ru = (root / "CHANGELOG.md").read_text(encoding="utf-8")
        text = release_notes.render(version, en, ru)
        self.assertIn(f"## What's new in {version}", text)
        self.assertIn(f"## Что нового в версии {version}", text)
        self.assertIn("Windows x64", text)

    def test_extract_exact_version_and_subheading(self):
        text = "## 1.10.0\n- Later\n\n## 1.1.0\n### Fixes\n- Corrected\n\n## 1.0.0\n- Older"
        self.assertEqual(release_notes.section(text, "1.1.0", "test"), "### Fixes\n- Corrected")

    def test_missing_empty_duplicate_and_invalid_sections_fail(self):
        for text in ("## 1.2.4\n- Other", "## 1.2.3\n", "## 1.2.3\n- First\n## 1.2.3\n- Second"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                release_notes.section(text, "1.2.3", "test")
        with self.assertRaises(ValueError):
            release_notes.render("1.2.3-beta", "", "")

    def test_missing_translation_cannot_publish(self):
        with self.assertRaises(ValueError):
            release_notes.render("1.2.3", "## 1.2.3\n- Improved", "## 1.2.2\n- Earlier")
