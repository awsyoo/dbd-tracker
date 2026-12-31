import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
import zipfile
from PIL import Image, ImageDraw
import numpy as np
from dbd_tracker import tracker as t


def make_rows(seed=1, own_index=4):
    chars=["STEVE HARRINGTON","LARA CROFT","NEA KARLSSON","TREVOR BELMONT","THE SPIRIT"]
    nicks=["TestPeer1","Lara Croft","TestPeer3","TestPeer4","TestKiller"]
    nicks[own_index]="TestSelf"
    return [t.Row(i+1,c,n,"killer" if i==4 else "survivor",seed*100+i,
                  "self" if i==own_index else "anonymous" if i==1 else "player",
                  .99,False,outcome="dead" if i<4 else "unknown")
            for i,(c,n) in enumerate(zip(chars,nicks))]

P=("Adrenaline","Bond","Lithe","Hyperfocus")
K=("No Way Out","Corrupt Intervention","Spirit Fury","Rancor")

class PerkHistoryTests(unittest.TestCase):
    def test_anonymous_and_partial_builds(self):
        with tempfile.TemporaryDirectory() as d:
            s=t.Store(Path(d)/"test.sqlite")
            rows=make_rows()
            rows[0].perks=P
            rows[1].perks=P
            rows[2].perks=("Adrenaline",None,"",None)
            rows[3].perks=("Windows of Opportunity","Sprint Burst","Resilience","")
            rows[4].perks=K
            self.assertTrue(s.add(rows,"TestSelf"))
            tabs=s.tables()
            a=[r for r in tabs["Встречи"][1:] if r[1]=="Аноним"]
            self.assertEqual(len(a),1)
            self.assertEqual(a[0][10:15],[*P,"4/4"])
            self.assertEqual(tabs["Матчи"][1][10:15],[*K,"4/4"])
            row=next(r for r in tabs["Перки"][1:] if r[2]=="Adrenaline")
            self.assertEqual(row[3:8],[3,2,3,4,2/3])
            own=next(r for r in tabs["Мои перки"][1:] if r[2]=="Rancor")
            self.assertEqual(own[3:8],[1,1,1,1,1.0])
            self.assertEqual(own[11],1.0)  # 4K
            build=next(r for r in tabs["Билды"][1:] if r[0]=="Выживший" and r[6]==2)
            self.assertEqual(build[8],2/3)
            self.assertNotIn("Lara Croft",{r[0] for r in tabs["Игроки"][1:]})
            with closing(sqlite3.connect(s.path)) as db, db:
                self.assertEqual(db.execute("SELECT nickname FROM encounters WHERE status='anonymous'").fetchone()[0],"")

    def test_repeat_improves_unknown_without_duplicates(self):
        with tempfile.TemporaryDirectory() as d:
            s=t.Store(Path(d)/"test.sqlite");rows=make_rows()
            rows[0].perks=("Adrenaline",None,None,None)
            rows[4].perks=(None,None,None,None)
            s.add(rows,"TestSelf",match_id="1"*32)
            rows[0].perks=("Bond","Lithe","Hyperfocus","Resilience")
            rows[4].perks=K
            self.assertFalse(s.add(rows,"TestSelf",match_id="1"*32))
            tabs=s.tables()
            self.assertEqual(len(tabs["Матчи"]),2)
            self.assertEqual(tabs["Встречи"][1][10:15],["Adrenaline","Lithe","Hyperfocus","Resilience","4/4"])
            self.assertEqual(tabs["Матчи"][1][10:15],[*K,"4/4"])

    def test_unknown_not_treated_as_empty_or_wrong_role(self):
        self.assertEqual(t.normalize_perks(("Bond","Bond","Rancor",""),"survivor"),(None,None,None,""))
        self.assertEqual(t.perk_display(()),[t.PERK_UNRECORDED]*4+[""])
        self.assertEqual(t.perk_display((None,"",None,None)),[t.PERK_UNKNOWN,t.PERK_EMPTY,t.PERK_UNKNOWN,t.PERK_UNKNOWN,"1/4"])
        now=datetime(2026,12,24,tzinfo=timezone.utc)
        observations=[("survivor","opponent",("Bond",None,None,None),now.isoformat(),1)]
        row=t.perk_stats(observations,False,now)[1]
        self.assertEqual(row[3:8],[1,0,0,1,""])
        self.assertEqual(row[10:12],[1,1.0])

class PerkLocalizationTests(unittest.TestCase):
    def test_current_and_historical_titles_are_localized_and_role_safe(self):
        current = set()
        for role, names in t.PERK_NAMES.items():
            for name in names:
                canonical = t.unified_perk_name(name)
                current.add(canonical)
                ru = t.perk_display_name(canonical, "ru")
                self.assertRegex(ru, r"[А-Яа-яЁё]")
                self.assertEqual(t.canonical_perk(ru, role), canonical)
                self.assertEqual(t.perk_display_name(canonical, "en"), canonical)
                self.assertIsNone(t.canonical_perk(ru, "killer" if role == "survivor" else "survivor"))
        self.assertGreaterEqual(len(current), 327)
        for role, new, old in t.PERK_RENAMES:
            self.assertIn(new, t.PERK_RUSSIAN)
            self.assertIn(old, t.PERK_RUSSIAN)
            canonical = t.unified_perk_name(new)
            ru = t.perk_display_name(canonical, "ru")
            self.assertEqual(ru, f"{t.PERK_RUSSIAN[new]} ({t.PERK_RUSSIAN[old]})")
            for query in (new, old, t.PERK_RUSSIAN[new], t.PERK_RUSSIAN[old]):
                self.assertEqual(t.perk_search_choices([ru], query, role), [ru])
                self.assertEqual(t.perk_search_choices([canonical], query, role), [canonical])

    def test_bilingual_search_and_historical_name_collision(self):
        ru = "Воля к жизни (Решающий удар)"
        self.assertEqual(t.perk_search_choices([ru, "Адреналин"], "decisive", "survivor"), [ru])
        self.assertEqual(t.perk_search_choices([t.WILL_TO_LIVE, "Adrenaline"], "решающ", "survivor"), [t.WILL_TO_LIVE])
        self.assertEqual(t.canonical_perk("Решающий удар", "survivor"), t.WILL_TO_LIVE)
        deadlock = "Все средства хороши (Мертвая хватка)"
        iron = "Мертвая хватка"
        self.assertEqual(t.canonical_perk(iron, "killer"), "Iron Grasp")
        self.assertEqual(t.canonical_perk(deadlock, "killer"), "No Holds Barred (Deadlock)")
        self.assertCountEqual(t.perk_search_choices([iron, deadlock], "мёртвая хватка", "killer"), [iron, deadlock])

    def test_language_switch_localizes_every_export_without_changing_history(self):
        import json
        import csv
        with tempfile.TemporaryDirectory() as d:
            store=t.Store(Path(d)/"db.sqlite")
            rows=make_rows()
            rows[0].perks=("Решающий удар","Адреналин","Bond","Lithe")
            rows[4].perks=("No Holds Barred","Corrupt Intervention","Rancor","Spirit Fury")
            store.add(rows,"TestSelf")
            en=store.tables("en")
            ru=store.tables("ru")
            self.assertEqual(ru["Встречи"][1][10],"Воля к жизни (Решающий удар)")
            self.assertEqual(en["Встречи"][1][10],t.WILL_TO_LIVE)
            self.assertEqual(ru["Матчи"][1][10],"Все средства хороши (Мертвая хватка)")
            self.assertEqual(ru["Матчи (убийца)"][1][10],ru["Матчи"][1][10])
            self.assertEqual(ru["Матчи (выживший)"],en["Матчи (выживший)"])
            for tab in ("Мои перки","Перки","Билды"):
                self.assertEqual(ru[tab][0],en[tab][0])
                for a,b in zip(ru[tab][1:],en[tab][1:]):
                    self.assertEqual(a[6:],b[6:])
            self.assertEqual(store.tables("en"),en)
            store.export(d,"ru")
            with (Path(d)/"Матчи.csv").open(encoding="utf-8-sig",newline="") as f:
                self.assertEqual(list(csv.reader(f,delimiter=";"))[1][10],ru["Матчи"][1][10])
            with closing(sqlite3.connect(store.path)) as db:
                saved=json.loads(db.execute("SELECT perks FROM encounters WHERE slot=1").fetchone()[0])
                self.assertEqual(saved[0],t.WILL_TO_LIVE)

class PerkImageTests(unittest.TestCase):
    def glyph(self, kind, dim=255):
        # Original synthetic geometric test glyphs, not actual game artwork.
        im=Image.new("RGB",(52,52),(65,40,75))
        d=ImageDraw.Draw(im)
        if kind==0:
            d.rectangle((21,15,28,36),fill=(dim,dim,dim))
            d.rectangle((14,21,35,28),fill=(dim,dim,dim))
        else:
            d.ellipse((15,15,36,36),outline=(dim,dim,dim),width=4)
        return im

    def test_matching_and_rejection(self):
        with tempfile.TemporaryDirectory() as d:
            refs=t.PerkReferences(Path(d)/"refs.json")
            refs.add("survivor","Bond",t.scoreboard_feature(self.glyph(0)))
            refs.add("survivor","Lithe",t.scoreboard_feature(self.glyph(1)))
            self.assertEqual(refs.suggest(self.glyph(0,140),"survivor")[0],"Bond")
            self.assertIsNone(refs.suggest(self.glyph(0),"killer")[0])
            self.assertIsNone(refs.suggest(Image.new("RGB",(52,52),"black"),"survivor")[0])
            refs.save()
            self.assertEqual(t.PerkReferences(refs.path).count(),2)

    def test_import_zip_without_extraction(self):
        import io
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);zip_path=root/"icons.zip"
            im=Image.new("RGBA",(128,128),(0,0,0,0))
            ImageDraw.Draw(im).rectangle((35,25,75,95),fill=(255,255,255,255))
            raw=io.BytesIO();im.save(raw,format="PNG")
            with zipfile.ZipFile(zip_path,"w") as z:
                z.writestr("Perks/Example/T_UI_iconPerks_Bond.png",raw.getvalue())
                z.writestr("Perks/Example/T_UI_iconPerks_UnknownIdentifier.png",raw.getvalue())
                z.writestr("Items/T_UI_item.png",raw.getvalue())
            refs=t.PerkReferences(root/"refs.json")
            self.assertEqual(refs.import_pack(zip_path),(1,1))
            self.assertEqual(refs.count(),1)
            self.assertFalse((root/"Perks").exists())

    def test_builtin_signatures_and_local_learning_are_separate(self):
        with tempfile.TemporaryDirectory() as d:
            local=Path(d)/"local.json"
            builtin=Path(d)/"builtin.tsv"
            features=[t.scoreboard_feature(self.glyph(i)) for i in (0,1)]
            builtin.write_text("# simhash-rademacher-256-v1\n" + "".join(
                f"survivor\t{name}\t{t.perk_signature(feature).tobytes().hex()}\n"
                for name,feature in zip(("Bond","Lithe"),features)),encoding="utf-8")
            original=builtin.read_bytes()
            refs=t.PerkReferences(local,builtin)
            self.assertEqual(refs.count(),2)
            self.assertEqual(refs.suggest(self.glyph(0),"survivor")[0],"Bond")
            self.assertIsNone(refs.suggest(self.glyph(0),"killer")[0])
            self.assertTrue(refs.add("survivor","Bond",features[0]))
            refs.save()
            self.assertEqual(builtin.read_bytes(),original)
            self.assertEqual(len(__import__("json").loads(local.read_text())),1)
            self.assertEqual(t.PerkReferences(local,builtin).count(),2)

    def test_shipped_database_covers_catalog_and_has_no_pixel_vectors(self):
        refs=t.PerkReferences()
        expected={(role,name) for role,names in t.MODEL_PERK_NAMES.items() for name in names}
        self.assertTrue(expected <= set(refs.builtin))
        self.assertTrue(all(v.shape==(t.PERK_SIGNATURE_BITS,)
                            for vectors in refs.builtin.values() for v in vectors))
        self.assertEqual(t.perk_icon_name("Perks/Ion/T_iconPerks_BoonExponential.png"),
                         ("survivor","Boon: Exponential"))
        self.assertEqual(t.perk_icon_name("Perks/Umbra/IconPerks_SelfAware.png"),
                         ("killer","Machine Learning"))
        self.assertIsNone(t.perk_icon_name("Perks/Qatar/IconPerks_SelfAware.png"))

    def test_search_perks_by_substring_and_prefix(self):
        choices=["Déjà Vu","Scourge Hook: Pain Resonance","Rancor","Rapid Brutality","Overcome"]
        self.assertEqual(t.perk_search_choices(choices,"deja"),["Déjà Vu"])
        self.assertEqual(t.perk_search_choices(choices,"pain res"),["Scourge Hook: Pain Resonance"])
        self.assertEqual(t.perk_search_choices(choices,"ra"),["Rancor","Rapid Brutality"])
        self.assertEqual(t.perk_search_choices(choices,""),choices)
        self.assertEqual(t.perk_search_choices(choices,"not a perk"),[])

    def test_dim_model_consensus_and_complete_ranking(self):
        from unittest.mock import patch
        self.assertEqual(t.choose_perk_candidate([("Déjà Vu",.88),("Bond",.85)],
                                                 [("Déjà Vu",.82),("Bond",.80)]),"Déjà Vu")
        self.assertIsNone(t.choose_perk_candidate([("Resilience",.88),("Bond",.879)],
                                                   [("Resilience",.82),("Bond",.819)]))
        refs=t.PerkReferences()
        shape=[("Resilience",.88),("Bond",.85),("Lithe",.80),("Déjà Vu",.79)]
        frame=[("Déjà Vu",.92),("Bond",.87),("Lithe",.84),("Resilience",.81),("Adrenaline",.79)]
        with patch.object(refs,"model_rank",side_effect=[shape,frame,[]]):
            _,ranked=refs.suggest(self.glyph(0),"survivor")
        self.assertEqual([n for n,_ in ranked],["Déjà Vu","Resilience","Bond","Lithe","Adrenaline"])

    def test_model_consensus_and_disagreement(self):
        self.assertEqual(t.choose_perk_candidate([("Bond",.91),("Lithe",.89)],
                                                  [("Bond",.86),("Lithe",.84)]),"Bond")
        self.assertIsNone(t.choose_perk_candidate([("Bond",.97),("Lithe",.75)],
                                                    [("Lithe",.97),("Bond",.75)]))
        self.assertIsNone(t.choose_perk_candidate([("Decisive Strike",.99),("Will to Live",.99)],
                                                    [("Decisive Strike",.99),("Will to Live",.99)]))
        self.assertEqual(t.choose_perk_candidate([("Infectious Fright",.79),("Rancor",.75)],
                                                  [("Rapid Brutality",.95),("Rancor",.85)]),"Rapid Brutality")

    def test_same_perk_names_do_not_compete(self):
        shape=[("Decisive Strike",.98),("Will to Live",.98),("Bond",.90)]
        frame=[("Will to Live",.97),("Decisive Strike",.97),("Bond",.88)]
        self.assertEqual(t.choose_perk_candidate(shape,frame),t.WILL_TO_LIVE)
        self.assertIsNone(t.choose_perk_candidate(shape,[("Bond",.99),("Will to Live",.85)]))
        self.assertEqual(t.canonical_perk("Decisive Strike","survivor"),t.WILL_TO_LIVE)
        self.assertEqual(t.canonical_perk("Will to Live","survivor"),t.WILL_TO_LIVE)
        self.assertIsNone(t.canonical_perk("Decisive Strike","killer"))
        self.assertEqual(t.decode_perks('["Decisive Strike","Bond","Lithe","Adrenaline"]',"survivor")[0],t.WILL_TO_LIVE)
        self.assertEqual(t.normalize_perks(["Decisive Strike","Will to Live"],"survivor"),(None,None,None,None))
        self.assertEqual(t.perk_search_choices([t.WILL_TO_LIVE],"decisive"),[t.WILL_TO_LIVE])

    def test_every_dlc_rename_is_a_single_role_specific_identity(self):
        self.assertGreaterEqual(len(t.PERK_RENAMES),21)
        for role,current,former in t.PERK_RENAMES:
            with self.subTest(current=current):
                label=f"{current} ({former})"
                different="Bond" if role=="survivor" else "Rancor"
                for name in (current,former,label,f"{former} ({current})"):
                    self.assertEqual(t.canonical_perk(name,role),label)
                    self.assertIsNone(t.canonical_perk(name,"killer" if role=="survivor" else "survivor"))
                self.assertEqual(t.perk_search_choices([label,different],former),[label])
                self.assertEqual(t.perk_search_choices([label,different],current),[label])
                self.assertEqual(t.choose_perk_candidate(
                    [(current,.98),(former,.98),(different,.80)],
                    [(former,.97),(current,.97),(different,.79)]),label)
                self.assertIsNone(t.choose_perk_candidate(
                    [(current,.98),(former,.98),(different,.80)],
                    [(different,.99),(current,.80),(former,.80)]))
                self.assertEqual(t.normalize_perks([current,former],role),(None,None,None,None))
        self.assertEqual(t.canonical_perk("One Track Mind","killer"),"One-Track Mind (Friends 'til the End)")
        self.assertEqual(t.perk_icon_name("Perks/iconPerks_Jolt.png"),("killer","Surge"))

    def test_old_and_new_stored_labels_merge_in_stats(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            store=t.Store(Path(d)/"db.sqlite")
            for seed in (1,2):
                rows=make_rows(seed)
                rows[-1].perks=("No Holds Barred","Scourge Hook: Weeping Wounds","Gaining Steam","One-Track Mind")
                self.assertTrue(store.add(rows,"TestSelf"))
            old=["Deadlock","Scourge Hook: Gift of Pain","Batteries Included","Friends 'til the End"]
            with closing(sqlite3.connect(store.path)) as db, db:
                db.execute("UPDATE matches SET my_perks=? WHERE id=1",(json.dumps(old),))
            tabs=store.tables()
            names=[t.canonical_perk(name,"killer") for name in old]
            self.assertEqual(tabs["Матчи"][1][10:14],names)
            self.assertEqual(tabs["Матчи"][2][10:14],names)
            self.assertEqual({row[2]:row[3] for row in tabs["Мои перки"][1:]},{name:2 for name in names})
            self.assertEqual(len(tabs["Билды"])-1,1)
            self.assertEqual(tabs["Билды"][1][6],2)
            with closing(sqlite3.connect(store.path)) as db:
                self.assertEqual(json.loads(db.execute("SELECT my_perks FROM matches WHERE id=1").fetchone()[0]),old)

    def test_perk_crop_alignment_for_shifted_diamonds(self):
        image=Image.new("RGB",(2048,1148),(36,45,53))
        draw=ImageDraw.Draw(image)
        for x in (242,299,357,414):
            x-=4
            y=354+116*3+6
            draw.polygon([(x,y-23),(x+23,y),(x,y+23),(x-23,y)],fill=(75,45,91))
            draw.rectangle((x-2,y-2,x+2,y+2),fill=(200,200,200))
        for crop in t.perk_crops(image,4):
            self.assertEqual(crop.getpixel((26,26)),(200,200,200))

    def test_review_missing_and_uncertain_fields(self):
        row=make_rows()[0]
        row.notes="неуверенно прочитан ник; не удалось однозначно найти свой ник"
        self.assertEqual(t.review_field_warnings(row,row.character,row.nickname,"0","dead","player"),
                         {"nickname":"uncertain","status":"uncertain"})
        self.assertEqual(t.review_field_warnings(row,row.character,"","","unknown","skip"),
                         {"nickname":"missing","score":"missing","outcome":"missing","status":"uncertain"})
        row.notes=""
        self.assertEqual(t.review_field_warnings(row,row.character,"","0","dead","anonymous"),{})
        row.notes="неуверенно прочитан ник"
        self.assertEqual(t.review_field_warnings(row,row.character,"Corrected","0","dead","player",{"nickname"}),{})
        self.assertEqual(t.review_field_warnings(row,"","Corrected","0","dead","player",{"nickname"}),{"character":"missing"})

    def test_expanded_models_cover_both_roles_and_shapes(self):
        refs=t.PerkReferences()
        expected={(role,name) for role,names in t.MODEL_PERK_NAMES.items() for name in names}
        for mode in ("shape","frame","detail"):
            self.assertTrue(expected <= {(role,name) for m,role,name in refs.models if m==mode})
        self.assertTrue(all(len(h)==t.PERK_MODEL_BITS//8 for values in refs.models.values() for h in values))
        self.assertGreaterEqual(refs.count(),len({(role,t.unified_perk_name(name)) for role,name in expected}))
        self.assertIsNone(refs.suggest(Image.new("RGB",(52,52),"black"),"survivor")[0])

    def test_layout_all_twenty_slots(self):
        im=Image.new("RGB",(2048,1148),"black")
        crops=[c for slot in range(1,6) for c in t.perk_crops(im,slot)]
        self.assertEqual(len(crops),20)
        self.assertTrue(all(im.size==(52,52) for im in crops))

if __name__=="__main__":
    unittest.main()
