import unittest
from unittest.mock import patch,Mock
from PIL import Image
import numpy as np
from dbd_tracker import tracker as t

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

    def test_ordinary_skull_descriptor_is_dead_not_unknown(self):
        # Coarse measurements from the reported small, bright skull; no screenshot
        # or nickname is shipped in the test fixture.
        skull=np.array([.169,.667,1,1,1,1,.627,1,1,1,1,1,.502,.333,.333,.835,0,.667,.667,.667,1,.667,1,.667,0,1,.749,.749,1,.502,0,.667,.835,1,1,.169,.35])
        img=Image.new("RGB",(40,43))
        with patch.object(t,"outcome_descriptor",return_value=skull):
            self.assertEqual(t.detect_outcome(img),"dead")
        with patch.object(t,"outcome_descriptor",return_value=np.asarray(t.ICON_REFERENCES["escaped"][0])):
            self.assertEqual(t.detect_outcome(img),"escaped")
        self.assertEqual(t.detect_outcome(img),"unknown")

    def test_one_letter_nickname_conflict_and_equal_vote_conflict_are_reviewable(self):
        a=("STEVE HARRINGTON","Player1",.96,False,True)
        b=("STEVE HARRINGTON","PlayerI",.94,False,True)
        for candidates in ([a,b],[a,a,b,b]):
            result=t.choose_row(candidates,"me",role="survivor")
            self.assertEqual(result[1],"Player1")
            self.assertTrue(any("ника" in reason for reason in result[-1]))
        self.assertFalse(t.choose_row([a,a,b],"me",role="survivor")[-1])

    def test_character_is_not_taken_from_opposing_nickname_or_role(self):
        a=("STEVE HARRINGTON","Player1",.97,False,True)
        incorrect=("THE SPIRIT","Player2",.99,False,True)
        result=t.choose_row([a,incorrect,incorrect],"me",role="survivor")
        self.assertEqual(result[:2],a[:2])
        # Character majority must not attach the other nickname's character
        # to the exact known self row.
        own=("STEVE HARRINGTON","me",.97,False,True)
        other=("NEA KARLSSON","Other",.98,False,True)
        self.assertEqual(t.choose_row([own,other,other],"me",role="survivor")[:2],own[:2])

    def test_score_consensus_and_uncertainty(self):
        self.assertIsNone(t.parse_score_text("²"))
        self.assertEqual(t.parse_score_text("0"),0)
        self.assertEqual(t.parse_score_text("24\u202f000"),24000)
        self.assertEqual(t.choose_score([(24000,.72),(24000,.68),(21000,.97)]),(24000,False))
        self.assertEqual(t.choose_score([(24000,.88),(21000,.97)]),(21000,True))
        self.assertEqual(t.choose_score([(24000,.88),(24000,.87),(21000,.97),(21000,.91)]),(21000,True))
        row=t.Row(1,"STEVE HARRINGTON","me","survivor",21000,"self",.9,True,"проверь очки",outcome="dead")
        self.assertEqual(t.review_field_warnings(row,row.character,row.nickname,"21000","dead","self"),{"score":"uncertain"})
        self.assertEqual(t.review_field_warnings(row,row.character,row.nickname,"24000","dead","self",{"score"}),{})

    def test_trimmed_perk_requires_repeatable_shape_and_original_frame(self):
        shape1=[("Déjà Vu",.948),("Kindred",.923)]
        shape2=[("Déjà Vu",.944),("Kindred",.911)]
        frame=[("Rapid Response",.907),("Déjà Vu",.904)]
        self.assertEqual(t.choose_trimmed_perk(frame,[shape1,shape2]),"Déjà Vu")
        self.assertIsNone(t.choose_trimmed_perk([("Rapid Response",.96),("Déjà Vu",.904)],[shape1,shape2]))
        self.assertIsNone(t.choose_trimmed_perk(frame,[shape1,[("Kindred",.96),("Déjà Vu",.91)]]))
        self.assertIsNone(t.choose_trimmed_perk(frame,[shape1,[("Déjà Vu",.94),("Kindred",.935)]]))

    def test_nickname_ending_bot_is_preserved_without_a_visual_badge(self):
        boxes=[(6,170,"STEVE HARRINGTON",.98),(180,252,"Nice BOT",.95)]
        source=np.zeros((28,482,3),dtype=np.uint8)
        self.assertEqual(t.Reader.parse_boxes(boxes,source)[1:4],("Nice BOT",.95,False))
        source[6:22,264:304]=[22,65,130]
        boxes.append((264,304,"B0T",.97))
        self.assertEqual(t.Reader.parse_boxes(boxes,source)[1:4],("Nice BOT",.95,True))

    def test_small_outcome_can_recover_from_two_narrow_masks(self):
        img=Image.new("RGB",(40,43))
        dead=np.asarray(t.ICON_REFERENCES["dead"][1])
        escaped=np.asarray(t.ICON_REFERENCES["escaped"][0])
        with patch.object(t,"outcome_descriptor",side_effect=[None,None,dead,dead]):
            self.assertEqual(t.detect_outcome(img),"dead")
        with patch.object(t,"outcome_descriptor",side_effect=[None,None,dead,escaped]):
            self.assertEqual(t.detect_outcome(img),"unknown")

    def test_dim_diamond_alignment_retains_offset(self):
        from PIL import ImageDraw,ImageEnhance
        img=Image.new("RGB",(2048,1148),(36,45,53))
        draw=ImageDraw.Draw(img)
        # Bright own row for the shared exposure estimate.
        draw.rectangle((755,320,850,350),fill=(220,220,220))
        for x in (242,299,357,414):
            x-=4;y=354+116*3+6
            draw.polygon([(x,y-23),(x+23,y),(x,y+23),(x-23,y)],fill=(69,50,80))
            draw.rectangle((x-2,y-2,x+2,y+2),fill=(200,200,200))
        dim=ImageEnhance.Brightness(img).enhance(.25)
        self.assertTrue(all(c.getpixel((26,26))==(50,50,50) for c in t.perk_crops(dim,4)))
