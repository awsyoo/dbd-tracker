"""Propose additive catalog updates from public bilingual metadata.

Only names, roles, source IDs and alias strings are retained. No descriptions,
images, game API, player data or downloaded code are used.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import re
from urllib.request import Request, build_opener

from dbd_tracker import catalog_updates as cat

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "assets/catalog.json"
STATE = ROOT / "assets/catalog-source-state.json"
TOOLBOX = "ARBSOLUTIONS/dbd-toolbox"
RANDOMIZER = "flexeykinDev/dbd-perk-randomizer"
FILES = {
    "toolbox": (TOOLBOX, ("meta.json", "perks.json", "killers.json", "survivors.json")),
    "randomizer": (RANDOMIZER, ("perks.json", "character-translations.ru.json", "perk-slug-aliases.json")),
}
SOURCE_LIMIT = 2 * 1024 * 1024
SLUG = re.compile(r"[a-z0-9][a-z0-9._-]{0,159}")
PATCH = re.compile(r"(\d{1,3})\.(\d{1,3})\.(\d{1,3})([a-z]?)")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def name(value):
    return (cat._name(value) and not any(ch in value for ch in "<>`@\\")
            and not any(ord(ch) in range(0x202a, 0x202f) or ord(ch) in range(0x2066, 0x206a) for ch in value))


def russian(value):
    return name(value) and bool(re.search(r"[А-Яа-яЁё]", value))


def patch_key(value):
    require(isinstance(value, str) and PATCH.fullmatch(value), "Invalid source patch")
    a, b, c, letter = PATCH.fullmatch(value).groups()
    return int(a), int(b), int(c), letter


def request_json(url):
    req = Request(url, headers={"Accept": "application/json", "User-Agent": "DBD-Tracker-Catalog-Maintainer/1"})
    # Fixed GitHub endpoints only; never follow a redirect to external hosts.
    with build_opener(cat.NoRedirect()).open(req, timeout=20) as response:
        raw = response.read(SOURCE_LIMIT + 1)
    require(len(raw) <= SOURCE_LIMIT, "Source response too large")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=cat._unique_pairs)


def fetch_sources(fetch=request_json):
    data = {}
    for label, (repo, files) in FILES.items():
        # Resolve the branch once so files cannot come from different revisions.
        sha = fetch(f"https://api.github.com/repos/{repo}/git/ref/heads/main")["object"]["sha"]
        require(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha), "Invalid source commit")
        data[label] = {file: fetch(f"https://raw.githubusercontent.com/{repo}/{sha}/data/{file}") for file in files}
    return data


def source_snapshot(data):
    toolbox, randomizer = data["toolbox"], data["randomizer"]
    meta = toolbox["meta.json"]
    patch_key(meta["patch"])
    raw_perks = toolbox["perks.json"]
    raw_ru = randomizer["perks.json"]
    require(isinstance(raw_perks, list) and 200 <= len(raw_perks) <= 2000, "Incomplete English perk list")
    require(isinstance(raw_ru, list) and 200 <= len(raw_ru) <= 2000, "Incomplete Russian perk list")
    require(meta["counts"]["perks"] == len(raw_perks), "English perk count disagrees with metadata")
    ru_by_name, ru_by_slug = {}, {}
    for row in raw_ru:
        role, en, slug = row["role"], row["name"]["en"], row["slug"]
        require(role in cat.ROLES and name(en) and isinstance(slug, str) and SLUG.fullmatch(slug), "Invalid localized perk entry")
        k = (role, cat.key(en))
        require(k not in ru_by_name and slug not in ru_by_slug, "Duplicate localized perk entry")
        ru_by_name[k] = row
        ru_by_slug[slug] = row
    perks, identities = {}, set()
    matched = 0
    for row in raw_perks:
        ident, en, role, owner = row["id"], row["name"], row["role"], row.get("character")
        require(isinstance(ident, str) and SLUG.fullmatch(ident) and ident not in perks
                and name(en) and role in cat.ROLES and (owner is None or name(owner)), "Invalid English perk entry")
        k = (role, cat.key(en))
        require(k not in identities, "Duplicate English perk identity")
        identities.add(k)
        localized = ru_by_name.get(k)
        if localized: matched += 1
        ru = localized["name"].get("ru") if localized else None
        perks[ident] = {"name": en, "role": role, "owner": owner,
                        "ru": ru if russian(ru) else None}
    require(matched >= len(raw_perks)*0.65, "Localization source coverage too low")
    translations = randomizer["character-translations.ru.json"]
    require(isinstance(translations, dict) and len(translations) >= 50, "Incomplete character translations")
    characters = {}
    for role, file, count_key in (("killer","killers.json","killers"),("survivor","survivors.json","survivors")):
        entries = toolbox[file]
        require(isinstance(entries, list) and 20 <= len(entries) <= 500 and
                len(entries) == meta["counts"][count_key], "Incomplete character roster")
        for row in entries:
            ident, en, aliases = row["id"], row["name"], row.get("aliases", "")
            require(isinstance(ident, str) and SLUG.fullmatch(ident) and ident not in characters
                    and name(en) and isinstance(aliases, str) and len(aliases) <= 1000
                    and (not aliases or aliases.isprintable()), "Invalid character")
            # Match by exact English name, or by at least two exact perk names
            # belonging to the same source character. Short first names are not
            # sufficient to identify a new survivor.
            owners = []
            for pid in row.get("perks", []):
                perk = perks.get(pid)
                if perk and perk["role"] == role:
                    localized = ru_by_name.get((role, cat.key(perk["name"])))
                    if localized and name(localized.get("character")):
                        owners.append(localized["character"])
            ru_key = en if en in translations else None
            if not ru_key and len(owners) >= 2 and len(set(owners)) == 1:
                ru_key = owners[0]
            ru = translations.get(ru_key)
            if not russian(ru): ru = None
            # Toolbox aliases are one unstructured string, not separate skins.
            # Retain the original name list for review; never split it on whitespace.
            characters[ident] = {"name": en, "role": role, "ru": ru,
                                  "aliases": aliases}
    rename_hints = randomizer["perk-slug-aliases.json"]["aliases"]
    require(isinstance(rename_hints, dict) and len(rename_hints) <= 1000, "Invalid rename hints")
    for old,new in rename_hints.items():
        require(SLUG.fullmatch(old) and isinstance(new,str) and SLUG.fullmatch(new), "Invalid rename hint")
    return {"schema":1,"patch":meta["patch"],"perks":perks,"characters":characters,"rename_hints":rename_hints}


def propose(current, previous, observed):
    """Return candidate + bounded review rows; never remove a stored identity."""
    cat.validate(current)
    require(previous["schema"] == observed["schema"] == 1, "Unsupported observation schema")
    require(patch_key(observed["patch"]) >= patch_key(previous["patch"]), "Source patch rolled back")
    for field in ("perks","characters"):
        old_ids = set(previous[field])
        require(len(old_ids & set(observed[field])) >= len(old_ids)*0.85, "Source list unexpectedly changed")
    candidate = copy.deepcopy(current)
    review = []
    unresolved = False
    def note(kind, label, detail=""):
        review.append((kind,label,detail))
    def add(mutator):
        trial = copy.deepcopy(candidate)
        mutator(trial)
        trial["revision"] = current["revision"] + 1
        try:
            cat.validate(trial,current)
        except (ValueError,TypeError,KeyError):
            return False
        candidate.clear();candidate.update(trial)
        return True
    old_perks = previous["perks"]
    new_perks = observed["perks"]
    disappeared = {k:v for k,v in old_perks.items() if k not in new_perks}
    # Include historical titles, even when absent in the raw recognition list.
    known = {(r,cat.key(n)) for r,ns in current["perks"].items() for n in ns}
    known |= {(r,cat.key(n)) for r,a,b in current["renames"] for n in (a,b)}
    paired = {cat.key(n) for _,a,b in current["renames"] for n in (a,b)}
    for ident,p in sorted(new_perks.items()):
        en, role, ru = p["name"],p["role"],p["ru"]
        old = old_perks.get(ident)
        if (role,cat.key(en)) in known:
            if old and old["name"]!=en:note("Review source spelling",en,old["name"])
            if old and old["ru"] != ru and ru and cat.key(current["perk_ru"].get(en,"")) != cat.key(ru):
                note("Review translation",en,ru)
            continue
        other = next(r for r in cat.ROLES if r!=role)
        other_names=set(candidate["perks"][other])
        other_names.update(n for r,a,b in candidate["renames"] if r==other for n in (a,b))
        other_keys={cat.key(n) for n in other_names} | {cat.key(candidate["perk_ru"][n]) for n in other_names}
        if cat.key(en) in other_keys or (ru and cat.key(ru) in other_keys):
            unresolved=True;note("Review ambiguous perk",en,ru or "");continue
        # Same ID change, explicit slug redirect, or removed perk with same owner:
        # a rename must not silently become a second statistical identity.
        hinted = [old_perks[k] for k,v in observed["rename_hints"].items()
                  if v == ident and k in old_perks and k not in new_perks]
        possible = [p0 for p0 in disappeared.values() if p0["role"] == role and p0["owner"] == p["owner"]]
        if old and old["name"] != en:
            hinted.append(old)
        prior = {p0["name"]:p0 for p0 in hinted}
        if prior or possible:
            if len(prior)==1 and ru:
                former, previous_perk = next(iter(prior.items()))
                if (previous_perk["role"]==role and former in current["perks"][role]
                    and cat.key(former) not in paired and all(cat.key(v["name"])!=cat.key(former) for v in new_perks.values())):
                    def rename(d):
                        d["perks"][role].append(en)
                        d["perk_ru"][en]=ru
                        d["renames"].append([role,en,former])
                    if add(rename):
                        note("Proposed rename",en,former+" → "+en+" / "+ru)
                        continue
            unresolved=True
            note("Review possible rename",en,", ".join(sorted({p0["name"] for p0 in [*prior.values(),*possible]})))
            continue
        if not ru:
            unresolved=True
            note("Missing Russian perk title",en)
            continue
        def perk(d):
            d["perks"][role].append(en)
            d["perk_ru"][en]=ru
        if add(perk): note("Proposed perk",en,ru)
        else: unresolved=True;note("Review ambiguous perk",en,ru)
    for ident,p in sorted(disappeared.items()):
        if not any(p["name"]==former for _,_,former in candidate["renames"]):
            note("Source removed perk (retained)",p["name"])
    char_known = {cat.character_key(n):v["role"] for k,v in current["characters"].items()
                  for n in (k,v.get("en",k),v["ru"],*v["aliases"])}
    for ident,p in sorted(observed["characters"].items()):
        en,role,ru=p["name"],p["role"],p["ru"]
        old=previous["characters"].get(ident)
        if cat.character_key(en) in char_known:
            if char_known[cat.character_key(en)]!=role:
                unresolved=True;note("Review character role mismatch",en,role);continue
            if old and old["aliases"]!=p["aliases"]:
                note("Review alternate names / outfits",en,old["aliases"]+" → "+p["aliases"])
            if old and old["ru"]!=ru and ru:
                note("Review character translation",en,ru)
            continue
        if old or not ru or (role=="survivor" and len(en.split())>1 and len(ru.split())<2):
            unresolved=True
            note("Review new character / possible rename",en,ru or "Missing Russian title")
            continue
        def character(d):
            d["characters"][en.upper()]={"role":role,"en":en,"ru":ru,"aliases":[]}
        if add(character): note("Proposed character",en,ru)
        else: unresolved=True;note("Review ambiguous character",en,ru)
    for ident,p in sorted(previous["characters"].items()):
        if ident not in observed["characters"]:
            note("Source removed character (retained)",p["name"])
    # Report new explicit source aliases even if both titles already exist;
    # merging an existing identity without review is not safe.
    for old,new in sorted(observed["rename_hints"].items()):
        if previous["rename_hints"].get(old)!=new:
            note("New source rename hint",old,new)
    if not unresolved and patch_key(observed["patch"])>patch_key(current["game_patch"]):
        candidate["game_patch"]=observed["patch"]
        candidate["revision"]=current["revision"]+1
    cat.validate(candidate,current)
    return candidate,review


def dump(path,value,*,sort_keys=True):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,sort_keys=sort_keys)+"\n",encoding="utf-8")


def printable(value):
    # Markdown only; disable mentions, HTML and inline formatting from source.
    value=str(value).replace("@","＠").replace("<","＜").replace(">","＞")
    return value.replace("|","\\|").replace("`","\u02cb").replace("\n"," ").replace("\r"," ")


def report_text(observed, candidate, review):
    lines=["## Catalog review / Проверка каталога","",
           f"English source patch: {observed['patch']}. Proposed catalog revision: {candidate['revision']}.",
           "", "Names are proposals, not verified in-game translations. Review the diff before merging.",
           "Spelling changes, uncertain translations and unstructured outfit aliases require manual review.",
           "",f"Sources: [DBD-Toolbox](https://github.com/{TOOLBOX}), [DBD Perk Randomizer](https://github.com/{RANDOMIZER}).",""]
    if review:
        lines += ["| Action | Name | Detail |","| --- | --- | --- |"]
        lines += ["| "+" | ".join(map(printable,row))+" |" for row in review]
    else: lines.append("No new or ambiguous catalog identities detected.")
    return "\n".join(lines)+"\n"


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--source-file",type=Path,help="Offline source fixture (same structure as fetched data)")
    parser.add_argument("--report",type=Path,required=True)
    parser.add_argument("--initialize",action="store_true",help="Create initial source state without changing catalog")
    args=parser.parse_args()
    data=json.loads(args.source_file.read_text(encoding="utf-8")) if args.source_file else fetch_sources()
    observed=source_snapshot(data)
    current=cat.read(CATALOG)
    if args.initialize:
        require(not STATE.exists(),"Initial state already exists")
        dump(STATE,observed)
        args.report.write_text("Initial source state recorded.\n",encoding="utf-8")
        return
    previous=json.loads(STATE.read_text(encoding="utf-8"))
    candidate,review=propose(current,previous,observed)
    # If upstream is unchanged, don't reopen a PR just because a reviewer
    # previously accepted the observation but not its proposed catalog edit.
    if observed!=previous:
        if candidate!=current: dump(CATALOG,candidate,sort_keys=False)
        dump(STATE,observed)
    else:
        review=[]
        candidate=current
    args.report.write_text(report_text(observed,candidate,review),encoding="utf-8")
    print(f"Catalog revision {current['revision']} → {candidate['revision']}; {len(review)} review entries")


if __name__ == "__main__":
    main()
