"""Explicit, resolution-bound recognition rectangles; never guess a location."""
from pathlib import Path
from threading import RLock
import json


REGIONS = {
    "map.intro": ("Карта: начало матча", "Map: match intro"),
    "map.tab": ("Карта: название в TAB", "Map: title in TAB"),
    "hud.portraits": ("HUD: четыре портрета", "HUD: four portraits"),
    "hud.killer.objective": ("HUD: цели убийцы (значки и число)", "HUD: killer objectives (icons and number)"),
    "hud.survivor.objective": ("HUD: цели выжившего (значки и число)", "HUD: survivor objectives (icons and number)"),
    "hud.collapse": ("HUD: полоса коллапса", "HUD: collapse bar"),
    "hud.scores": ("HUD: уведомления об очках", "HUD: score notifications"),
    "lobby.ready": ("Меню/лобби: кнопка готовности", "Menu/lobby: Ready button"),
    "lobby.back": ("Меню/лобби: кнопка Назад", "Menu/lobby: Back button"),
    "lobby.killer.marker": ("Лобби: маяк убийцы", "Lobby: killer marker"),
    "lobby.survivor.marker": ("Лобби: маяк выжившего", "Lobby: survivor marker"),
    "lobby.profile": ("Лобби: собственный ник (необязательно)", "Lobby: own profile name (optional)"),
    "scoreboard.title": ("Итоги: заголовок таблицы", "Scoreboard: title"),
}
for i in range(1,5):
    for stem,ru,en in (("hud.nick","ник","nickname"),("hud.chase","погоня","chase"),("hud.activity","действие","activity"),
                       ("lobby.killer.nick","ник в лобби убийцы","killer lobby name"),("lobby.survivor.nick","ник в лобби выжившего","survivor lobby name")):
        REGIONS[f"{stem}.{i}"]=(f"Игрок {i}: {ru}",f"Player {i}: {en}")
for i in range(1,6):
    for stem,ru,en in (("row","вся строка","whole row"),("identity","персонаж и ник","character and name"),("score","очки","score")):
        REGIONS[f"scoreboard.{stem}.{i}"]=(f"Итоги, строка {i}: {ru}",f"Scoreboard, row {i}: {en}")
    if i<5:REGIONS[f"scoreboard.outcome.{i}"]=(f"Итоги, строка {i}: исход",f"Scoreboard, row {i}: outcome")
    for j in range(1,5):REGIONS[f"scoreboard.perk.{i}.{j}"]=(f"Итоги, строка {i}: перк {j}",f"Scoreboard, row {i}: perk {j}")

SCORE_FIELDS = tuple([f"scoreboard.identity.{i}" for i in range(1,6)]+[f"scoreboard.score.{i}" for i in range(1,6)]+[f"scoreboard.outcome.{i}" for i in range(1,5)]+[f"scoreboard.perk.{i}.{j}" for i in range(1,6) for j in range(1,5)])


def size_key(size):
    w,h=size
    if any(type(v) is not int or v<64 or v>16384 for v in (w,h)) or w*h>40_000_000:
        raise ValueError("Invalid capture size")
    return f"{w}x{h}"


def checked_box(box,size):
    w,h=size;size_key(size)
    if not isinstance(box,(list,tuple)) or len(box)!=4 or any(type(v) is not int for v in box):raise ValueError("Invalid recognition rectangle")
    x,y,r,b=box
    if not (0<=x<r<=w and 0<=y<b<=h and r-x>=3 and b-y>=3):raise ValueError("Recognition rectangle outside image")
    return tuple(box)


class CalibrationStore:
    def __init__(self,path):
        self.path=Path(path);self._lock=RLock();self.revision=0;self.error=""
        self._profiles={}
        if self.path.is_file():
            try:self._profiles=self.validate(json.loads(self.path.read_text(encoding="utf-8")))
            except (ValueError,TypeError,OSError):self.error="Invalid calibration file; recognition disabled until calibrated"

    @staticmethod
    def validate(raw):
        if not isinstance(raw,dict) or raw.get("version")!=1 or not isinstance(raw.get("profiles"),dict):raise ValueError("Invalid calibration profile")
        result={}
        for profile,entries in raw["profiles"].items():
            if not isinstance(profile,str) or not isinstance(entries,dict):raise ValueError("Invalid resolution profile")
            try:size=tuple(map(int,profile.split("x")))
            except (ValueError,TypeError):raise ValueError("Invalid resolution profile")
            if size_key(size)!=profile:raise ValueError("Invalid resolution profile")
            result[profile]={}
            for key,entry in entries.items():
                if key not in REGIONS or not isinstance(entry,dict):raise ValueError("Unknown recognition area")
                expected=entry.get("expected","")
                if not isinstance(expected,str) or len(expected)>120:raise ValueError("Invalid marker text")
                result[profile][key]={"box":list(checked_box(entry.get("box"),size)),"expected":expected.strip()}
        return result

    def snapshot(self):
        with self._lock:return json.loads(json.dumps({"version":1,"profiles":self._profiles}))

    def box(self,key,size):
        try:ident=size_key(size)
        except (ValueError,TypeError):return None
        with self._lock:
            entry=self._profiles.get(ident,{}).get(key)
            return tuple(entry["box"]) if entry else None

    def expected(self,key,size):
        try:ident=size_key(size)
        except (ValueError,TypeError):return ""
        with self._lock:return self._profiles.get(ident,{}).get(key,{}).get("expected","")

    def boxes(self,keys,size):
        with self._lock:
            result=tuple(self.box(key,size) for key in keys)
            return result if all(box is not None for box in result) else None

    def absolute(self,key,rect):
        l,t,r,b=rect;box=self.box(key,(r-l,b-t))
        return (l+box[0],t+box[1],l+box[2],t+box[3]) if box else None

    def _replace(self,profiles):
        from dbd_tracker.map_overlay import atomic_bytes
        raw={"version":1,"profiles":profiles}
        checked=self.validate(raw)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        atomic_bytes(self.path,json.dumps(raw,ensure_ascii=False,indent=2).encode("utf-8"))
        self._profiles=checked;self.error="";self.revision+=1

    def save(self,size,entries):
        """Commit one or multiple explicitly confirmed fields in one transaction."""
        ident=size_key(size)
        with self._lock:
            profiles=self.snapshot()["profiles"]
            current=profiles.setdefault(ident,{})
            for key,entry in entries.items():
                if entry is None:current.pop(key,None)
                else:current[key]=entry
            self._replace(profiles)

    def import_profile(self,raw):
        incoming=self.validate(raw)
        with self._lock:
            profiles=self.snapshot()["profiles"]
            profiles.update(incoming)
            self._replace(profiles)

    def repeat_scoreboard(self,size):
        """Deterministic PREVIEW only, using explicit row 1 and row 5 anchors."""
        with self._lock:
            first,last=self.boxes(("scoreboard.row.1","scoreboard.row.5"),size) or (None,None)
            if not first or not last:raise ValueError("Calibrate the first and fifth rows first")
            if last[1]<=first[1] or abs((last[3]-last[1])-(first[3]-first[1]))>max(3,(first[3]-first[1])*.2):raise ValueError("Rows must have matching heights and be ordered")
            dx=(last[0]-first[0])/4;dy=(last[1]-first[1])/4
            if dy < first[3]-first[1]-2:raise ValueError("Rows overlap")
            fields=[("scoreboard.row.1","row"),("scoreboard.identity.1","identity"),("scoreboard.score.1","score"),("scoreboard.outcome.1","outcome")]+[(f"scoreboard.perk.1.{j}",f"perk.{j}") for j in range(1,5)]
            preview={}
            for source,stem in fields:
                box=self.box(source,size)
                if not box:raise ValueError(f"Missing first row field: {source}")
                if not (first[0]<=box[0]<=box[2]<=first[2] and first[1]<=box[1]<=box[3]<=first[3]):raise ValueError(f"First row field outside the anchor: {source}")
                for i in range(2,6):
                    if stem=="outcome" and i==5:continue
                    if stem=="row" and i==5:continue
                    key=f"scoreboard.perk.{i}.{stem[-1]}" if stem.startswith("perk.") else f"scoreboard.{stem}.{i}"
                    moved=checked_box(tuple(round(value+(dx if k%2==0 else dy)*(i-1)) for k,value in enumerate(box)),size)
                    preview[key]={"box":list(moved),"expected":""}
            return preview
