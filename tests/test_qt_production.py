import unittest

class ProductionTests(unittest.TestCase):
    def test_real_profile_pages_and_native_renderers(self):
        try:
            import PySide6
        except ModuleNotFoundError:
            self.skipTest("Install requirements-qt.txt")
        from dbd_tracker.ui.production_smoke import run_smoke
        self.assertEqual(run_smoke(),0)
