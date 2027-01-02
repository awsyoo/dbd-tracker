import tempfile
import unittest
from pathlib import Path
from PIL import Image
from dbd_tracker.timeline_icons import icon_spec, icon_image
from dbd_tracker.timeline_view import visible_event, display_label, marked_label

def event(kind, **payload):
    return {"type": kind, "payload": payload, "participant_id": 0}

class TimelinePresentationTests(unittest.TestCase):
    def test_approved_mapping(self):
        for kind in ("healed","recovered"):
            self.assertEqual(icon_spec(event(kind)).filename,"T_survivorActivity_iconHealing.png")
            self.assertEqual(display_label(event(kind),{},True,False),"Излечился")
        self.assertEqual(icon_spec(event("unhook")).filename,"IconHelp_safeUnhook.png")
        for kind in ("dead","sacrificed"):
            self.assertEqual(icon_spec(event(kind)).filename,"Atl_Hud_PB_Kill.png")
        self.assertFalse(visible_event(event("generators_complete")))
        self.assertFalse(visible_event(event("deep_wound_end")))
        self.assertTrue(visible_event(event("recovered")))
        self.assertEqual(marked_label(event("injured"),"Ранение"),"Ранение")
    def test_local_image_and_safe_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)
            im=icon_image(event("injured"), directory, 24)
            self.assertEqual(im.size, (24,24))
            self.assertIsNotNone(im.getbbox())
            filename=icon_spec(event("injured")).filename
            Image.new("RGBA",(48,48),(255,0,255,255)).save(directory/filename)
            im=icon_image(event("injured"), directory, 24)
            self.assertEqual(im.getpixel((12,12)),(255,0,255,255))
            (directory/filename).write_text("invalid")
            self.assertIsNotNone(icon_image(event("injured"),directory,24).getbbox())
    def test_unknown_score_safe(self):
        self.assertIsNone(icon_spec(event("score",event="../../test")).filename)
