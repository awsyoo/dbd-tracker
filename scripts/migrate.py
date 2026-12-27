"""One-time copy of a legacy portable installation, preserving original files."""
import json
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile

from dbd_tracker import tracker


def migrate(source, destination):
    source = Path(source).expanduser().resolve()
    destination = Path(destination).expanduser().resolve()
    db_source = source / "data" / "dbd.sqlite"
    config_source = source / "config.json"
    db_dest = destination / "data" / "dbd.sqlite"
    cfg_dest = destination / "config.json"
    key_dest = destination / "credentials" / "google-service-account.json"

    if not db_source.is_file() or not config_source.is_file():
        raise ValueError("В старой папке не найдены config.json и data/dbd.sqlite.")
    if destination == tracker.INSTALL_ROOT or tracker.INSTALL_ROOT in destination.parents:
        raise ValueError("Папка данных должна находиться вне репозитория.")
    if (source == destination or source in destination.parents or destination in source.parents
            or any(p.exists() for p in (db_dest, cfg_dest, key_dest))):
        raise ValueError("В папке назначения уже есть данные. Ничего не перезаписано.")
    cfg = tracker.config(config_source)
    key = tracker.credential_path(cfg["service_account_file"], source) if cfg["service_account_file"] else None
    copied_key = bool(key and key.is_file())
    if copied_key:
        cfg["service_account_file"] = str(key_dest)
    elif key:
        cfg["service_account_file"] = str(key)

    destination.mkdir(parents=True, exist_ok=True)
    installed = []
    with tempfile.TemporaryDirectory(prefix="dbd-migrate-", dir=destination) as tmp:
        staged = Path(tmp)
        with closing(sqlite3.connect(db_source.as_uri() + "?mode=ro", uri=True)) as original, closing(sqlite3.connect(staged / "db.sqlite")) as copy:
            tables = {r[0] for r in original.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"matches", "encounters"} <= tables:
                raise ValueError("Это не база данных DBD Tracker.")
            original.backup(copy)
            if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Копия базы не прошла проверку.")
            matches = copy.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
        (staged / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        files = [(staged / "db.sqlite", db_dest), (staged / "config.json", cfg_dest)]
        if copied_key:
            shutil.copyfile(key, staged / "service-account.json")
            files.append((staged / "service-account.json", key_dest))
        # Keep locally imported maps, calibration, OCR models and learned perks.
        # The primary SQLite file is copied via backup above, never as raw WAL data.
        data_root = source / "data"
        for original in data_root.rglob("*"):
            if not original.is_file() or original.is_symlink() or original.name.startswith("dbd.sqlite"):
                continue
            if any(p.is_symlink() or getattr(p,"is_junction",lambda:False)()
                   for p in original.parents if p != source and source in p.parents):
                continue
            relative = original.relative_to(source)
            target = staged / "extras" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original,target)
            files.append((target,destination / relative))
        references=source / "perk-references.json"
        if references.is_file() and not references.is_symlink():
            target=staged / "perk-references.json"
            shutil.copyfile(references,target)
            files.append((target,destination / references.name))
        if any(dest.exists() for _,dest in files):
            raise ValueError("В папке назначения уже есть данные. Ничего не перезаписано.")
        try:
            for src, dest in files:
                dest.parent.mkdir(parents=True, exist_ok=True)
                # Exclusive creation prevents overwriting a concurrent install.
                with dest.open("xb") as out:
                    installed.append(dest)
                    with src.open("rb") as inp:
                        shutil.copyfileobj(inp, out)
        except BaseException:
            for p in installed:
                p.unlink(missing_ok=True)
            raise
    return matches, copied_key


def main():
    try:
        path = input("Путь к старой папке DBD Tracker: ").strip().strip('"')
        if not path:
            raise ValueError("Не указан путь.")
        matches, copied_key = migrate(path, tracker.APP_HOME)
        print(f"Перенесено матчей: {matches}. Исходные файлы сохранены.")
        if not copied_key:
            print("Если используешь Google Sheets, проверь путь к ключу в настройках.")
        print("Запусти start.bat.")
    except (OSError, sqlite3.Error, ValueError) as exc:
        print(f"Ошибка: {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
