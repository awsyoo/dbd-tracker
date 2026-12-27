import unittest
from unittest.mock import patch,Mock
from PIL import Image
import numpy as np
import tracker as t

class ScoreboardRecognitionTests(unittest.TestCase):
    def test_split_character_name_preserves_exact_nickname_and_bot(self):
        boxes=[(6,47,"STEVE",.97),(53,137,"HARRINGTON",.96),(145,210,"new.nick",.91),(220,258,"BOT",.99)]
        name,nick,confidence,bot,separate=t.Reader.parse_boxes(boxes)
        self.assertEqual((name,nick,confidence,bot,separate),("STEVE HARRINGTON","new.nick",.91,True,True))
        self.assertEqual(t.classify(name,nick,bot,"me"),"player")

    def test_bad_character_split_does_not_outvote_known_character(self):
        candidates=[("STEVE","HARRINGTON nick",.98,False,True)]*2+[("STEVE HARRINGTON","nick",.91,False,True)]
        self.assertEqual(t.choose_row(candidates,"me")[:2],("STEVE HARRINGTON","nick"))
        # Exact own nickname remains an option even if character OCR failed.
        candidates.append(("STEVE","me",.95,False,True))
        self.assertEqual(t.choose_row(candidates,"me")[1:4],("me",.95,"self"))

    def test_scoreboard_heading_not_an_arbitrary_match_heading(self):
        self.assertTrue(t.scoreboard_title([(0,20,"MATCH",.99),(0,80,"SCOREBOARD",.99)]))
        self.assertTrue(t.scoreboard_title([(0,80,"РЕЗУЛЬТАТОВ",.95),(0,40,"ТАБЛИЦА",.95)]))
        self.assertFalse(t.scoreboard_title([(0,50,"MATCH DETAILS",.99)]))

    def test_perk_crop_fallback_needs_two_confident_agreeing_reads(self):
        obj=t.PerkReferences.__new__(t.PerkReferences)
        im=Image.new("RGB",(52,52))
        shortlist=[("Bond",.91),("Lithe",.90)]
        obj._suggest_once=Mock(side_effect=[(None,shortlist),("Bond",shortlist),("Bond",shortlist)])
        self.assertEqual(obj.suggest(im,"survivor")[0],"Bond")
        self.assertEqual([call.args[0].size for call in obj._suggest_once.call_args_list],[(52,52),(50,50),(48,48)])
        obj._suggest_once=Mock(side_effect=[(None,shortlist),("Bond",shortlist),("Lithe",shortlist)])
        self.assertIsNone(obj.suggest(im,"survivor")[0])
        obj._suggest_once=Mock(return_value=("Bond",shortlist))
        self.assertEqual(obj.suggest(im,"survivor")[0],"Bond")
        self.assertEqual(obj._suggest_once.call_count,1)

    def test_dimmed_outcome_requires_agreement_and_rejects_blank(self):
        img=Image.new("RGB",(40,43),(60,60,60))
        self.assertEqual(t.detect_outcome(img),"unknown")
        dead=np.asarray(t.ICON_REFERENCES["dead"][1])
        escaped=np.asarray(t.ICON_REFERENCES["escaped"][0])
        with patch.object(t,"outcome_descriptor",side_effect=[None,dead,dead]):
            self.assertEqual(t.detect_outcome(img),"dead")
        with patch.object(t,"outcome_descriptor",side_effect=[None,dead,escaped]):
            self.assertEqual(t.detect_outcome(img),"unknown")
