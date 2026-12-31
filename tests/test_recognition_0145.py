"""Regression cases for retained perk candidates and outcome reference validation."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from PIL import Image,ImageDraw
from dbd_tracker import tracker as t
import test_recognition_0144 as fixtures


def glyph(kind, brightness=240):
    image=Image.new("RGB",(40,43),(24,24,24))
    draw=ImageDraw.Draw(image)
    color=(brightness,)*3
    if kind=="dead":
        draw.ellipse((9,4,30,25),fill=color)
        draw.rectangle((15,24,24,35),fill=color)
    elif kind=="sacrificed":
        draw.line((8,5,20,37,32,5),fill=color,width=4)
        draw.line((8,15,32,15),fill=color,width=3)
    elif kind=="escaped":
        draw.polygon(((8,9),(30,21),(8,34)),fill=color)
    else:
        draw.rectangle((10,5,29,37),outline=color,width=4)
    return image


class PerkEvidenceTests(unittest.TestCase):
    def test_retained_candidates_keep_crop_positions(self):
        import cv2
        reader=fixtures.ScoreboardPipelineTests().reader()
        reader.references.suggest.return_value=(None,[("Bond",.81),("Lithe",.79)])
        with patch.object(t,"cv2",cv2,create=True):
            rows=reader.read(fixtures.scoreboard())
        self.assertEqual(len(rows[0].perk_candidates),4)
        self.assertEqual(rows[0].perk_candidates[0],(("Bond",.81),("Lithe",.79)))
        self.assertEqual(len(rows[0].perk_boxes),4)
        self.assertEqual(reader.review_image.crop(rows[0].perk_boxes[0]).size,(52,52))
        self.assertIsNone(rows[0].perks[0])

    def test_exact_cache_is_role_safe_and_invalidated_by_learning(self):
        with tempfile.TemporaryDirectory() as d:
            refs=t.PerkReferences(Path(d)/"refs.json")
            im=glyph("dead").resize((52,52))
            with patch.object(refs,"_suggest_once",return_value=("Bond",[("Bond",.99)])) as run:
                self.assertEqual(refs.suggest(im,"survivor")[0],"Bond")
                refs.suggest(im.copy(),"survivor")
                self.assertEqual(run.call_count,1)
                refs.suggest(im,"killer")
                self.assertEqual(run.call_count,2)
                self.assertTrue(refs.add("survivor","Lithe",t.scoreboard_feature(im)))
                refs.suggest(im,"survivor")
                self.assertEqual(run.call_count,3)


class OutcomeTests(unittest.TestCase):
    def test_distinct_labels_with_local_reference_crops(self):
        from dbd_tracker.recognition.detectors.outcomes import OutcomeClassifier
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);images=root/"samples"
            for name in ("dead","sacrificed","escaped","left"):
                (images/name).mkdir(parents=True)
                glyph(name).save(images/name/"sample.png")
            classifier=OutcomeClassifier({},root/"refs.json")
            self.assertEqual(classifier.import_directory(images),4)
            classifier=OutcomeClassifier({},root/"refs.json")
            for name in ("dead","sacrificed","escaped","left"):
                self.assertEqual(classifier.detect(glyph(name)),name)
            self.assertEqual(classifier.detect(Image.new("RGB",(40,43),"black")),"unknown")

    def test_conflicting_reference_never_guesses(self):
        from dbd_tracker.recognition.detectors.outcomes import OutcomeClassifier, descriptor
        vector=descriptor(glyph("dead")).tolist()
        classifier=OutcomeClassifier({"dead":[vector],"sacrificed":[vector]})
        self.assertEqual(classifier.detect(glyph("dead")),"unknown")

    def test_sacrificed_counts_as_death_not_unknown(self):
        rows=[t.Row(i+1,"","", "killer" if i==4 else "survivor",None,"skip",0.,False,
                    outcome=value) for i,value in enumerate(("sacrificed","dead","escaped","left","unknown"))]
        self.assertEqual(t.match_result(rows,rows[0]),("sacrificed",2,1,1,4))
        self.assertIn("sacrificed",t.OUTCOMES)
