"""Capture the real desktop UI with an isolated, synthetic database."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from contextlib import closing
import os
import sqlite3
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PIL import ImageGrab
from dbd_tracker import tracker


def main(output):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        tracker.APP_HOME = home
        tracker.DATA = home / "data"
        tracker.CONFIG = home / "config.json"
        store = tracker.Store(home / "demo.sqlite")
        rows = tracker.demo_match("DemoPlayer")
        for number in range(24):
            changed = [replace(row, score=12000 + number * 450 + row.slot * 120,
                               outcome=("escaped" if number % 3 else "dead") if row.status == "self" else row.outcome)
                       for row in rows]
            # Give all survivors known outcomes in synthetic killer matches.
            if number % 2:
                kills = 2 + (number // 2) % 3
                changed = [
                    replace(row, status="self", nickname="DemoPlayer") if row.role == "killer"
                    else replace(row, status="player", nickname=f"DemoSurvivor{row.slot}",
                                 outcome="dead" if row.slot <= kills else "escaped")
                    for row in changed
                ]
            store.add(changed, "DemoPlayer")
        with closing(sqlite3.connect(store.path)) as db, db:
            for number in range(24):
                date = datetime.now(timezone.utc) - timedelta(days=number // 3, hours=number % 3)
                db.execute("UPDATE matches SET played_at=? WHERE id=?", (date.isoformat(), number + 1))
        def driver(root, _open_demo, _edit_settings):
            root.geometry(f"{min(1150, root.winfo_screenwidth()-40)}x{min(740, root.winfo_screenheight()-60)}+10+10")
            root.update()
            root.lift()
            root.attributes("-topmost", True)
            root._workspace.nav["statistics"][0].invoke()
            root.update()
            time.sleep(.6)
            root.update()
            x, y = root.winfo_rootx(), root.winfo_rooty()
            width, height = root.winfo_width(), root.winfo_height()
            frame = ImageGrab.grab(bbox=(x, y, x + width, y + height))
            if frame.getbbox() is None or max(a - b for b, a in frame.convert("RGB").getextrema()) < 50:
                raise RuntimeError("Desktop screenshot appears blank")
            frame.convert("RGB").save(output / "desktop-statistics.webp", quality=92)
            root._workspace.changelog_button.invoke()
            root.update()
            if root._workspace.active != "changelog":
                raise RuntimeError("Changelog did not open")
            for name, w, h in (("desktop-changelog", 1150, 740), ("desktop-changelog-compact", 1000, 630)):
                root.geometry(f"{min(w, root.winfo_screenwidth()-40)}x{min(h, root.winfo_screenheight()-60)}+10+10")
                root.update()
                time.sleep(.2)
                root.update()
                x, y = root.winfo_rootx(), root.winfo_rooty()
                frame = ImageGrab.grab(bbox=(x, y, x + root.winfo_width(), y + root.winfo_height()))
                frame.convert("RGB").save(output / (name + ".webp"), quality=92)
            root.geometry(f"{min(1150, root.winfo_screenwidth()-40)}x{min(740, root.winfo_screenheight()-60)}+10+10")
            root._workspace.nav["perks"][0].invoke()
            root._workspace.pages["perks"].show_perk_tab("builds")
            root.update()
            time.sleep(.2)
            root.update()
            x, y = root.winfo_rootx(), root.winfo_rooty()
            frame = ImageGrab.grab(bbox=(x, y, x + root.winfo_width(), y + root.winfo_height()))
            frame.convert("RGB").save(output / "desktop-builds.webp", quality=92)
        cfg = {**tracker.DEFAULT_CONFIG, "my_nickname": "DemoPlayer", "language": "en",
               "auto_check_updates": False, "map_tracking_enabled": False}
        tracker.run_gui(cfg, store, preview_driver=driver)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
