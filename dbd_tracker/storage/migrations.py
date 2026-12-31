"""Versioned, transactional migration of the existing history (no deduplication)."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
from uuid import UUID, uuid4
from .database import lock_for, integrity
from .backup import backup, apply_staged_restore

VERSION = 15
MATCH_COLUMNS = """id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, played_at TEXT NOT NULL,
 my_role TEXT NOT NULL, my_character TEXT NOT NULL, my_score INTEGER,
 anonymous_count INTEGER NOT NULL, bot_count INTEGER NOT NULL, skipped_count INTEGER NOT NULL,
 my_outcome TEXT NOT NULL DEFAULT 'unknown', dead_count INTEGER, escape_count INTEGER,
 left_count INTEGER, outcome_count INTEGER NOT NULL DEFAULT 0, my_perks TEXT NOT NULL DEFAULT '[]',
 my_slot INTEGER NOT NULL DEFAULT 0, manually_edited INTEGER NOT NULL DEFAULT 0,
 map_id TEXT, uuid TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16))))"""
ENCOUNTER_COLUMNS = """match_id INTEGER NOT NULL REFERENCES matches(id), slot INTEGER NOT NULL,
 nickname TEXT NOT NULL, nickname_key TEXT NOT NULL, character TEXT NOT NULL, role TEXT NOT NULL,
 relation TEXT NOT NULL, score INTEGER, outcome TEXT NOT NULL DEFAULT 'unknown',
 status TEXT NOT NULL DEFAULT 'player', perks TEXT NOT NULL DEFAULT '[]', PRIMARY KEY(match_id,slot)"""
EXISTING = (
    "CREATE TABLE IF NOT EXISTS match_capture_aliases(fingerprint TEXT PRIMARY KEY, match_id INTEGER NOT NULL REFERENCES matches(id))",
    "CREATE TABLE IF NOT EXISTS player_identity_labels(match_id INTEGER NOT NULL REFERENCES matches(id),slot INTEGER NOT NULL,nickname_key TEXT NOT NULL,label TEXT NOT NULL,PRIMARY KEY(match_id,slot))",
    "CREATE TABLE IF NOT EXISTS player_twitch_candidates(nickname_key TEXT NOT NULL,login TEXT NOT NULL,checked_at REAL NOT NULL,PRIMARY KEY(nickname_key,login))",
    "CREATE TABLE IF NOT EXISTS deleted_matches(id INTEGER PRIMARY KEY,played_at TEXT NOT NULL)",
)
NEW = (
    """CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS match_captures(id TEXT PRIMARY KEY, match_uuid TEXT NOT NULL,
       session_id TEXT, source TEXT NOT NULL CHECK(source IN ('manual','automatic')), captured_at TEXT NOT NULL,
       runtime_id TEXT NOT NULL, frame_id TEXT, frame_sequence INTEGER, window_epoch INTEGER,
       map_id TEXT, image BLOB, image_sha256 TEXT NOT NULL, match_id INTEGER REFERENCES matches(id) ON DELETE SET NULL)""",
    """CREATE TABLE IF NOT EXISTS recognition_jobs(id TEXT PRIMARY KEY REFERENCES match_captures(id) ON DELETE CASCADE,
       status TEXT NOT NULL CHECK(status IN ('pending','processing','review','error','saved','discarded')),
       attempts INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL, error TEXT,
       association_verified INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS recognition_results(job_id TEXT PRIMARY KEY REFERENCES recognition_jobs(id) ON DELETE CASCADE,
       rows_json TEXT NOT NULL, layout_verified INTEGER NOT NULL, preview BLOB, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS match_field_sources(match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
       field TEXT NOT NULL, priority INTEGER NOT NULL, PRIMARY KEY(match_id,field))""",
    """CREATE TABLE IF NOT EXISTS match_corrections(id INTEGER PRIMARY KEY, match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
       field TEXT NOT NULL, before_json TEXT NOT NULL, after_json TEXT NOT NULL,
       previous_priority INTEGER NOT NULL, created_at TEXT NOT NULL, undone_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS recognition_references(id INTEGER PRIMARY KEY, role TEXT NOT NULL, label TEXT NOT NULL,
       feature BLOB NOT NULL, created_at TEXT NOT NULL, UNIQUE(role,label,feature))""",
    """CREATE TABLE IF NOT EXISTS export_jobs(kind TEXT PRIMARY KEY CHECK(kind IN ('csv','google')),
       status TEXT NOT NULL CHECK(status IN ('pending','processing','error','saved')),
       revision INTEGER NOT NULL DEFAULT 1, attempts INTEGER NOT NULL DEFAULT 0,
       updated_at TEXT NOT NULL, error TEXT)""",
    "CREATE TABLE IF NOT EXISTS storage_settings(key TEXT PRIMARY KEY,value INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS history_revision(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL)",
    "INSERT OR IGNORE INTO history_revision VALUES(1,0)",
    "CREATE TABLE IF NOT EXISTS deleted_match_uuids(uuid TEXT PRIMARY KEY)",
    "CREATE UNIQUE INDEX IF NOT EXISTS capture_auto_session ON match_captures(session_id) WHERE source='automatic' AND session_id IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS capture_match_uuid ON match_captures(match_uuid)",
    "CREATE INDEX IF NOT EXISTS recognition_status ON recognition_jobs(status,updated_at)",
    "CREATE INDEX IF NOT EXISTS corrections_match ON match_corrections(match_id,id DESC)",
    "CREATE INDEX IF NOT EXISTS matches_date ON matches(played_at DESC,id DESC)",
    "CREATE INDEX IF NOT EXISTS matches_role_date ON matches(my_role,played_at DESC,id DESC)",
    "CREATE INDEX IF NOT EXISTS matches_time ON matches(julianday(played_at) DESC,id DESC)",
    "CREATE INDEX IF NOT EXISTS matches_role_time ON matches(my_role,julianday(played_at) DESC,id DESC)",
    "CREATE INDEX IF NOT EXISTS encounters_nickname ON encounters(nickname_key,match_id) WHERE status='player'",
    "CREATE INDEX IF NOT EXISTS encounters_role ON encounters(role,match_id)",
)

OLD_MATCH = "id fingerprint played_at my_role my_character my_score anonymous_count bot_count skipped_count my_outcome dead_count escape_count left_count outcome_count my_perks my_slot manually_edited map_id".split()
OLD_ENCOUNTER = "match_id slot nickname nickname_key character role relation score outcome status perks".split()


def uuid_for(fingerprint):
    if fingerprint.startswith("session:"):
        try:
            return UUID(fingerprint[8:]).hex
        except ValueError:
            pass
    return uuid4().hex


def migrate(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with lock_for(path):
        apply_staged_restore(path)
        with closing(sqlite3.connect(path, timeout=15)) as db:
            db.execute("PRAGMA busy_timeout=15000")
            names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            current = db.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0] if "schema_migrations" in names else 0
            if current and current > VERSION:
                raise sqlite3.DatabaseError("Database belongs to a newer tracker version")
            if current == VERSION and "history_revision" in names and {"map_id","uuid"} <= {r[1] for r in db.execute("PRAGMA table_info(matches)")}:
                db.execute("PRAGMA journal_mode=WAL")
                return
            integrity(db)
            if "matches" in names:
                dest = path.parent / "backups" / ("before-schema-15-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".sqlite")
                backup(path, dest)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            # Rebuild parents under the original names without changing child
            # foreign-key declarations. Integrity is checked before COMMIT.
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("BEGIN IMMEDIATE")
            try:
                before = {}
                for table in ("matches", "encounters"):
                    if table in names:
                        before[table] = db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                if "matches" in names:
                    db.execute("CREATE TABLE matches_v15(" + MATCH_COLUMNS + ")")
                    present = {r[1] for r in db.execute("PRAGMA table_info(matches)")}
                    cols = [c for c in (*OLD_MATCH,"uuid") if c in present]
                    for row in db.execute("SELECT " + ",".join(cols) + " FROM matches"):
                        data = dict(zip(cols, row))
                        data["uuid"] = data.get("uuid") or uuid_for(data["fingerprint"])
                        if data.get("map_id") == "": data["map_id"] = None
                        if data.get("my_score", 0) is not None and data.get("my_score", 0) < 0: data["my_score"] = None
                        db.execute("INSERT INTO matches_v15(" + ",".join(data) + ") VALUES(" + ",".join("?" for _ in data) + ")", tuple(data.values()))
                    db.execute("DROP TABLE matches")
                    db.execute("ALTER TABLE matches_v15 RENAME TO matches")
                else:
                    db.execute("CREATE TABLE matches(" + MATCH_COLUMNS + ")")
                if "encounters" in names:
                    db.execute("CREATE TABLE encounters_v15(" + ENCOUNTER_COLUMNS + ")")
                    present = {r[1] for r in db.execute("PRAGMA table_info(encounters)")}
                    cols = [c for c in OLD_ENCOUNTER if c in present]
                    values = ["CASE WHEN score<0 THEN NULL ELSE score END" if c == "score" else c for c in cols]
                    db.execute("INSERT INTO encounters_v15(" + ",".join(cols) + ") SELECT " + ",".join(values) + " FROM encounters")
                    db.execute("DROP TABLE encounters")
                    db.execute("ALTER TABLE encounters_v15 RENAME TO encounters")
                else:
                    db.execute("CREATE TABLE encounters(" + ENCOUNTER_COLUMNS + ")")
                for statement in (*EXISTING, *NEW):
                    db.execute(statement)
                # Old versions only recorded a match-level manual flag.
                # Preserve all previously edited seats including explicit blanks;
                # no historical field-level audit can be reconstructed safely.
                if not current:
                    for (mid,) in db.execute("SELECT id FROM matches WHERE manually_edited=1"):
                        fields=["map_id"]+[f"slot:{slot}:{field}" for slot in range(1,6)
                            for field in ("character","nickname","score","status","outcome",*(f"perk:{i}" for i in range(4)))]
                        db.executemany("INSERT OR IGNORE INTO match_field_sources VALUES(?,?,100)",[(mid,field) for field in fields])
                for table in ("matches","encounters"):
                    for action in ("INSERT","UPDATE","DELETE"):
                        db.execute(f"CREATE TRIGGER IF NOT EXISTS revision_{table}_{action.lower()} AFTER {action} ON {table} BEGIN UPDATE history_revision SET revision=revision+1 WHERE id=1; END")
                for table, count in before.items():
                    if db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0] != count:
                        raise sqlite3.DatabaseError("Migration lost rows: " + table)
                integrity(db)
                db.execute("INSERT OR REPLACE INTO schema_migrations VALUES(?,?)", (VERSION, datetime.now().astimezone().isoformat()))
                db.commit()
            except BaseException:
                db.rollback()
                raise
            finally:
                db.execute("PRAGMA foreign_keys=ON")
