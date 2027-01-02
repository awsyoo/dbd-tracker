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
            self.assertIsNone(im)
            filename=icon_spec(event("injured")).filename
            Image.new("RGBA",(48,48),(255,0,255,255)).save(directory/filename)
            im=icon_image(event("injured"), directory, 24)
            self.assertEqual(im.getpixel((12,12)),(255,0,255,255))
            (directory/filename).write_text("invalid")
            self.assertIsNone(icon_image(event("injured"),directory,24))
    def test_unknown_score_safe(self):
        self.assertIsNone(icon_spec(event("score",event="../../test")).filename)

    def test_approved_import_is_exact_and_validated(self):
        from unittest.mock import patch,Mock
        from io import BytesIO
        from dbd_tracker.timeline_icons import import_approved_icons
        stream=BytesIO();Image.new("RGBA",(16,16),(100,200,0,255)).save(stream,format="PNG")
        raw=stream.getvalue()
        url="https://deadbydaylight.wiki.gg/images/IconHelp_injured.png?78ffce"
        with tempfile.TemporaryDirectory() as d:
            response=Mock()
            response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
            response.read.return_value=raw
            opener=Mock();opener.open.return_value=response
            with patch("dbd_tracker.timeline_icons.sources",return_value={"IconHelp_injured.png":url}),patch("dbd_tracker.timeline_icons.build_opener",return_value=opener):
                ok,failed=import_approved_icons(d)
                self.assertEqual(ok,["IconHelp_injured.png"]);self.assertEqual(failed,[])
                self.assertEqual(opener.open.call_args.args[0].full_url,url)
                self.assertEqual((Path(d)/"IconHelp_injured.png").read_bytes(),raw)
                opener.reset_mock()
                self.assertEqual(import_approved_icons(d),([],[]))
                opener.open.assert_not_called()
