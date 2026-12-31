"""Versioned, local-only ZIP transfer. Never extract paths or execute imported SQL."""
from contextlib import closing
from dbd_tracker.storage.database import read as storage_read, write as storage_write
from uuid import NAMESPACE_URL, UUID, uuid5
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unicodedata
import zipfile

FORMAT = "dbd-tracker-transfer"
VERSION = 2
LIMIT = 128 * 1024 * 1024
GROUPS = {
    "history": ("matches", "encounters", "match_capture_aliases"),
    "timeline": ("timeline_sessions", "timeline_events", "timeline_feedback"),
    "players": ("player_identity_labels", "player_twitch_candidates"),
}
COLUMNS = {
    "matches": "id fingerprint played_at my_role my_character my_score anonymous_count bot_count skipped_count my_outcome dead_count escape_count left_count outcome_count my_perks my_slot manually_edited map_id uuid",
    "encounters": "match_id slot nickname nickname_key character role relation score outcome status perks",
    "match_capture_aliases": "fingerprint match_id",
    "player_identity_labels": "match_id slot nickname_key label",
    "player_twitch_candidates": "nickname_key login checked_at",
    "timeline_sessions": "id match_id started_at duration_ms status partial names participants",
    "timeline_events": "id session_id participant_id type category timestamp_ms detected_at duration_ms source confidence payload raw_text",
    "timeline_feedback": "id session_id event_id timestamp_ms verdict note",
}
COLUMNS = {k: v.split() for k, v in COLUMNS.items()}
PREFERENCES = ("my_nickname", "language", "auto_review_min_confidence", "auto_check_updates", "auto_check_catalog",
               "timeline_enabled", "auto_record_matches", "map_tracking_enabled", "capture_fps", "capture", "ui_animations", "chase_merge_gap")
LAYOUT = {
    "settings.json": {"x": (0, 1), "y": (0, 1), "size": (10, 65), "opacity": (15, 100)},
    "hook-timers.json": {"scale": (70, 130), "opacity": (30, 100), "profiles": None},
    "streamers.json": {"badge_x": (-.15, .15), "badge_y": (-.15, .15), "badge_scale": (70, 150)},
}


def _number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def clean_preferences(value):
    from dbd_tracker.capture_rates import normalize_rates
    from dbd_tracker.capture.config import normalize_capture
    if not isinstance(value, dict) or set(value) - set(PREFERENCES):
        raise ValueError("Invalid preferences")
    out = dict(value)
    for k, v in out.items():
        if k == "my_nickname":
            if not isinstance(v, str) or len(v) > 256 or not v.strip(): raise ValueError("Invalid nickname")
        elif k == "language":
            if v not in ("en", "ru"): raise ValueError("Invalid language")
        elif k == "auto_review_min_confidence":
            if not _number(v, 0, 1): raise ValueError("Invalid confidence")
        elif k == "chase_merge_gap":
            if not _number(v, 0, 30): raise ValueError("Invalid chase merge gap")
        elif k == "capture_fps":
            if not isinstance(v, dict): raise ValueError("Invalid capture rates")
            out[k] = normalize_rates(v)
        elif k == "capture":
            if not isinstance(v, dict): raise ValueError("Invalid capture settings")
            out[k] = normalize_capture(v)
        elif type(v) is not bool: raise ValueError("Invalid preference")
    return out


def clean_layout(value):
    from dataclasses import asdict
    from dbd_tracker.hook_timers import HudProfile
    if not isinstance(value, dict) or set(value) - set(LAYOUT):
        raise ValueError("Invalid overlay layout")
    out = {}
    for name, fields in value.items():
        if not isinstance(fields, dict) or set(fields) - set(LAYOUT[name]):
            raise ValueError("Invalid overlay settings")
        out[name] = {}
        for key, v in fields.items():
            if key == "profiles":
                if not isinstance(v, dict) or set(v) - {"survivor", "killer"}:
                    raise ValueError("Invalid HUD profiles")
                profiles = {}
                for role, raw in v.items():
                    profile = HudProfile.load(raw)
                    if profile is None: raise ValueError("Invalid HUD profile")
                    profiles[role] = asdict(profile)
                out[name][key] = profiles
            else:
                if not _number(v, *LAYOUT[name][key]): raise ValueError("Invalid overlay position")
                out[name][key] = int(v) if key in ("size", "opacity", "scale", "badge_scale") else v
    return out


def layout_snapshot(folder):
    result = {}
    for name, keys in LAYOUT.items():
        try:
            raw = json.loads((Path(folder)/name).read_text(encoding="utf-8"))
            result.update(clean_layout({name: {k: raw[k] for k in keys if k in raw}}))
        except (OSError, ValueError, TypeError): pass
    return result


def _encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f: f.write(data)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def snapshot(db_path, groups, cfg, overlay_dir):
    from dbd_tracker.timeline import TimelineStore
    groups = set(groups)
    if not groups or groups - {*GROUPS, "settings", "layout"} or (groups & {"timeline", "players"} and "history" not in groups):
        raise ValueError("Select data to export; timeline and player metadata require history")
    tables = {}
    if "timeline" in groups: TimelineStore(db_path)
    with storage_read(db_path) as db:
        db.row_factory = sqlite3.Row
        for group, names in GROUPS.items():
            if group not in groups: continue
            for name in names:
                where = ""
                if name == "timeline_sessions": where = " WHERE match_id IN (SELECT id FROM matches) AND status<>'recording'"
                elif name in ("timeline_events", "timeline_feedback"):
                    where = " WHERE session_id IN (SELECT id FROM timeline_sessions WHERE match_id IN (SELECT id FROM matches) AND status<>'recording')"
                tables[name] = [dict(r) for r in db.execute("SELECT "+",".join(COLUMNS[name])+" FROM "+name+where)]
    return {"format": FORMAT, "version": VERSION, "groups": sorted(groups), "tables": tables,
            "settings": clean_preferences({k:cfg[k] for k in PREFERENCES if k in cfg and (k!="my_nickname" or cfg[k])}) if "settings" in groups else {},
            "layout": layout_snapshot(overlay_dir) if "layout" in groups else {}}


def write_archive(path, data):
    validate(data)
    payload = _encode(data)
    if len(payload) > LIMIT: raise ValueError("Archive exceeds 128 MB uncompressed")
    path = Path(path)
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    os.close(fd)
    try:
        with zipfile.ZipFile(name, "w", compression=zipfile.ZIP_DEFLATED) as z: z.writestr("transfer.json", payload)
        os.replace(name, path)
    finally: Path(name).unlink(missing_ok=True)


def read_archive(path):
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        if len(entries)!=1 or entries[0].filename!="transfer.json" or not 0 < entries[0].file_size <= LIMIT:
            raise ValueError("Unsupported or oversized DBD Tracker archive")
        with z.open(entries[0]) as f: raw = f.read(LIMIT+1)
    if len(raw)>LIMIT: raise ValueError("Archive exceeds 128 MB uncompressed")
    data = json.loads(raw)
    validate(data)
    return data


def validate(data):
    if not isinstance(data, dict) or data.get("format") != FORMAT or type(data.get("version")) is not int or data["version"] not in (1, VERSION):
        raise ValueError("Unsupported DBD Tracker archive version")
    groups=data.get("groups")
    if not isinstance(groups,list) or any(not isinstance(g,str) for g in groups): raise ValueError("Invalid archive groups")
    gs=set(groups)
    if not gs or len(gs)!=len(groups) or gs-{*GROUPS,"settings","layout"} or (gs & {"timeline","players"} and "history" not in gs):
        raise ValueError("Invalid archive groups")
    tables=data.get("tables")
    if not isinstance(tables,dict) or set(tables)!={t for g in gs for t in GROUPS.get(g,())}:
        raise ValueError("Invalid archive tables")
    for name, rows in tables.items():
        if not isinstance(rows,list): raise ValueError("Invalid archive rows")
        for r in rows:
            expected=set(COLUMNS[name])
            if data["version"]==1 and name=="matches":expected.remove("uuid")
            if not isinstance(r,dict) or set(r)!=expected: raise ValueError("Invalid archive columns")
            for k,v in r.items():
                if k=="id" and name=="timeline_sessions" or k=="session_id":
                    if not isinstance(v,str) or not v or len(v)>256: raise ValueError("Invalid session ID")
                elif k in ("id","match_id","slot","event_id","participant_id","my_score","score","anonymous_count","bot_count","skipped_count","dead_count","escape_count","left_count","outcome_count","my_slot","manually_edited","duration_ms","timestamp_ms","partial"):
                    nullable=k in ("event_id","participant_id","duration_ms","dead_count","escape_count","left_count","score","my_score") and not (k=="duration_ms" and name=="timeline_sessions")
                    if not (v is None and nullable) and (type(v) is not int or not -(2**63)<=v<2**63):
                        raise ValueError("Invalid integer value")
                elif k in ("checked_at","confidence"):
                    if not _number(v,-1e15,1e15): raise ValueError("Invalid numeric value")
                elif not (v is None and k in ("raw_text","map_id")) and not isinstance(v,str): raise ValueError("Invalid text value")
            for k in ("my_perks","perks","names","participants","payload"):
                if k in r:
                    parsed=json.loads(r[k])
                    if k in ("my_perks","perks"):
                        if not isinstance(parsed,list) or any(p is not None and not isinstance(p,str) for p in parsed): raise ValueError("Invalid perks")
                    elif not isinstance(parsed,dict): raise ValueError("Invalid timeline JSON")
                    elif k=="participants" and any(not isinstance(p,dict) for p in parsed.values()): raise ValueError("Invalid timeline participants")
            if "fingerprint" in r and not re.fullmatch(r"(?:[0-9a-f]{64}|session:[0-9a-f]{32})",r["fingerprint"]): raise ValueError("Invalid match fingerprint")
            if "uuid" in r and not re.fullmatch(r"[0-9a-f]{32}",r["uuid"]):raise ValueError("Invalid match UUID")
            if name=="player_twitch_candidates":
                from dbd_tracker.twitch_api import LOGIN
                if not LOGIN.fullmatch(r["login"]):raise ValueError("Invalid Twitch channel")
            if name=="encounters":
                if r["status"] not in ("player","anonymous","skip","bot") or (r["status"]!="player" and r["nickname"]): raise ValueError("Invalid participant privacy")
                if r["nickname_key"]!=unicodedata.normalize("NFC",r["nickname"].strip()).casefold(): raise ValueError("Invalid nickname key")
    matches={r["id"] for r in tables.get("matches",())}
    sessions={r["id"] for r in tables.get("timeline_sessions",())}
    events={r["id"]:r["session_id"] for r in tables.get("timeline_events",())}
    for name, rows in tables.items():
        for r in rows:
            if "match_id" in r and r["match_id"] not in matches: raise ValueError("Missing match")
            if "session_id" in r and r["session_id"] not in sessions: raise ValueError("Missing timeline session")
            if name=="timeline_feedback" and r["event_id"] is not None and events.get(r["event_id"])!=r["session_id"]: raise ValueError("Missing timeline event")
            if name=="timeline_sessions" and r["status"]=="recording": raise ValueError("Active sessions cannot be imported")
    for name,keys in {"matches":("id",),"encounters":("match_id","slot"),"match_capture_aliases":("fingerprint",),"player_identity_labels":("match_id","slot"),"player_twitch_candidates":("nickname_key","login"),"timeline_sessions":("id",),"timeline_events":("id",),"timeline_feedback":("id",)}.items():
        rows=tables.get(name,[])
        if len({tuple(r[k] for k in keys) for r in rows})!=len(rows): raise ValueError("Duplicate archive records")
    if len({r["fingerprint"] for r in tables.get("matches",[])})!=len(matches): raise ValueError("Duplicate match fingerprint")
    if data["version"]==VERSION and len({r["uuid"] for r in tables.get("matches",[])})!=len(matches):
        raise ValueError("Duplicate match UUID")
    if len({r["match_id"] for r in tables.get("timeline_sessions",[])})!=len(sessions): raise ValueError("Duplicate timeline")
    aliases={r["fingerprint"]:r["id"] for r in tables.get("matches",[])}
    for row in tables.get("match_capture_aliases",[]):
        if row["fingerprint"] in aliases and aliases[row["fingerprint"]]!=row["match_id"]:
            raise ValueError("Conflicting archive aliases")
        aliases[row["fingerprint"]]=row["match_id"]
    seats={(r["match_id"],r["slot"]):r for r in tables.get("encounters",[])}
    for row in tables.get("player_identity_labels",[]):
        seat=seats.get((row["match_id"],row["slot"]))
        if not seat or seat["status"]!="player" or seat["nickname_key"]!=row["nickname_key"]:
            raise ValueError("Invalid player identity label")
    if "settings" in gs: clean_preferences(data.get("settings"))
    elif data.get("settings")!={}: raise ValueError("Unexpected preferences")
    if "layout" in gs: clean_layout(data.get("layout"))
    elif data.get("layout")!={}: raise ValueError("Unexpected overlay layout")


def _insert(db, table, row, ignore=False):
    columns=list(row)
    return db.execute("INSERT "+("OR IGNORE " if ignore else "")+"INTO "+table+" ("+",".join(columns)+") VALUES ("+",".join("?" for _ in columns)+")",tuple(row.values()))


def _merge(db, data):
    tables=data["tables"]
    counts={"added":0,"duplicates":0,"timelines":0}
    uuids=dict(db.execute("SELECT uuid,id FROM matches"))
    fingerprints=dict(db.execute("SELECT fingerprint,id FROM matches"))
    fingerprints.update(db.execute("SELECT fingerprint,match_id FROM match_capture_aliases"))
    next_id=db.execute("SELECT MAX(value)+1 FROM (SELECT COALESCE(MAX(id),0) AS value FROM matches UNION ALL SELECT COALESCE(MAX(id),0) FROM deleted_matches)").fetchone()[0]
    aliases={}
    for r in tables.get("match_capture_aliases",[]): aliases.setdefault(r["match_id"],[]).append(r["fingerprint"])
    remap={}; fresh=set()
    # Legacy archives have no installation/match identity. Only the exact
    # archived history (or explicit session UUID) can be safely replayed.
    # A matching scoreboard hash by itself is not evidence of identity.
    legacy_digest=sha256(json.dumps({name:sorted(tables.get(name,[]),key=lambda r:json.dumps(r,sort_keys=True))
        for name in GROUPS["history"]},sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest() if data["version"]==1 else ""
    for row in sorted(tables.get("matches",[]),key=lambda r:r["id"]):
        old=row["id"]; keys=[row["fingerprint"],*aliases.get(old,[])]
        # 0.15+ exports identify history by persistent UUID. Never attach a
        # different UUID because its legacy scoreboard hash happens to match.
        identity=row.get("uuid")
        if not identity:
            identity=UUID(row["fingerprint"][8:]).hex if row["fingerprint"].startswith("session:") else uuid5(NAMESPACE_URL,f"dbd-tracker/legacy-archive/{legacy_digest}/{old}").hex
        found={uuids[identity]} if identity in uuids else set()
        if found:
            remap[old]=found.pop();counts["duplicates"]+=1
            for key in keys:
                if key not in fingerprints:
                    _insert(db,"match_capture_aliases",{"fingerprint":key,"match_id":remap[old]})
                    fingerprints[key]=remap[old]
            continue
        remap[old]=next_id;fresh.add(old)
        item={**row,"id":next_id,"uuid":identity}
        if identity and row["fingerprint"] in fingerprints:
            item["fingerprint"]="session:"+identity
        item["my_score"]=None if item["my_score"] is None or item["my_score"]<0 else item["my_score"]
        item["map_id"]=item["map_id"] or None
        _insert(db,"matches",item)
        uuids[item["uuid"]]=next_id
        for k in keys:fingerprints.setdefault(k,next_id)
        counts["added"]+=1;next_id+=1
    for table in ("encounters","match_capture_aliases","player_identity_labels"):
        for row in tables.get(table,[]):
            old=row["match_id"]
            if old in fresh:
                item={**row,"match_id":remap[old]}
                if table=="encounters" and (item["score"] is None or item["score"]<0):item["score"]=None
                if table=="match_capture_aliases" and db.execute("SELECT 1 FROM matches WHERE fingerprint=? UNION SELECT 1 FROM match_capture_aliases WHERE fingerprint=?",(item["fingerprint"],item["fingerprint"])).fetchone():continue
                _insert(db,table,item)
            elif table=="player_identity_labels":
                target=remap[old]
                if db.execute("SELECT 1 FROM encounters WHERE match_id=? AND slot=? AND nickname_key=? AND status='player'",(target,row["slot"],row["nickname_key"])).fetchone():
                    _insert(db,table,{**row,"match_id":target},True)
    for row in tables.get("player_twitch_candidates",[]):
        if db.execute("SELECT 1 FROM encounters WHERE nickname_key=? AND status='player'",(row["nickname_key"],)).fetchone():
            _insert(db,"player_twitch_candidates",row,True)
    active=set()
    for row in tables.get("timeline_sessions",[]):
        mid=remap[row["match_id"]]
        if db.execute("SELECT 1 FROM timeline_sessions WHERE id=? OR match_id=?",(row["id"],mid)).fetchone():continue
        _insert(db,"timeline_sessions",{**row,"match_id":mid});active.add(row["id"]);counts["timelines"]+=1
    event_ids={}
    for row in tables.get("timeline_events",[]):
        if row["session_id"] in active:
            event_ids[row["id"]]=_insert(db,"timeline_events",{k:v for k,v in row.items() if k!="id"}).lastrowid
    for row in tables.get("timeline_feedback",[]):
        if row["session_id"] in active:
            _insert(db,"timeline_feedback",{**{k:v for k,v in row.items() if k!="id"},"event_id":event_ids.get(row["event_id"])})
    return counts


def apply_archive(db_path, data, cfg, config_path, overlay_dir):
    """Merge transactionally; preferences are allowlisted and local secrets preserved."""
    from dbd_tracker.timeline import TimelineStore
    validate(data)
    TimelineStore(db_path)
    updated={**cfg,**clean_preferences(data["settings"])}
    writes={}
    if "settings" in data["groups"]: writes[Path(config_path)]=_encode(updated)
    for name, fields in clean_layout(data["layout"]).items():
        path=Path(overlay_dir)/name
        old=json.loads(path.read_text(encoding="utf-8")) if path.exists() else ({"client_id": ""} if name=="streamers.json" else {})
        if not isinstance(old,dict): raise ValueError("Invalid local overlay settings")
        writes[path]=_encode({**old,**fields})
    original={p:p.read_bytes() if p.exists() else None for p in writes}
    changed=[]
    try:
        with storage_write(db_path) as db:
            counts=_merge(db,data)
            for path, payload in writes.items():
                _atomic(path,payload);changed.append(path)
    except Exception:
        for path in reversed(changed):
            if original[path] is None: path.unlink(missing_ok=True)
            else: _atomic(path,original[path])
        raise
    return counts,updated
