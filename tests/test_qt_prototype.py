import unittest

from dbd_tracker.ui.services import DemoServices

class DemoTests(unittest.TestCase):
    def test_pagination_and_bounds(self):
        services = DemoServices(50000)
        first = services.matches()
        last = services.matches(page=499)
        self.assertEqual((len(first.rows), first.total, first.rows[0].id), (100, 50000, 50000))
        self.assertEqual((len(last.rows), last.rows[-1].id), (100, 1))
        self.assertEqual(services.matches(page=500).rows, ())
        with self.assertRaises(ValueError):
            services.matches(page=-1)
        with self.assertRaises(ValueError):
            services.matches(page_size=501)

    def test_search_role_and_empty(self):
        services = DemoServices(50000)
        page = services.matches("killer", "THE SPIRIT")
        self.assertEqual(page.total, 16667)
        self.assertTrue(all(r.role == "killer" for r in page.rows))
        self.assertEqual(services.matches("survivor", "THE SPIRIT").total, 0)
        self.assertEqual(services.overview().matches, 50000)

class WidgetTests(unittest.TestCase):
    def test_window_async_and_localization(self):
        try:
            import PySide6
        except ModuleNotFoundError:
            self.skipTest("Install requirements-qt.txt for the experimental UI")
        from dbd_tracker.ui.application import run_preview
        self.assertEqual(run_preview(self_test=True), 0)

if __name__ == "__main__":
    unittest.main()
