"""Versioned, data-only character/perk catalogs. No executable or artwork downloads."""
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import unicodedata
from urllib.request import HTTPRedirectHandler, Request, build_opener

URL = "https://raw.githubusercontent.com/awsyoo/dbd-tracker/main/assets/catalog.json"
LIMIT = 512 * 1024
ROLES = ("survivor", "killer")
_lock = threading.Lock()


def key(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s).casefold()
                   if c.isalnum() and not unicodedata.combining(c))


def character_key(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s).upper()
                   if c.isalnum() and not unicodedata.combining(c))


def _require(condition):
    if not condition:
        raise ValueError("Invalid or incompatible catalog")


def _name(s):
    return (isinstance(s, str) and 0 < len(s) <= 160 and s == s.strip()
            and s.isprintable() and bool(key(s)))


def _unique_pairs(pairs):
    result = {}
    for k, v in pairs:
        _require(k not in result)
        result[k] = v
    return result


def parse(raw):
    _require(len(raw) <= LIMIT)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs)


def validate(doc, previous=None):
    _require(isinstance(doc, dict) and set(doc) == {
        "schema", "revision", "game_patch", "perks", "characters", "perk_ru", "renames"})
    _require(type(doc["schema"]) is int and doc["schema"] == 1)
    _require(type(doc["revision"]) is int and 1 <= doc["revision"] <= 10**9)
    _require(isinstance(doc["game_patch"], str) and
             re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}[a-z]?", doc["game_patch"]))
    perks, chars, ru, renames = (doc[k] for k in ("perks", "characters", "perk_ru", "renames"))
    _require(isinstance(perks, dict) and set(perks) == set(ROLES))
    for names in perks.values():
        _require(isinstance(names, list) and 0 < len(names) <= 2000 and all(map(_name, names)))
        _require(len({key(n) for n in names}) == len(names))
    _require(isinstance(chars, dict) and 0 < len(chars) <= 1000)
    aliases = {}
    for name, data in chars.items():
        _require(_name(name) and isinstance(data, dict) and
                 {"role", "ru", "aliases"} <= set(data) <= {"role", "ru", "en", "aliases"})
        _require(data["role"] in ROLES and _name(data["ru"]) and _name(data.get("en", name)))
        a = data["aliases"]
        _require(isinstance(a, list) and len(a) <= 100 and all(map(_name, a)))
        for alias in (name, data["ru"], data.get("en", name), *a):
            _require(aliases.setdefault(character_key(alias), name) == name)
    _require(isinstance(ru, dict) and len(ru) <= 5000 and
             all(_name(k) and _name(v) for k, v in ru.items()))
    _require(isinstance(renames, (list, tuple)) and len(renames) <= 1000)
    identities = {}
    for row in renames:
        _require(isinstance(row, (list, tuple)) and len(row) == 3)
        role, current, former = row
        _require(role in ROLES and _name(current) and _name(former) and current != former and
                 current in perks[role] and current in ru and former in ru and
                 former not in perks[ROLES[1-ROLES.index(role)]])
        for n in (current, former):
            _require(n not in identities)
            identities[n] = current
    required = set().union(*map(set, perks.values()), identities)
    _require(required == set(ru))
    # Reject newly introduced ambiguous aliases, but permit historical localization
    # collisions already shipped (e.g. Iron Grasp / former Deadlock).
    def alias_groups(d):
        result = {}
        renamed = {n: current for _, current, former in d["renames"] for n in (current, former)}
        for role in ROLES:
            names = set(d["perks"][role]) | {former for r, _, former in d["renames"] if r == role}
            for n in names:
                for label in (n, d["perk_ru"][n]):
                    result.setdefault((role, key(label)), set()).add(renamed.get(n, n))
            for r, current, former in d["renames"]:
                if r == role:
                    for label in (f"{current} ({former})", f"{former} ({current})",
                                  f"{d['perk_ru'][current]} ({d['perk_ru'][former]})",
                                  f"{d['perk_ru'][former]} ({d['perk_ru'][current]})"):
                        result.setdefault((role, key(label)), set()).add(current)
        return result
    if previous is not None:
        _require(doc["revision"] >= previous["revision"])
        if doc["revision"] == previous["revision"]:
            _require(doc == previous)
        for role in ROLES:
            _require(set(previous["perks"][role]) <= set(perks[role]))
        for name, old in previous["characters"].items():
            _require(name in chars)
            new = chars[name]
            _require(all(new.get(k, name) == old.get(k, name) for k in ("role", "en", "ru"))
                     and set(old["aliases"]) <= set(new["aliases"]))
        _require(all(ru.get(n) == v for n, v in previous["perk_ru"].items()))
        _require(set(map(tuple, previous["renames"])) <= set(map(tuple, renames)))
        old_groups = alias_groups(previous)
        for alias, group in alias_groups(doc).items():
            _require(len(group) <= 1 or group <= old_groups.get(alias, set()))
    return doc


def read(path):
    with Path(path).open("rb") as f:
        return parse(f.read(LIMIT + 1))


def load(bundled, cache, floor):
    """Use the newest valid compatible catalog, including offline starts."""
    active = floor
    for path in (bundled, cache):
        if path is None:
            continue
        try:
            active = validate(read(path), active)
        except (OSError, ValueError, TypeError, RecursionError, KeyError):
            pass
    return active


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download():
    req = Request(URL, headers={"Accept": "application/json", "User-Agent": "DBD-Tracker-Catalog/1"})
    with build_opener(NoRedirect()).open(req, timeout=8) as response:
        return parse(response.read(LIMIT + 1))


def check(bundled, cache, active, *, fetch=download):
    """Fetch metadata and atomically stage it for next launch; never modify history."""
    with _lock:
        # A newly installed bundled catalog may be newer than the old cache.
        current = load(bundled, cache, active)
        candidate = validate(fetch(), current)
        if candidate["revision"] == current["revision"]:
            return current, False
        cache = Path(cache)
        cache.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=cache.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(candidate, f, ensure_ascii=False, allow_nan=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, cache)
        finally:
            Path(name).unlink(missing_ok=True)
        return candidate, True
