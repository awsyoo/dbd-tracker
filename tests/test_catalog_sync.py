import copy
import unittest

from dbd_tracker import catalog_updates as cat
from scripts import catalog_sync as sync


class CatalogSyncTests(unittest.TestCase):
    def setUp(self):
        # Stable, independent test data: tests must still pass after the
        # published catalog changes or a reviewer accepts state-only updates.
        survivor=["Bond"]+[f"Survivor Perk {i}" for i in range(10)]
        killer=[f"Killer Perk {i}" for i in range(10)]
        self.catalog={"schema":1,"revision":1,"game_patch":"10.3.2b",
                      "perks":{"survivor":survivor,"killer":killer},
                      "characters":{"TEST PERSON":{"role":"survivor","ru":"Тестовый человек","aliases":[]},
                                    "TEST KILLER":{"role":"killer","ru":"Тестовый убийца","aliases":[]}},
                      "perk_ru":{n:f"Название {i}" for i,n in enumerate(survivor+killer)},"renames":[]}
        self.previous={"schema":1,"patch":"10.3.2b","perks":{},"characters":{},"rename_hints":{}}
        for role,names in self.catalog["perks"].items():
            for i,n in enumerate(names):
                ident="bond" if n=="Bond" else f"{role}-{i}"
                self.previous["perks"][ident]={"name":n,"role":role,"owner":"Dwight" if n=="Bond" else n,"ru":self.catalog["perk_ru"][n]}
        for k,v in self.catalog["characters"].items():
            self.previous["characters"][k.lower().replace(" ","-")]={"name":k,"role":v["role"],"ru":v["ru"],"aliases":k}
        self.observed=copy.deepcopy(self.previous)

    def add_perk(self,name="Example Perk",ru="Пример навыка",owner="Example Person",ident="example-perk"):
        self.observed["perks"][ident]={"name":name,"role":"survivor","ru":ru,"owner":owner}

    def test_unchanged_snapshot_does_not_change_catalog(self):
        candidate,review=sync.propose(self.catalog,self.previous,self.observed)
        self.assertEqual(candidate,self.catalog)
        self.assertFalse(review)

    def test_add_bilingual_perk_without_overwriting_existing_titles(self):
        self.add_perk()
        candidate,review=sync.propose(self.catalog,self.previous,self.observed)
        self.assertIn("Example Perk",candidate["perks"]["survivor"])
        self.assertEqual(candidate["perk_ru"]["Example Perk"],"Пример навыка")
        self.assertEqual(candidate["revision"],self.catalog["revision"]+1)
        self.assertEqual(review[0][0],"Proposed perk")
        cat.validate(candidate,self.catalog)

    def test_missing_translation_and_short_character_name_require_review(self):
        self.add_perk(ru=None)
        self.observed["characters"]["example-person"]={"name":"Example Person","role":"survivor","ru":"Пример","aliases":""}
        candidate,review=sync.propose(self.catalog,self.previous,self.observed)
        self.assertEqual(candidate,self.catalog)
        self.assertTrue(any(row[0]=="Missing Russian perk title" for row in review))
        self.assertTrue(any(row[0]=="Review new character / possible rename" for row in review))

    def test_bilingual_full_character_adds_without_alias_guessing(self):
        self.observed["characters"]["example-person"]={"name":"Example Person","role":"survivor","ru":"Пример Персонаж","aliases":"Costume Alias"}
        candidate,review=sync.propose(self.catalog,self.previous,self.observed)
        self.assertEqual(candidate["characters"]["EXAMPLE PERSON"]["aliases"],[])
        self.assertEqual(review[0][0],"Proposed character")
        cat.validate(candidate,self.catalog)

    def test_rename_is_single_identity_and_old_name_retained(self):
        prev=next(k for k,v in self.previous["perks"].items() if v["name"]=="Bond")
        owner=self.observed["perks"].pop(prev)["owner"]
        self.add_perk(name="Example Bond Rename",owner=owner)
        self.observed["rename_hints"][prev]="example-perk"
        candidate,review=sync.propose(self.catalog,self.previous,self.observed)
        self.assertIn(["survivor","Example Bond Rename","Bond"],candidate["renames"])
        self.assertIn("Bond",candidate["perks"]["survivor"])
        cat.validate(candidate,self.catalog)
        self.assertTrue(any(row[0]=="Proposed rename" for row in review))

    def test_missing_perk_from_same_owner_is_not_automatically_added_as_new_identity(self):
        prev=next(k for k,v in self.previous["perks"].items() if v["name"]=="Bond")
        owner=self.observed["perks"].pop(prev)["owner"]
        self.add_perk(owner=owner)
        candidate,review=sync.propose(self.catalog,self.previous,self.observed)
        self.assertEqual(candidate,self.catalog)
        self.assertTrue(any(row[0]=="Review possible rename" for row in review))

    def test_alias_change_is_only_reported(self):
        first=next(iter(self.observed["characters"]))
        self.observed["characters"][first]["aliases"]+=" Example Outfit"
        candidate,review=sync.propose(self.catalog,self.previous,self.observed)
        self.assertEqual(candidate,self.catalog)
        self.assertTrue(any(row[0]=="Review alternate names / outfits" and "Example Outfit" in row[2] for row in review))

    def test_stale_or_truncated_source_rejected(self):
        self.observed["patch"]="1.0.0"
        with self.assertRaises(ValueError):
            sync.propose(self.catalog,self.previous,self.observed)
        self.observed=copy.deepcopy(self.previous)
        self.observed["perks"]={}
        with self.assertRaises(ValueError):
            sync.propose(self.catalog,self.previous,self.observed)

    def test_ambiguous_translation_is_not_added(self):
        self.add_perk(ru=self.catalog["perk_ru"]["Bond"])
        candidate,review=sync.propose(self.catalog,self.previous,self.observed)
        self.assertEqual(candidate,self.catalog)
        self.assertEqual(review[0][0],"Review ambiguous perk")

    def test_patch_does_not_advance_if_new_title_unverified(self):
        self.observed["patch"]="99.0.0"
        self.add_perk(ru=None)
        candidate,_=sync.propose(self.catalog,self.previous,self.observed)
        self.assertEqual(candidate["game_patch"],self.catalog["game_patch"])
        self.observed["perks"]["example-perk"]["ru"]="Пример навыка"
        candidate,_=sync.propose(self.catalog,self.previous,self.observed)
        self.assertEqual(candidate["game_patch"],"99.0.0")

    def test_network_reads_only_fixed_sources_at_pinned_commits(self):
        urls=[]
        def fetch(url):
            urls.append(url)
            return {"object":{"sha":"a"*40}} if "api.github.com" in url else {}
        sources=sync.fetch_sources(fetch)
        self.assertEqual(set(sources),{"toolbox","randomizer"})
        self.assertEqual(len(urls),9)
        self.assertTrue(all("/"+("a"*40)+"/data/" in url for url in urls if "raw.githubusercontent.com" in url))

    def test_parser_checks_lengths_duplicates_and_translation_coverage(self):
        # Synthetic fixture with the same field structure and minimum plausible
        # roster size, without borrowing third-party text or images.
        perks=[{"id":f"perk-{i}","name":f"Perk {i}","role":"survivor","character":None} for i in range(200)]
        localized=[{"slug":p["id"],"role":p["role"],"name":{"en":p["name"],"ru":f"Перк {i}"},"character":None} for i,p in enumerate(perks)]
        chars={role:[{"id":f"{role}-{i}","name":f"{role} {i}","aliases":"","perks":[]} for i in range(30)] for role in cat.ROLES}
        data={"toolbox":{"meta.json":{"patch":"10.3.2b","counts":{"perks":200,"killers":30,"survivors":30}},
                          "perks.json":perks,"killers.json":chars["killer"],"survivors.json":chars["survivor"]},
              "randomizer":{"perks.json":localized,"character-translations.ru.json":{f"{role} {i}":f"Персонаж {i}" for role in cat.ROLES for i in range(30)},
                            "perk-slug-aliases.json":{"aliases":{}}}}
        observed=sync.source_snapshot(data)
        self.assertEqual(len(observed["perks"]),200)
        self.assertEqual(observed["perks"]["perk-0"]["ru"],"Перк 0")
        truncated=copy.deepcopy(data);truncated["randomizer"]["perks.json"]=[]
        with self.assertRaises(ValueError):sync.source_snapshot(truncated)
        duplicate=copy.deepcopy(data);duplicate["toolbox"]["perks.json"][0]=duplicate["toolbox"]["perks.json"][1]
        with self.assertRaises(ValueError):sync.source_snapshot(duplicate)


if __name__=="__main__":
    unittest.main()
