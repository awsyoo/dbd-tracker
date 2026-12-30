from __future__ import annotations

import argparse
import collections
import csv
import ctypes
import hashlib
import json
import os
import queue
import re
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
from contextlib import closing
from dataclasses import dataclass, asdict, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image
from dbd_tracker.localization import EN, language_of, translate
from dbd_tracker import desktop_theme as theme
from dbd_tracker.capture_rates import normalize_rates, interval as capture_interval
from dbd_tracker.map_stats import canonical_map_id,map_label,map_choices
from scripts.update_app import latest_release, validate_checkout, UpdateRateLimited

VERSION = "0.11.11"
FROZEN = bool(getattr(sys, "frozen", False))
# Bundled assets are in PyInstaller's _internal directory, not beside the exe.
ROOT = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parents[1]
INSTALL_ROOT = Path(sys.executable).resolve().parent if FROZEN else ROOT

def choose_home(root=INSTALL_ROOT, *, portable=not FROZEN):
    # Preserve older portable installations. Fresh installs keep data outside
    # the repository and the executable folder, so updates cannot erase it.
    override = os.environ.get("DBD_TRACKER_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if portable and ((root / "config.json").is_file() or (root / "data" / "dbd.sqlite").is_file()):
        return root
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "DBDTracker"
    return Path.home() / ".local" / "share" / "DBDTracker"

APP_HOME = choose_home()
DATA = APP_HOME / "data"
CONFIG = APP_HOME / "config.json"
DEFAULT_CONFIG = {"my_nickname": "", "spreadsheet_id": "", "service_account_file": "",
                  "auto_review_min_confidence": 0.80, "language": "en", "auto_check_updates": True, "auto_check_catalog": True, "ui_animations": True, "auto_sync_google": False, "timeline_enabled": False, "auto_record_matches": True, "map_tracking_enabled": True, "capture_fps": normalize_rates()}

# Perk names are identifiers only; source: DBD Toolbox, patch 10.3.2b (2026-12-19).
# No game images, descriptions, or match data are bundled.
MODEL_PERK_NAMES = {
    'survivor': """A Place For Us
Ace in the Hole
Adrenaline
Aftercare
Alert
Any Means Necessary
Apocalyptic Ingenuity
Appraisal
Autodidact
Babysitter
Background Player
Bada Bada Boom
Balanced Landing
Bardic Inspiration
Best Gift Ever
Better than New
Better Together
Bite the Bullet
Blast Mine
Blood Pact
Blood Rush
Boil Over
Bond
Boon: Circle of Healing
Boon: Dark Theory
Boon: Exponential
Boon: Illumination
Boon: Shadow Step
Boon: Steadfast
Borrowed Time
Botany Knowledge
Bound by Obsession
Breakdown
Breakout
Buckle Up
Built to Last
Calm Spirit
Camaraderie
Champion of Light
Change of Plan
Chemical Trap
Clairvoyance
Clean Break
Come and Get Me!
Conviction
Corrective Action
Counterforce
Cross-Examination
Cut Loose
Dance With Me
Dark Sense
Dead Hard
Deadline
Deception
Decisive Strike
Déjà Vu
Deliverance
Desperate Measures
Detective's Hunch
Distortion
Diversion
Do No Harm
Down to the Last
Dramaturgy
Duty of Care
Empathic Connection
Empathy
Extrasensory Perception
Exultation
Eyes of Belmont
Fast Track
Finesse
Five Moves Ahead
Fixated
Flashbang
Flip-Flop
Flow State
Fogwise
For the People
Friendly Competition
Fruits of Your Labor
Ghost Notes
Hardened
Head On
Hope
Hyperfocus
Inner Focus
Inner Strength
Invocation: Treacherous Crows
Invocation: Weaving Spiders
Iron Will
Kindred
Last Stand
Leader
Left Behind
Lend a Hand
Light-Footed
Lightweight
Lithe
Low Profile
Lucky Break
Lucky Star
Made for This
Mettle of Man
Mirrored Illusion
Moment of Glory
No Mither
No One Left Behind
Object of Obsession
Off the Record
One-Two-Three-Four!
Open-Handed
Overcome
Overzealous
Parental Guidance
Pharmacy
Plot Twist
Plunderer's Instinct
Poised
Potential Energy
Power Struggle
Premonition
Prove Thyself
Quick & Quiet
Quick Gambit
Rapid Response
Reactive Healing
Reassurance
Red Herring
Repressed Alliance
Residual Manifest
Resilience
Resurgence
Road Life
Rookie Spirit
Saboteur
Salvation's Cry
Scavenger
Scene Partner
Second Wind
Self-Care
Self-Preservation
Shared Trauma
Shoulder the Burden
Slippery Meat
Small Game
Smash Hit
Sole Survivor
Solidarity
Soul Guard
Specialist
Spine Chill
Sprint Burst
Stake Out
Still Sight
Streetwise
Strength in Shadows
Teamwork: Collective Stealth
Teamwork: Full Circuit
Teamwork: Power of Two
Teamwork: Soft-Spoken
Teamwork: Throw Down
Teamwork: Toughen Up
Technician
Tenacity
This Is Not Happening
Troubleshooter
Unbreakable
Up the Ante
Urban Evasion
Valkyrie's Rage
Vigil
Visionary
Wake Up!
We See You
We'll Make It
We're Gonna Live Forever
Wicked
Wide Open Throttle
Will to Live
Windows of Opportunity
Wiretap""".splitlines(),
    'killer': """A Nurse's Calling
Agitation
Alien Instinct
All-Shaking Thunder
Awakened Awareness
Bamboozle
Barbecue & Chilli
Batteries Included
Beast of Prey
Bitter Murmur
Blood Echo
Blood Warden
Bloodhound
Brutal Strength
Call of Brine
Celestial Witness
Corrupt Intervention
Coulrophobia
Coup de Grâce
Cruel Limits
Cull the Weak
Dark Arrogance
Dark Devotion
Darkness Revealed
Dead Man's Switch
Deadlock
Deathbound
Deerstalker
Discordance
Dissolution
Distressing
Dominance
Dragon's Grip
Dying Light
Enduring
Eruption
Fire Up
Forced Hesitation
Forced Penance
Forever Entwined
Franklin's Demise
Friends 'til the End
Funny Business
Furtive Chase
Gaining Steam
Game Afoot
Gearhead
Genetic Limits
Grim Embrace
Haywire
Help Wanted
Hex: Blood Favour
Hex: Crowd Control
Hex: Devour Hope
Hex: Eye for an Eye
Hex: Face the Darkness
Hex: Fortune's Fool
Hex: Haunted Ground
Hex: Hive Mind
Hex: Huntress Lullaby
Hex: No One Escapes Death
Hex: Nothing but Misery
Hex: Overture of Doom
Hex: Pentimento
Hex: Plaything
Hex: Retribution
Hex: Ruin
Hex: Scared to Death
Hex: The Third Seal
Hex: Thrill of the Hunt
Hex: Two Can Play
Hex: Under Your Thumb
Hex: Undying
Hex: Wretched Fate
Hoarder
Hubris
Human Greed
Hysteria
I'm All Ears
Infectious Fright
Insidious
Iron Grasp
Iron Maiden
Keep Them Waiting
Kill Spree
Knock Out
Languid Touch
Laughingstock
Lay Waste
Lethal Pursuer
Leverage
Lightborn
Machine Learning
Mad Grit
Make Your Choice
Merciless Storm
Mindbreaker
Monitor & Abuse
Nemesis
No Holds Barred
No Quarter
No Way Out
None Are Free
Nowhere to Hide
One-Track Mind
Oppression
Overcharge
Overwhelming Presence
Phantom Fear
Play with Your Food
Pop Goes the Weasel
Predator
Rampage
Rancor
Rapid Brutality
Ravenous
Remember Me
Save the Best for Last
Scourge Hook: Floods of Rage
Scourge Hook: Gift of Pain
Scourge Hook: Hangman's Trick
Scourge Hook: Jagged Compass
Scourge Hook: Monstrous Shrine
Scourge Hook: Pain Resonance
Scourge Hook: Weeping Wounds
Secret Project
See How They Run
Septic Touch
Shadowborn
Shattered Hope
Silent Shadow
Sloppy Butcher
Spies from the Shadows
Spirit Fury
Starstruck
Stridor
Superior Anatomy
Surge
Surveillance
Terminus
Territorial Imperative
Thanatophobia
Thrilling Tremors
THWACK!
Tinkerer
Trail of Torment
Turn Back the Clock
Ultimate Weapon
Unbound
Undone
Unforeseen
Unnerving Presence
Unrelenting
Wandering Eye
Weave Attunement
Whispers
Zanshin Tactics""".splitlines(),
}

BOT = re.compile(r"\bBOT\b", re.I)
ROLES = {"survivor": "Выживший", "killer": "Убийца", "unknown": "Не определена"}
ROLE_MATCH_TABS = {"Матчи (выживший)": "survivor", "Матчи (убийца)": "killer"}
RELATIONS = {"ally": "Друг", "opponent": "Враг", "unknown": "Не определено"}
OUTCOMES = {"unknown": "Не определён", "escaped": "Побег", "dead": "Погиб", "left": "Выход"}
STATUS = {"player": "Игрок", "self": "Я", "anonymous": "Аноним", "bot": "Бот", "skip": "Пропустить"}
# Canonical character identities, localized display names and known alternate
# outfits are independent of the current interface language.
BASE_PERK_RENAMES = (
    # Halloween: The Shape and Laurie Strode
    ("survivor", "Will to Live", "Decisive Strike"),
    ("survivor", "Bound by Obsession", "Object of Obsession"),
    ("survivor", "Down to the Last", "Sole Survivor"),
    ("killer", "Keep Them Waiting", "Save the Best for Last"),
    ("killer", "See How They Run", "Play with Your Food"),
    ("killer", "Cull the Weak", "Dying Light"),
    # Hellraiser: The Cenobite
    ("killer", "No Holds Barred", "Deadlock"),
    ("killer", "Hex: Fortune's Fool", "Hex: Plaything"),
    ("killer", "Scourge Hook: Weeping Wounds", "Scourge Hook: Gift of Pain"),
    # Chucky: The Good Guy
    ("killer", "Hex: Eye for an Eye", "Hex: Two Can Play"),
    ("killer", "One-Track Mind", "Friends 'til the End"),
    ("killer", "Gaining Steam", "Batteries Included"),
    # Stranger Things: restored licensed names, with past general names
    ("survivor", "Babysitter", "Guardian"),
    ("survivor", "Camaraderie", "Kinship"),
    ("survivor", "Second Wind", "Renewal"),
    ("survivor", "Better Together", "Situational Awareness"),
    ("survivor", "Fixated", "Self-Aware"),
    ("survivor", "Inner Strength", "Inner Healing"),
    ("killer", "Surge", "Jolt"),
    ("killer", "Cruel Limits", "Claustrophobia"),
    ("killer", "Mindbreaker", "Fearmonger"),
)
from dbd_tracker import catalog_updates
CATALOG_PATH = ROOT / "assets" / "catalog.json"
CATALOG_CACHE = DATA / "catalog.json"
BASE_CATALOG = {
    "schema": 1, "revision": 1, "game_patch": "10.3.2b",
    "perks": MODEL_PERK_NAMES,
    "characters": json.loads((ROOT / "assets" / "characters.json").read_text(encoding="utf-8")),
    "perk_ru": json.loads((ROOT / "assets" / "perk-names.ru.json").read_text(encoding="utf-8")),
    "renames": [list(row) for row in BASE_PERK_RENAMES],
}
CATALOG = catalog_updates.load(CATALOG_PATH, CATALOG_CACHE, BASE_CATALOG)
PERK_NAMES = CATALOG["perks"]
CHARACTERS = CATALOG["characters"]


def text_key(s: str) -> str:
    return unicodedata.normalize("NFC", s.strip()).casefold()

def char_key(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s).upper() if c.isalnum() and not unicodedata.combining(c))

CHARACTER_ALIASES = {}
for base, data in CHARACTERS.items():
    for name in (base, data.get("en",base), data["ru"], *data["aliases"]):
        key = char_key(name)
        previous = CHARACTER_ALIASES.setdefault(key, base)
        if previous != base:
            raise ValueError(f"Ambiguous character alias: {name}")
KNOWN_NAMES = sorted({name.upper() for base, data in CHARACTERS.items()
                      for name in (base, data.get("en",base), data["ru"], *data["aliases"])},
                     key=lambda name: (-len(char_key(name)), -len(name), name))

def canonical_character(name):
    name = name.strip()
    return CHARACTER_ALIASES.get(char_key(name), name)

def character_display_name(name, language="en"):
    base = canonical_character(name)
    return CHARACTERS.get(base, {}).get(language, base)

def same_character(a, b):
    return bool(a and b and char_key(canonical_character(a)) == char_key(canonical_character(b)))

def parse_spreadsheet_id(value):
    value = value.strip()
    if not value:
        return ""
    if re.fullmatch(r"[A-Za-z0-9_-]+", value):
        return value
    from urllib.parse import urlsplit
    u = urlsplit(value)
    m = re.match(r"^/spreadsheets/(?:u/\d+/)?d/([A-Za-z0-9_-]+)(?:/|$)", u.path)
    if u.scheme == "https" and u.hostname == "docs.google.com" and m:
        return m.group(1)
    raise ValueError("Укажи ID или ссылку на Google Таблицу (docs.google.com).")

def credential_path(value, home=None):
    p = Path(value).expanduser()
    return p if p.is_absolute() else (home or APP_HOME) / p

def config(path=None, require_nick=True):
    path = Path(path or CONFIG)
    cfg = dict(DEFAULT_CONFIG)
    if path.exists():
        content = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(content, dict):
            raise ValueError("Файл настроек должен содержать JSON-объект.")
        cfg.update(content)
        if "language" not in content: cfg["language"]="ru"
    for key in ("my_nickname","spreadsheet_id","service_account_file"):
        if not isinstance(cfg[key],str):
            raise ValueError(f"Некорректное значение настройки {key}.")
        cfg[key] = cfg[key].strip()
    cfg["language"]=language_of(cfg)
    cfg["auto_check_updates"]=cfg.get("auto_check_updates") is not False
    cfg["auto_check_catalog"]=cfg.get("auto_check_catalog") is not False
    cfg["ui_animations"]=cfg.get("ui_animations") is not False
    cfg["auto_sync_google"]=cfg.get("auto_sync_google") is True
    cfg["auto_record_matches"]=cfg.get("auto_record_matches") is not False
    cfg["timeline_enabled"]=cfg.get("timeline_enabled") is True
    cfg["map_tracking_enabled"]=cfg.get("map_tracking_enabled") is not False
    cfg["capture_fps"]=normalize_rates(cfg.get("capture_fps"))
    from dbd_tracker.timeline_view import normalize_chase_gap
    cfg["chase_merge_gap"]=normalize_chase_gap(cfg.get("chase_merge_gap",5))
    if require_nick and not cfg["my_nickname"]:
        raise ValueError("Сначала запусти трекер и укажи свой ник.")
    return cfg

def save_config(cfg, path=None):
    path = Path(path or CONFIG)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)

def validate_settings(cfg, home=None):
    out = dict(cfg)
    out["language"]=language_of(out)
    out["auto_check_updates"]=out.get("auto_check_updates") is not False
    out["auto_check_catalog"]=out.get("auto_check_catalog") is not False
    out["ui_animations"]=out.get("ui_animations") is not False
    out["auto_sync_google"]=out.get("auto_sync_google") is True
    out["auto_record_matches"]=out.get("auto_record_matches") is not False
    out["timeline_enabled"]=out.get("timeline_enabled") is True
    out["map_tracking_enabled"]=out.get("map_tracking_enabled") is not False
    out["capture_fps"]=normalize_rates(out.get("capture_fps"))
    from dbd_tracker.timeline_view import normalize_chase_gap
    out["chase_merge_gap"]=normalize_chase_gap(out.get("chase_merge_gap",5))
    nick = out.get("my_nickname", "").strip()
    if not nick:
        raise ValueError("Укажи свой ник из итоговой таблицы игры.")
    out["my_nickname"] = nick
    sid = parse_spreadsheet_id(out.get("spreadsheet_id", ""))
    out["spreadsheet_id"] = sid
    key = out.get("service_account_file", "").strip()
    if sid:
        if not key or not credential_path(key,home).is_file():
            raise ValueError("Выбери файл JSON сервисного аккаунта для Google Sheets.")
        # Validate type without displaying or copying the private key.
        try:
            value=json.loads(credential_path(key,home).read_text(encoding="utf-8-sig"))
            valid=isinstance(value,dict) and value.get("type")=="service_account" and bool(value.get("client_email")) and bool(value.get("private_key"))
        except (OSError,ValueError,TypeError):
            valid=False
        if not valid:
            raise ValueError("Выбранный JSON не является ключом сервисного аккаунта.")
    out["service_account_file"] = key
    return out

def settings_dialog(parent,cfg,transfer=None,catalog_check=None,catalog_status=None):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    L=lambda text:translate(language_of(cfg),text)
    win=tk.Toplevel(parent)
    win.title(L("DBD Tracker · Настройки / Settings"))
    win.configure(bg=theme.BG)
    win.resizable(False,False)
    if parent.winfo_viewable():win.transient(parent)
    notebook=ttk.Notebook(win,style="Settings.TNotebook");notebook.pack(fill="both",expand=True,padx=16,pady=(16,0))
    frame=ttk.Frame(notebook,padding=12)
    notebook.add(frame,text="Основные" if language_of(cfg)=="ru" else "General")
    from dbd_tracker.capture_rate_view import CaptureRateView
    rates=CaptureRateView(notebook,cfg,language_of(cfg))
    notebook.add(rates,text="Производительность" if language_of(cfg)=="ru" else "Performance")
    ttk.Label(frame,text=L("Настройки"),style="Heading.TLabel").grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,17))
    nickname=tk.StringVar(master=win,value=cfg.get("my_nickname",""))
    sheet=tk.StringVar(master=win,value=cfg.get("spreadsheet_id",""))
    key=tk.StringVar(master=win,value=cfg.get("service_account_file",""))
    ttk.Label(frame,text=L("Твой ник в игре / Your in-game nickname"),style="Section.TLabel").grid(row=1,column=0,columnspan=2,sticky="w")
    entry=ttk.Entry(frame,textvariable=nickname,width=54);entry.grid(row=2,column=0,columnspan=2,sticky="ew",pady=(4,12))
    ttk.Separator(frame).grid(row=3,column=0,columnspan=2,sticky="ew",pady=8)
    ttk.Label(frame,text=L("Google Sheets (необязательно / optional)"),style="Section.TLabel").grid(row=4,column=0,columnspan=2,sticky="w")
    ttk.Label(frame,text=L("Ссылка на отдельную таблицу / Spreadsheet URL")).grid(row=5,column=0,columnspan=2,sticky="w",pady=(10,3))
    ttk.Entry(frame,textvariable=sheet,width=54).grid(row=6,column=0,columnspan=2,sticky="ew")
    ttk.Label(frame,text=L("JSON сервисного аккаунта / Service account JSON")).grid(row=7,column=0,columnspan=2,sticky="w",pady=(10,3))
    ttk.Entry(frame,textvariable=key,width=42).grid(row=8,column=0,sticky="ew")
    def browse():
        path=filedialog.askopenfilename(parent=win,filetypes=[("JSON","*.json"),("All files","*.*")])
        if path:key.set(path)
    ttk.Button(frame,text=L("Выбрать / Browse"),command=browse).grid(row=8,column=1,padx=(6,0))
    ttk.Label(frame,text=L("Оставь Google Sheets пустым для локального режима.\nLeave Google Sheets empty for local-only use."),justify="left",style="Muted.TLabel",wraplength=520).grid(row=9,column=0,columnspan=2,sticky="w",pady=10)
    lang=tk.StringVar(master=win,value="Русский" if language_of(cfg)=="ru" else "English")
    auto_update=tk.BooleanVar(master=win,value=cfg.get("auto_check_updates",True))
    auto_sync=tk.BooleanVar(master=win,value=cfg.get("auto_sync_google",False))
    ttk.Label(frame,text="Language / Язык").grid(row=10,column=0,sticky="w",pady=(4,2))
    ttk.Combobox(frame,textvariable=lang,values=("English","Русский"),state="readonly",width=16).grid(row=10,column=1,sticky="e")
    ttk.Checkbutton(frame,text=L("Автоматически проверять обновления"),variable=auto_update).grid(row=11,column=0,columnspan=2,sticky="w",pady=6)
    ttk.Checkbutton(frame,text=L("Автоматически синхронизировать Google Sheets"),variable=auto_sync).grid(row=12,column=0,columnspan=2,sticky="w",pady=3)
    timeline_enabled=tk.BooleanVar(master=win,value=cfg.get("timeline_enabled",False))
    ttk.Checkbutton(frame,text="Записывать хронологию (нагружает процессор)" if language_of(cfg)=="ru" else "Record timeline (CPU intensive)",variable=timeline_enabled).grid(row=13,column=0,columnspan=2,sticky="w",pady=3)
    map_tracking=tk.BooleanVar(master=win,value=cfg.get("map_tracking_enabled",True))
    ttk.Checkbutton(frame,text="Распознавать карты для статистики" if language_of(cfg)=="ru" else "Detect maps for statistics",variable=map_tracking).grid(row=14,column=0,columnspan=2,sticky="w",pady=3)
    animations=tk.BooleanVar(master=win,value=cfg.get("ui_animations",True))
    ttk.Checkbutton(frame,text="Анимации интерфейса" if language_of(cfg)=="ru" else "Interface animations",variable=animations).grid(row=15,column=0,columnspan=2,sticky="w",pady=3)
    chase_gap=tk.StringVar(master=win,value=f"{cfg.get('chase_merge_gap',5):g}")
    ttk.Label(frame,text="Объединять погони при паузе менее (с)" if language_of(cfg)=="ru" else "Merge chases with gaps shorter than (s)").grid(row=16,column=0,sticky="w",pady=4)
    ttk.Spinbox(frame,textvariable=chase_gap,from_=0,to=30,increment=1,width=8).grid(row=16,column=1,sticky="e")
    auto_record=tk.BooleanVar(master=win,value=cfg.get("auto_record_matches",True))
    ttk.Checkbutton(frame,text="Автоматически записывать матчи" if language_of(cfg)=="ru" else "Automatically record matches",variable=auto_record).grid(row=17,column=0,columnspan=2,sticky="w",pady=3)
    auto_catalog=tk.BooleanVar(master=win,value=cfg.get("auto_check_catalog",True))
    ru=language_of(cfg)=="ru"
    catalog_page=ttk.Frame(notebook,padding=18)
    notebook.add(catalog_page,text="Каталоги" if ru else "Catalogs")
    ttk.Label(catalog_page,text="Перки и персонажи" if ru else "Perks and characters",style="Heading.TLabel").pack(anchor="w",pady=(0,8))
    ttk.Label(catalog_page,text=f"{'Версия игры' if ru else 'Game patch'}: {CATALOG['game_patch']} · {'Редакция' if ru else 'Revision'}: {CATALOG['revision']}").pack(anchor="w",pady=(0,8))
    ttk.Label(catalog_page,text="Автоматически загружаются названия, переводы и псевдонимы. Новая редакция применяется при следующем запуске. История матчей не изменяется." if ru else "Names, translations and aliases update automatically. A new revision is applied the next time you launch the app. Match history is unchanged.",wraplength=420,style="Muted.TLabel").pack(anchor="w",pady=(0,16))
    ttk.Checkbutton(catalog_page,text="Автоматически проверять каталоги" if ru else "Automatically check catalogs",variable=auto_catalog).pack(anchor="w",pady=(0,12))
    if catalog_check is not None:
        ttk.Button(catalog_page,text="Проверить сейчас" if ru else "Check now",command=lambda:catalog_check(True),style="Accent.TButton").pack(anchor="w")
        ttk.Label(catalog_page,textvariable=catalog_status,wraplength=420,style="Muted.TLabel").pack(anchor="w",pady=(10,0))
    answer=[]
    if transfer is not None:
        data_page=ttk.Frame(notebook,padding=18)
        ru=language_of(cfg)=="ru"
        notebook.add(data_page,text="Данные" if ru else "Data")
        ttk.Label(data_page,text="Перенос данных" if ru else "Data transfer",style="Heading.TLabel").pack(anchor="w",pady=(0,8))
        ttk.Label(data_page,text="Сохрани историю и выбранные настройки в ZIP или импортируй архив с другого компьютера." if ru else "Export history and selected preferences to a ZIP, or import an archive from another computer.",wraplength=420,style="Muted.TLabel").pack(anchor="w",pady=(0,16))
        def transfer_data():
            outcome=transfer(win)
            if outcome is not None:
                answer.append(outcome);win.destroy()
        ttk.Button(data_page,text="Экспорт и импорт…" if ru else "Export and import…",command=transfer_data,style="Accent.TButton").pack(anchor="w")
    def commit(event=None):
        try:
            result=validate_settings({**cfg,"my_nickname":nickname.get(),"spreadsheet_id":sheet.get(),"service_account_file":key.get(),"language":"ru" if lang.get()=="Русский" else "en","auto_check_updates":auto_update.get(),"auto_check_catalog":auto_catalog.get(),"auto_sync_google":auto_sync.get(),"auto_record_matches":auto_record.get(),"timeline_enabled":timeline_enabled.get(),"map_tracking_enabled":map_tracking.get(),"chase_merge_gap":chase_gap.get(),"ui_animations":animations.get(),"capture_fps":rates.values()})
            save_config(result)
        except (ValueError,OSError) as exc:
            messagebox.showerror("DBD Tracker",translate("ru" if lang.get()=="Русский" else "en",str(exc)),parent=win)
            return
        answer.append(result)
        win.destroy()
    foot=ttk.Frame(win);foot.pack(anchor="e",padx=16,pady=14)
    ttk.Button(foot,text=L("Сохранить / Save"),command=commit,style="Accent.TButton").pack(side="left",padx=5)
    ttk.Button(foot,text=L("Отмена / Cancel"),command=win.destroy).pack(side="left",padx=5)
    win.bind("<Return>",commit);win.bind("<Escape>",lambda _:win.destroy())
    win.lift()
    if not win.winfo_viewable():win.wait_visibility()
    theme.dark_titlebar(win);win.grab_set();entry.focus_set()
    parent.wait_window(win)
    return answer[0] if answer else None

# Built-in compact similarity signatures complement local reference icons and
# confirmed scoreboard examples. Only local examples retain full feature vectors.
PERK_UNKNOWN = "Не распознан"
PERK_EMPTY = "Нет перка"
PERK_UNRECORDED = "Не записан"
PERK_FEATURE_SIZE = 32
PERK_THRESHOLD = .90
PERK_MARGIN = .075
PERK_BUILTIN_THRESHOLD = .88
PERK_BUILTIN_MARGIN = .06
PERK_SIGNATURE_BITS = 256
PERK_SIGNATURE_PATH = ROOT / "assets" / "perk-signatures.tsv"
PERK_MODEL_BITS = 512
PERK_MODELS_PATHS = tuple(ROOT / "assets" / f"perk-models-{role}.tsv.gz" for role in ("survivor","killer"))
_PERK_POPCOUNT = np.unpackbits(np.arange(256,dtype=np.uint8)[:,None],axis=1).sum(1)
_SIGNATURE_PROJECTIONS = {}
# Filename exceptions from the current default pack; identifiers, not images.
PERK_FILENAME_ALIASES = {
    "generatorovercharge": ("killer", "Overcharge"),
    "darknessrevelated": ("killer", "Darkness Revealed"),
    "deadmanswitch": ("killer", "Dead Man's Switch"),
    "boondestroyer": ("killer", "Shattered Hope"),
    "floodofrage": ("killer", "Scourge Hook: Floods of Rage"),
    "cruelconfinement": ("killer", "Cruel Limits"),
    "hexbloodfavor": ("killer", "Hex: Blood Favour"),
    "bbqandchili": ("killer", "Barbecue & Chilli"),
    "vittoriosgambit": ("survivor", "Quick Gambit"),
    "franklinsloss": ("killer", "Franklin's Demise"),
    "awakenedawarenesss": ("killer", "Awakened Awareness"),
    "selfaware": ("killer", "Machine Learning"),
    "friendstilltheend": ("killer", "Friends 'til the End"),
    "thatanophobia": ("killer", "Thanatophobia"),
    "hatred": ("killer", "Rancor"),
    "toywiththem": ("killer", "Keep Them Waiting"),
    "desperatefocus": ("survivor", "Down to the Last"),
}
# Raw model labels that share artwork in the source pack. Keep both entries
# for compatibility with existing signature files; scoring merges their identity.
PERK_SHARED_NAMES = {
    ("survivor", "Object of Obsession"): "Bound by Obsession",
    ("survivor", "Decisive Strike"): "Will to Live",
    ("killer", "Dying Light"): "Cull the Weak",
    ("killer", "Play with Your Food"): "See How They Run",
    ("killer", "Hex: Plaything"): "Hex: Fortune's Fool",
}

# Verified DLC renames: (role, current public name, former name).
# Stranger Things returned in 2023; its original titles are current again.
# Keep raw catalog labels and models unchanged, but use one history identity.
PERK_RENAMES = tuple(map(tuple, CATALOG["renames"]))
WILL_TO_LIVE = "Will to Live (Decisive Strike)"
PERK_EQUIVALENT_NAMES = {
    name: f"{current} ({former})"
    for _,current,former in PERK_RENAMES for name in (current,former)
}


def unified_perk_name(name):
    return PERK_EQUIVALENT_NAMES.get(name,name)


def collapse_perk_rank(ranked):
    best={}
    for name,score in ranked:
        name=unified_perk_name(name)
        best[name]=max(best.get(name,-1),score)
    return sorted(best.items(),key=lambda p:(-p[1],p[0]))


def perk_key(value):
    return "".join(c for c in unicodedata.normalize("NFKD", str(value)).casefold()
                   if c.isalnum() and not unicodedata.combining(c))

# Role-specific validation includes historical general names even when absent
# from the present raw catalog. Both combined and single names are accepted.
PERK_CANONICAL_BY_ROLE = {
    role: {
        **{perk_key(name):unified_perk_name(name) for name in names},
        **{perk_key(value):f"{current} ({former})"
           for r,current,former in PERK_RENAMES if r==role
           for value in (current,former,f"{current} ({former})",f"{former} ({current})")},
    }
    for role,names in PERK_NAMES.items()
}


# All current titles are sourced from Russian game-name catalogues.
# Historic names come from archived localized notes and catalogues.
PERK_RUSSIAN = CATALOG["perk_ru"]
PERK_RU_DISPLAY = {
    unified_perk_name(name): PERK_RUSSIAN[name]
    for names in PERK_NAMES.values() for name in names
    if name in PERK_RUSSIAN
}
for role, current, former in PERK_RENAMES:
    label = unified_perk_name(current)
    current_ru = PERK_RUSSIAN[current]
    former_ru = PERK_RUSSIAN[former]
    localized = f"{current_ru} ({former_ru})"
    PERK_RU_DISPLAY[label] = localized
    for alias in (current_ru, former_ru, localized, f"{former_ru} ({current_ru})"):
        PERK_CANONICAL_BY_ROLE[role][perk_key(alias)] = label
# Current standalone titles take precedence over identical historical titles
# (Iron Grasp and the former Deadlock both appeared as Мертвая хватка).
# Search still offers both; the combined name always selects Deadlock.
for role, names in PERK_NAMES.items():
    for name in names:
        if name in PERK_RUSSIAN and name not in {former for _,_,former in PERK_RENAMES}:
            PERK_CANONICAL_BY_ROLE[role][perk_key(PERK_RUSSIAN[name])] = unified_perk_name(name)

# Keep internal recognition, learned references, and database names canonical.
def perk_display_name(name, language="en"):
    if language == "ru":
        return PERK_RU_DISPLAY.get(name, name)
    return name


def perk_search_choices(choices, query, role=None):
    """Search both game languages and both historical names; prefix first."""
    key=perk_key(query)
    if not key:
        return list(choices)
    def keys(name):
        canonical=canonical_perk(name,role) if role else None
        if not canonical:
            return (perk_key(name),)
        aliases=[name,canonical,perk_display_name(canonical,"ru")]
        for r,current,former in PERK_RENAMES:
            if r==role and unified_perk_name(current)==canonical:
                aliases.extend((current,former,PERK_RUSSIAN[current],PERK_RUSSIAN.get(former,former)))
                break
        return tuple(perk_key(v) for v in aliases)
    matches=[(name,keys(name)) for name in choices]
    return [name for name,variants in sorted(
        ((name,variants) for name,variants in matches if any(key in v for v in variants)),
        key=lambda item:not any(v.startswith(key) for v in item[1]))]


def bind_review_edit_shortcuts(entry):
    def control(event):
        action={"a":"select","c":"copy","v":"paste","x":"cut"}.get(event.keysym.lower())
        if sys.platform=="win32":
            action={65:"select",67:"copy",86:"paste",88:"cut"}.get(event.keycode,action)
        if action=="select":
            entry.selection_range(0,"end");entry.icursor("end")
        elif action:
            entry.event_generate({"copy":"<<Copy>>","paste":"<<Paste>>","cut":"<<Cut>>"}[action])
        else:return None
        return "break"
    entry.bind("<Control-KeyPress>",control)


def make_perk_picker(parent, var, choices, width, tk, ttk, no_matches="Нет совпадений", role=None):
    """Editable single-choice picker with an anchored, keyboard-friendly list."""
    from dbd_tracker.ui_controls import AnchoredPanel
    frame=ttk.Frame(parent)
    entry=tk.Entry(frame,textvariable=var,width=width,font=("Segoe UI",10),relief="flat",exportselection=False)
    bind_review_edit_shortcuts(entry)
    entry.pack(side="left",fill="x",expand=True,ipady=3)
    state={"popup":None,"list":None,"matches":[],"selecting":False}
    choices=list(choices)
    def closed():
        state.update(popup=None,list=None,matches=[])
    def close():
        popup=state["popup"]
        if popup is not None:popup.close()
    def choose(index):
        if 0<=index<len(state["matches"]):
            name=state["matches"][index]
            state["selecting"]=True
            try:
                var.set(name)
                entry.icursor("end")
                close()
                entry.focus_set()
                entry.selection_range(0,"end")
            finally:
                state["selecting"]=False
    def show(all_choices=False):
        if not entry.winfo_exists():
            return
        matches=choices if all_choices else perk_search_choices(choices,var.get(),role)
        popup=state["popup"]
        if popup is None or not popup.winfo_exists():
            popup=AnchoredPanel(frame,closed)
            panel=ttk.Frame(popup);panel.pack(fill="both",expand=True)
            lb=tk.Listbox(panel,exportselection=False,activestyle="none",font=("Segoe UI",10),bg=theme.FIELD,fg=theme.TEXT,selectbackground=theme.SELECTION,selectforeground=theme.TEXT,relief="flat",borderwidth=0,highlightthickness=0)
            scroll=ttk.Scrollbar(panel,orient="vertical",command=lb.yview)
            lb.configure(yscrollcommand=scroll.set)
            lb.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
            def click(event):
                i=lb.nearest(event.y);bounds=lb.bbox(i)
                if bounds and bounds[1]<=event.y<bounds[1]+bounds[3]:choose(i)
                return "break"
            lb.bind("<ButtonRelease-1>",click)
            lb.bind("<Return>",lambda e:(choose(lb.curselection()[0]),"break")[-1] if lb.curselection() else "break")
            lb.bind("<Escape>",lambda e:(close(),entry.focus_set(),"break")[-1])
            state.update(popup=popup,list=lb)
        lb=state["list"]
        state["matches"]=matches
        lb.delete(0,"end")
        for name in matches or [no_matches]:
            lb.insert("end",name)
        if matches:
            selected=0
            lb.selection_set(selected);lb.activate(selected);lb.see(selected)
        lb.configure(height=min(9,max(1,len(matches))))
        popup.update_idletasks()
        if state["popup"] is not popup:return
        from tkinter import font as tkfont
        measure=tkfont.Font(root=frame,font=lb.cget("font")).measure
        w=max(frame.winfo_width(),260,max(map(measure,matches or [no_matches]))+40)
        h=popup.winfo_reqheight()
        popup.show(w,h)
        entry.focus_set()
    def toggle():
        if state["popup"] is not None:
            close()
        else:
            entry.focus_set()
            show(True)
    ttk.Button(frame,text="▾",width=2,command=toggle,takefocus=False,style="Picker.TButton").pack(side="right")
    def editing(*_):
        if not state["selecting"] and entry.winfo_exists() and entry.focus_get() is entry:
            show()
    def move(delta):
        if state["popup"] is None:
            show(True)
            return "break"
        lb=state["list"]
        if state["matches"]:
            index=lb.curselection()[0] if lb.curselection() else 0
            index=max(0,min(len(state["matches"])-1,index+delta))
            lb.selection_clear(0,"end");lb.selection_set(index);lb.activate(index);lb.see(index)
        return "break"
    def accept(event):
        if event.state & 4:   # Ctrl+Enter still saves the match.
            return None
        lb=state["list"]
        if lb is not None:
            if lb.curselection() and state["matches"]:
                choose(lb.curselection()[0])
            return "break"
        return None
    def escape(event):
        if state["popup"] is not None:
            close()
            return "break"
    def focus_in(event):
        if state["popup"] is None:
            entry.after_idle(lambda:entry.selection_range(0,"end") if entry.winfo_exists() and state["popup"] is None else None)
    def select_all(event):
        entry.selection_range(0,"end");entry.icursor("end")
        return "break"
    entry.bind("<FocusIn>",focus_in)
    entry.bind("<Down>",lambda e:move(1))
    entry.bind("<Up>",lambda e:move(-1))
    entry.bind("<Return>",accept)
    entry.bind("<Escape>",escape)
    trace=var.trace_add("write",editing)
    def destroy_picker(event):
        if event.widget is frame:
            close()
            try:var.trace_remove("write",trace)
            except tk.TclError:pass
    frame.bind("<Destroy>",destroy_picker)
    return frame,entry


def canonical_perk(value, role):
    if value is None:
        return None
    value = str(value).strip()
    if not value or value in (PERK_EMPTY,EN[PERK_EMPTY]):
        return ""
    if value in (PERK_UNKNOWN, PERK_UNRECORDED,EN[PERK_UNKNOWN],EN[PERK_UNRECORDED]):
        return None
    # Do not accept a name from the wrong role or an OCR-invented name.
    return PERK_CANONICAL_BY_ROLE.get(role,{}).get(perk_key(value))

def normalize_perks(values, role):
    values = list(values or [])[:4]
    result = [canonical_perk(v, role) for v in values]
    result += [None] * (4-len(result))
    # A duplicate icon is almost always an erroneous recognition.
    counts = collections.Counter(v for v in result if v)
    return tuple(None if v and counts[v] > 1 else v for v in result)

def decode_perks(value, role):
    try:
        raw = json.loads(value)
        if not isinstance(raw, list) or not raw:
            return ()
        return normalize_perks(raw, role)
    except (ValueError, TypeError):
        return ()

def merge_perks(old, new, role):
    old = decode_perks(old, role)
    new = normalize_perks(new, role)
    if not old:
        return new
    # Recaptures may fill unknown slots; never replace names already confirmed.
    used = {p for p in old if p}
    out = list(old)
    for i, value in enumerate(new):
        if out[i] is None and value is not None and (not value or value not in used):
            out[i] = value
            if value:
                used.add(value)
    return tuple(out)

def perk_display(values):
    if not values:
        return [PERK_UNRECORDED]*4 + [""]
    return [PERK_UNKNOWN if v is None else PERK_EMPTY if v == "" else v for v in values] + [f"{sum(v is not None for v in values)}/4"]

def perk_crops(image, slot):
    """Same normalized 16:9 scoreboard coordinates as the nickname OCR."""
    image = image.convert("RGB")
    if image.size != (2048, 1148):
        image = image.resize((2048,1148), Image.Resampling.LANCZOS)
    y = 354 + 116 * (slot-1)
    xs=(242,299,357,414)
    # Locate the common purple diamond row rather than trusting exact HUD
    # coordinates. Compare chroma inside the diamond with its outer ring.
    # A median across four slots limits interference from empty slots.
    patch=np.asarray(image.crop((xs[0]-35,y-35,xs[-1]+35,y+37)),dtype=np.float32)
    r,g,b=patch.transpose(2,0,1)
    chroma=np.maximum(0,np.minimum(r-g,b-g))
    # The absolute chroma threshold used to disable alignment when the
    # entire scoreboard was dimmed. Scale only the alignment score, not
    # the displayed pixels. Use the bright self row as a common exposure
    # reference; a dark background alone cannot supply a reliable match.
    exposure=float(np.percentile(np.asarray(image.crop((210,275,880,850)))[::3,::3].max(axis=2),99.5))
    if 18<=exposure<100:
        chroma*=min(4.,200/exposure)
    yy,xx=np.indices((52,52))
    d=np.abs(xx-25.5)+np.abs(yy-25.5)
    inner,outer=d<=22,(d>=26)&(d<=33)
    def quality(dx,dy):
        crops=np.stack([chroma[9+dy:61+dy,x-xs[0]+9+dx:x-xs[0]+61+dx] for x in xs])
        return float(np.median(crops[:,inner].mean(1)-crops[:,outer].mean(1)))
    base=quality(0,0)
    score,dx,dy=max((quality(dx,dy),dx,dy) for dx in range(-8,9) for dy in range(-8,11))
    if score<2 or score<=base+.12:
        dx=dy=0
    return [image.crop((x+dx-26,y+dy-26,x+dx+26,y+dy+26)) for x in xs]

def _glyph_feature(signal):
    """Contrast-normalized shape, preserving aspect ratio and coarse texture."""
    signal = np.clip(signal,0,1).astype(np.float32)
    peak = float(np.max(signal))
    if peak < .1:
        return None
    mask = signal >= max(.25, peak*.38)
    ys,xs = np.where(mask)
    if len(xs) < 12 or np.ptp(xs) < 5 or np.ptp(ys) < 5:
        return None
    crop=signal[max(0,ys.min()-1):ys.max()+2,max(0,xs.min()-1):xs.max()+2]
    # Preserve aspect ratio; a normalized icon is not sensitive to HUD size.
    side=PERK_FEATURE_SIZE
    factor=28/max(crop.shape)
    w,h=max(1,round(crop.shape[1]*factor)),max(1,round(crop.shape[0]*factor))
    resized=Image.fromarray(np.uint8(crop*255)).resize((w,h),Image.Resampling.BILINEAR)
    canvas=np.zeros((side,side),dtype=np.float32)
    y,x=(side-h)//2,(side-w)//2
    canvas[y:y+h,x:x+w]=np.asarray(resized,dtype=np.float32)/255
    norm=float(np.linalg.norm(canvas))
    if norm < .1:
        return None
    return (canvas/norm).reshape(-1)

def scoreboard_feature(image):
    a=np.asarray(image.convert("RGB").resize((52,52),Image.Resampling.BILINEAR),dtype=np.float32)
    # The pale icon has higher minimum RGB intensity than the coloured diamond.
    # Exclude the diamond border and the rarity ticks in its top-right corner.
    yy,xx=np.indices((52,52))
    mask=(np.abs(xx-25.5)+np.abs(yy-25.5)<=24)
    mask &= ~((xx>=36)&(yy<=17))
    v=a.min(axis=2)
    baseline,high=np.percentile(v[mask],[32,96])
    if high-baseline < 7:
        return None
    signal=np.maximum(0,(v-baseline)/(high-baseline))
    signal[~mask]=0
    return _glyph_feature(signal)

def perk_detail_feature(feature):
    """Local contours retain small interior differences between similar glyphs."""
    if feature is None:return None
    canvas=feature.reshape(PERK_FEATURE_SIZE,PERK_FEATURE_SIZE)
    gy,gx=np.gradient(canvas)
    detail=np.hypot(gx,gy)
    norm=float(np.linalg.norm(detail))
    return detail.reshape(-1)/norm if norm>.01 else None


def scoreboard_fixed_feature(image):
    """Complement the cropped silhouette with its position in the diamond."""
    a=np.asarray(image.convert("RGB").resize((52,52),Image.Resampling.BILINEAR),dtype=np.float32)
    yy,xx=np.indices((52,52))
    mask=np.abs(xx-25.5)+np.abs(yy-25.5)<=25
    mask &= ~((xx>=36)&(yy<=17))
    v=a.min(axis=2)
    baseline,high=np.percentile(v[mask],[32,96])
    if high-baseline<5:
        return None
    signal=np.clip((v-baseline)/(high-baseline),0,1)
    signal[~mask]=0
    canvas=np.asarray(Image.fromarray(np.uint8(signal*255)).resize(
        (PERK_FEATURE_SIZE,PERK_FEATURE_SIZE),Image.Resampling.BILINEAR),dtype=np.float32)/255
    norm=float(np.linalg.norm(canvas))
    return canvas.reshape(-1)/norm if norm>.1 else None


def reference_feature(image):
    """Transparent foreground icons supplied by the user, not game files."""
    a=np.asarray(image.convert("RGBA"),dtype=np.float32)/255
    alpha=a[:,:,3]
    if np.min(alpha) < .5:
        # Keep the foreground, suppress dark shadows and transparent padding.
        signal=alpha*(.2+.8*a[:,:,:3].min(axis=2))
        return _glyph_feature(signal)
    return scoreboard_feature(image)

def perk_icon_name(filename):
    stem=Path(filename).stem
    stem=re.sub(r"^(?:T_(?:UI_)?)?icons?Perks?[_ -]*", "",stem,flags=re.I)
    k=perk_key(stem)
    alias=PERK_FILENAME_ALIASES.get(k)
    if alias and (k != "selfaware" or "umbra" in [x.casefold() for x in Path(filename.replace("\\", "/")).parts]):
        return alias
    # Some unlicensed/renamed perks retain the former technical filename.
    # Do not guess renamed icons: only names matching the current catalog or
    # an explicitly supplied manifest are accepted.
    matches=[]
    for role,names in PERK_NAMES.items():
        for name in names:
            key=perk_key(name)
            if key==k or perk_key(name.replace("&","and"))==k or key in ("hex"+k,"boon"+k,"scourgehook"+k,"teamwork"+k,"invocation"+k):
                matches.append((role,name))
    if len(matches)==1:
        return matches[0]
    historical=[(role,current) for role,current,former in PERK_RENAMES
                if perk_key(former)==k and former not in PERK_NAMES[role]
                and k!="selfaware"]
    return historical[0] if not matches and len(historical)==1 else None

def _similarity_hash(feature,bits):
    if feature is None:
        return None
    if bits not in _SIGNATURE_PROJECTIONS:
        rng=np.random.RandomState(20261224)
        _SIGNATURE_PROJECTIONS[bits]=(rng.randint(0,2,(bits,PERK_FEATURE_SIZE**2),dtype=np.int8)*2-1).astype(np.float32)
    return np.packbits(np.einsum("ij,j->i",_SIGNATURE_PROJECTIONS[bits],feature,optimize=False)>=0)

def perk_signature(feature):
    """Legacy compact similarity hash; no source image or pixel grid retained."""
    return _similarity_hash(feature,PERK_SIGNATURE_BITS)

def perk_model_signature(feature):
    """Higher precision recognition signature for the multi-template models."""
    return _similarity_hash(feature,PERK_MODEL_BITS)


def read_perk_signatures(path):
    result={}
    if not path or not Path(path).is_file():
        return result
    lines=Path(path).read_text(encoding="utf-8").splitlines()
    if not lines or lines[0]!="# simhash-rademacher-256-v1":
        raise ValueError("Unknown perk signature format")
    for line in lines[1:]:
        if not line or line.startswith("#"):
            continue
        role,name,value=line.split("\t")
        if name not in PERK_NAMES.get(role,[]):
            continue
        if len(value)!=PERK_SIGNATURE_BITS//4:
            raise ValueError("Invalid signature length")
        bits=np.unpackbits(np.frombuffer(bytes.fromhex(value),dtype=np.uint8))
        result.setdefault((role,name),[]).append(bits)
    return result


def read_perk_models(path):
    import gzip
    if not path or not Path(path).is_file():
        return {}
    models={}
    with gzip.open(path,"rt",encoding="utf-8") as stream:
        if stream.readline().rstrip()!="# dbd-perk-models-512-v3":
            raise ValueError("Unknown perk model format")
        for line in stream:
            mode,role,name,value=line.rstrip("\n").split("\t")
            if mode not in ("shape","frame","detail") or name not in PERK_NAMES.get(role,[]):
                raise ValueError("Unknown perk model label")
            if len(value)!=PERK_MODEL_BITS//4:
                raise ValueError("Invalid perk model signature length")
            models.setdefault((mode,role,name),set()).add(bytes.fromhex(value))
    return models


def choose_perk_candidate(shape,frame):
    """Require a confidence gap against genuinely different perks."""
    shape,frame=collapse_perk_rank(shape),collapse_perk_rank(frame)
    def confident(ranked,threshold,margin):
        return len(ranked)>=2 and ranked[0][1]>=threshold and ranked[0][1]-ranked[1][1]>=margin
    a=shape[0][0] if confident(shape,.88,.04) else None
    b=frame[0][0] if confident(frame,.90,.045) else None
    if a and b and a!=b:
        return None
    name=a or b
    # Agreement between complementary views may identify a dim icon whose
    # closest alternatives are individually less separated.
    if not name and len(shape)>=2 and len(frame)>=2 and shape[0][0]==frame[0][0]:
        if confident(shape,.86,.018) and confident(frame,.80,.008):
            name=shape[0][0]
    return name


def refine_perk_candidate(accepted,shape,frame,detail):
    """Only resolve close candidates with independent, separated detail evidence."""
    if len(detail)<2 or len(shape)<2 or len(frame)<2:return accepted
    detail=collapse_perk_rank(detail)
    if len(detail)<2:return accepted
    name,score=detail[0]
    if score<.83 or score-detail[1][1]<.045:return accepted
    def plausible(rank):
        return any(n==name and v>=.78 and rank[0][1]-v<=.045 for n,v in rank[:3])
    if not plausible(shape) or not plausible(frame):return accepted
    if accepted and accepted!=name:
        # Don't replace an already plausible answer with competing evidence.
        return None
    return name


def choose_trimmed_perk(frame, shapes):
    """Strong, repeatable trimmed silhouette plus corroborating original layout."""
    if len(frame)<2 or len(shapes)!=2 or any(len(rank)<2 for rank in shapes):
        return None
    name=shapes[0][0][0]
    if any(rank[0][0]!=name or rank[0][1]<.93 or rank[0][1]-rank[1][1]<.02 for rank in shapes):
        return None
    # A different clearly superior frame candidate remains a contradiction.
    return name if any(n==name and score>=.90 and frame[0][1]-score<=.012
                       for n,score in frame[:2]) else None


class PerkReferences:
    def __init__(self, path=None, builtin_path=None, model_path=None):
        self.path=Path(path or APP_HOME/"perk-references.json")
        self.items={}
        self._matrix={}
        self._signature_matrix={}
        self.builtin={}
        self.models={}
        self._model_matrix={}
        self.warning=""
        try:
            self.builtin=read_perk_signatures(builtin_path if builtin_path is not None else PERK_SIGNATURE_PATH if path is None else None)
        except (OSError,ValueError,TypeError):
            self.warning="Не удалось прочитать встроенную базу перков."
        try:
            paths=(model_path,) if model_path is not None else PERK_MODELS_PATHS if path is None and builtin_path is None else ()
            for source in paths:
                self.models.update(read_perk_models(source))
        except (OSError,ValueError,TypeError,EOFError):
            self.warning="Не удалось прочитать расширенную базу перков."
        self._model_modes={(mode,role) for mode,role,_ in self.models}
        if self.path.is_file():
            try:
                for entry in json.loads(self.path.read_text(encoding="utf-8")):
                    role,name,vector=entry
                    name=canonical_perk(name,role)
                    if not name:
                        continue
                    v=np.asarray(vector,dtype=np.float32)
                    if v.shape==(PERK_FEATURE_SIZE**2,) and np.isfinite(v).all() and np.linalg.norm(v)>.1:
                        self.items.setdefault((role,name),[]).append(v/np.linalg.norm(v))
            except (OSError,ValueError,TypeError):
                self.warning="Не удалось прочитать локальные эталоны перков."

    def count(self):
        return len({(role,unified_perk_name(name)) for role,name in
                    self.items.keys() | self.builtin.keys() | {(role,name) for _,role,name in self.models}})

    def add(self, role, name, feature):
        name=canonical_perk(name,role)
        if not name or feature is None:
            return False
        vectors=self.items.setdefault((role,name),[])
        if any(float(v @ feature)>.995 for v in vectors):
            return False
        # A few lighting variants per perk are sufficient for fast local matching.
        if len(vectors)>=8:
            vectors.pop(0)
        vectors.append(feature)
        self._matrix.clear()
        return True

    def save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        temp=self.path.with_suffix(".tmp")
        temp.write_text(json.dumps([[r,n,np.round(v,5).tolist()] for (r,n),vs in self.items.items() for v in vs],ensure_ascii=False,separators=(",",":")),encoding="utf-8")
        os.replace(temp,self.path)

    def rank(self, feature, role):
        if feature is None:
            return []
        if role not in self._matrix:
            pairs=[(n,v) for (r,n),vectors in self.items.items() if r==role for v in vectors]
            self._matrix[role]=([n for n,v in pairs],np.stack([v for n,v in pairs]) if pairs else None)
        names,matrix=self._matrix[role]
        # Compare local vectors and compact built-in signatures by estimated cosine similarity.
        best={}
        if matrix is not None:
            for name,value in zip(names,matrix@feature):
                best[name]=max(best.get(name,-1),float(value))
        if role not in self._signature_matrix:
            pairs=[(n,v) for (r,n),vectors in self.builtin.items() if r==role for v in vectors]
            self._signature_matrix[role]=([n for n,v in pairs],np.stack([v for n,v in pairs]) if pairs else None)
        hash_names,hash_matrix=self._signature_matrix[role]
        if hash_matrix is not None:
            query=np.unpackbits(perk_signature(feature))
            distance=np.count_nonzero(hash_matrix!=query,axis=1)/PERK_SIGNATURE_BITS
            for name,value in zip(hash_names,np.cos(np.pi*distance)):
                best[name]=max(best.get(name,-1),float(value))
        return sorted(best.items(),key=lambda p:(-p[1],p[0]))

    def model_rank(self, feature, role, mode):
        if feature is None:
            return []
        key=(mode,role)
        if key not in self._model_matrix:
            names=sorted(n for m,r,n in self.models if m==mode and r==role)
            groups=[sorted(self.models[mode,role,n]) for n in names]
            starts=np.cumsum([0]+[len(group) for group in groups[:-1]])
            matrix=np.frombuffer(b"".join(h for group in groups for h in group),dtype=np.uint8).reshape(-1,PERK_MODEL_BITS//8)
            self._model_matrix[key]=(names,starts,matrix)
        names,starts,matrix=self._model_matrix[key]
        if not names:
            return []
        distances=_PERK_POPCOUNT[np.bitwise_xor(matrix,perk_model_signature(feature))].sum(1)
        distances=np.minimum.reduceat(distances,starts)
        scores=np.cos(np.pi*distances/PERK_MODEL_BITS)
        return sorted(zip(names,map(float,scores)),key=lambda p:(-p[1],p[0]))

    def suggest(self, image, role):
        accepted,ranked=self._suggest_once(image,role)
        if accepted or not ranked or image.width<48 or image.height<48:
            return accepted,ranked
        # A row-wide diamond alignment is not exact for every individual icon.
        # Retry only uncertain slots, with two modest central crops; both must
        # pass the normal thresholds and agree with the original shortlist.
        w,h=image.size
        trials=[self._suggest_once(image.crop((i,i,w-i,h-i)),role) for i in (1,2)]
        names=[name for name,_ in trials]
        if names[0] and names[0]==names[1] and names[0] in {name for name,_ in ranked[:2]}:
            accepted=names[0]
        # Tight glyph crops can remove the rarity ticks and diamond edge,
        # but distort the frame-based feature. Use the original frame as
        # independent evidence instead of requiring both distorted frames
        # to pass the same threshold. Only for unresolved slots.
        if not accepted and ("shape",role) in getattr(self,"_model_modes",()) and ("frame",role) in self._model_modes:
            frame=collapse_perk_rank(self.model_rank(scoreboard_fixed_feature(image),role,"frame"))
            shapes=[collapse_perk_rank(self.model_rank(
                scoreboard_feature(image.crop((i,i,w-i,h-i))),role,"shape")) for i in (2,3)]
            accepted=choose_trimmed_perk(frame,shapes)
        best=dict(ranked)
        for _,candidates in trials:
            for name,score in candidates:best[name]=max(best.get(name,-1),score)
        return accepted,sorted(best.items(),key=lambda p:(p[0]!=accepted,-p[1],p[0]))

    def _suggest_once(self, image, role):
        feature=scoreboard_feature(image)
        ranked=self.rank(feature,role)
        if {("shape",role),("frame",role)} <= self._model_modes:
            shape=self.model_rank(feature,role,"shape")
            frame=self.model_rank(scoreboard_fixed_feature(image),role,"frame")
            best=dict(shape)
            # Keep exact locally corrected vectors; do not mix the older,
            # lower precision built-in scores into the new model rank.
            if feature is not None:
                names,matrix=self._matrix[role]
                if matrix is not None:
                    for name,score in zip(names,matrix@feature):
                        best[name]=max(best.get(name,-1),float(score))
            shape=sorted(best.items(),key=lambda p:(-p[1],p[0]))
            shape,frame=collapse_perk_rank(shape),collapse_perk_rank(frame)
            accepted=choose_perk_candidate(shape,frame)
            close=any(len(rank)>=2 and rank[0][1]-rank[1][1]<.055 for rank in (shape,frame))
            if ("detail",role) in self._model_modes and (not accepted or close):
                detail=self.model_rank(perk_detail_feature(feature),role,"detail")
                accepted=refine_perk_candidate(accepted,shape,frame,detail)
            # All recognized candidates are ordered by best similarity, not
            # alphabetically after the first six. Never call these probabilities.
            candidates={}
            for name,score in shape+frame:
                candidates[name]=max(candidates.get(name,-1),score)
            return accepted,sorted(candidates.items(),key=lambda p:(-p[1],p[0]))
        ranked=collapse_perk_rank(ranked)
        if not ranked:
            return None, []
        # Two independent candidate names are needed for a meaningful margin.
        first=ranked[0]
        threshold=PERK_BUILTIN_THRESHOLD if self.builtin else PERK_THRESHOLD
        margin=PERK_BUILTIN_MARGIN if self.builtin else PERK_MARGIN
        accepted=(len(ranked)>=2 and first[1]>=(threshold if len(ranked)>=10 else .96)
                  and first[1]-ranked[1][1]>=margin)
        return (first[0] if accepted else None), ranked

    def import_pack(self, location):
        """Read PNGs from a local folder or ZIP. Never extract into the game."""
        import io, zipfile
        location=Path(location)
        added=unmapped=0
        def ingest(filename, data):
            nonlocal added,unmapped
            role_name=perk_icon_name(filename)
            if role_name is None:
                unmapped+=1
                return
            try:
                with Image.open(io.BytesIO(data)) as im:
                    if im.width>2048 or im.height>2048:
                        return
                    added+=int(self.add(*role_name, reference_feature(im)))
            except (OSError,ValueError):
                return
        def is_perk(path):
            return path.lower().endswith(".png") and ("perks" in [x.lower() for x in Path(path).parts] or re.search(r"iconperks?",Path(path).stem,re.I))
        if location.is_dir():
            for p in sorted(location.rglob("*.png")):
                if is_perk(str(p)) and p.stat().st_size<=4_000_000:
                    ingest(str(p),p.read_bytes())
        elif zipfile.is_zipfile(location):
            with zipfile.ZipFile(location) as z:
                for info in z.infolist():
                    if not info.is_dir() and info.file_size<=4_000_000 and is_perk(info.filename):
                        ingest(info.filename,z.read(info))
        else:
            raise ValueError("Выбери ZIP или папку с эталонными PNG.")
        if added:
            self.save()
        return added,unmapped

def perk_stats(observations, self_only, now=None):
    """Exact pick rates only among completely read builds. Partial positives
    remain in the confirmed count, but must not bias the pick-rate denominator."""
    now=(now or datetime.now().astimezone()).timestamp()
    groups=collections.defaultdict(list)
    for role,relation,perks,date,result in observations:
        if role not in PERK_NAMES or (relation=="self")!=self_only:
            continue
        # Historical builds not recorded at all are not a sample.
        if not perks:
            continue
        groups[(role,relation)].append((perks,date,result))
    header=["Роль","Отношение","Перк","Выборов (все)","Выборов (полные)","Полных билдов","Билдов записано","Частота выбора","За 7 дней","За 30 дней","Исходов известно","Побеги / убийства"]
    output=[header]
    for (role,relation),builds in sorted(groups.items(),key=lambda x:(x[0][0]!="survivor",x[0][1])):
        complete=[b for b in builds if all(v is not None for v in b[0])]
        def recent(b,days):
            timestamp=safe_date_order(b[1])
            return 0<=now-timestamp<=days*86400
        periods=[[b for b in complete if recent(b,d)] for d in (7,30)]
        names=set(p for perks,_,_ in builds for p in perks if p)
        result_rows=[]
        for name in names:
            selected=[b for b in builds if name in b[0]]
            n=sum(name in b[0] for b in complete)
            outcomes=[b[2] for b in selected if b[2] is not None]
            result_rows.append([ROLES[role],"Я" if relation=="self" else RELATIONS.get(relation,"Не определено"),name,len(selected),n,len(complete),len(builds),
                  n/len(complete) if complete else "",*[sum(name in b[0] for b in subset)/len(subset) if subset else "" for subset in periods],
                  len(outcomes),sum(outcomes)/len(outcomes) if outcomes else ""])
        result_rows.sort(key=lambda r:(-r[3],r[2].casefold()))
        output.extend(result_rows)
    return output

def build_stats(observations):
    groups=collections.defaultdict(list)
    for role,relation,perks,date,result in observations:
        if role in PERK_NAMES and perks and all(p is not None for p in perks):
            groups[(role,relation)].append((perks,result))
    output=[["Роль","Отношение","Перк 1","Перк 2","Перк 3","Перк 4","Матчей / игроков","Полных билдов","Доля выбора","Исходов известно","Побеги / убийства"]]
    for (role,relation),builds in sorted(groups.items(),key=lambda x:(x[0][0]!="survivor",x[0][1]!="self",x[0][1])):
        choices=collections.defaultdict(list)
        for perks,outcome in builds:
            key=tuple(sorted(perks,key=lambda p:(not bool(p),p.casefold())))
            choices[key].append(outcome)
        for perks,outcomes in sorted(choices.items(),key=lambda p:(-len(p[1]),p[0])):
            known=[o for o in outcomes if o is not None]
            output.append([ROLES[role],"Я" if relation=="self" else RELATIONS.get(relation,"Не определено"),
                           *[p or PERK_EMPTY for p in perks],len(outcomes),len(builds),len(outcomes)/len(builds),len(known),
                           sum(known)/len(known) if known else ""])
    return output

@dataclass
class Row:
    slot: int
    character: str
    nickname: str
    role: str
    score: Optional[int]
    status: str
    confidence: float
    uncertain: bool
    notes: str = ""
    outcome: str = "unknown"
    perks: tuple = (None,None,None,None)

def demo_match(my_nick):
    """Fresh synthetic scoreboard rows; never read a game or user history."""
    examples = [
        ("STEVE HARRINGTON", my_nick, 28410, "self", "escaped", .99, "",
         ("Bond", "Lithe", "Adrenaline", "Hyperfocus")),
        ("LARA CROFT", "DemoScout", 21750, "player", "dead", .72, "варианты ника различаются",
         ("Windows of Opportunity", None, "Resilience", "Will to Live")),
        ("NEA KARLSSON", "Nea Karlsson", 19120, "anonymous", "dead", .98, "",
         ("Sprint Burst", "Kindred", "Iron Will", "")),
        ("TREVOR BELMONT", "", None, "skip", "unknown", .30, "",
         (None, "Dead Hard", "Unbreakable", "Borrowed Time")),
        ("THE SPIRIT", "DemoKiller", 33580, "player", "unknown", .99, "",
         ("Spirit Fury", "Rancor", "No Way Out", None)),
    ]
    used = {text_key(my_nick)}
    result = []
    for slot,(character,nick,score,status,outcome,confidence,notes,perks) in enumerate(examples,1):
        role = "killer" if slot == 5 else "survivor"
        if status == "player":
            while text_key(nick) in used: nick += "_"
            used.add(text_key(nick))
        if status == "anonymous" and text_key(nick) in used: nick = ""
        result.append(Row(slot,character,nick,role,score,status,confidence,bool(notes),notes,outcome,normalize_perks(perks,role)))
    return result

def dispatch_review(rows, learning, my_nick, demo, save, finish_demo):
    """A demo runs normal field normalization but never calls the save path."""
    if demo:
        normalize_submission(rows,my_nick)
        finish_demo()
    else:
        save(rows,learning)


def review_field_warnings(row, character, nickname, score, outcome, status, edited=()):
    """Missing vs uncertain values, with explicit decisions respected."""
    edited=set(edited)
    notes=row.notes.casefold()
    checks={}
    if not character.strip():
        checks["character"]="missing"
    elif char_key(character) not in CHARACTER_ALIASES or CHARACTERS[canonical_character(character)]["role"] != row.role or ("персонаж" in notes and "character" not in edited):
        checks["character"]="uncertain"
    # Intentional anonymity is not a recognition failure. Flag ambiguous
    # anonymous guesses until the user confirms the status or corrects it.
    doubtful_nick=any("ник" in reason and "свой ник" not in reason for reason in notes.split(";")) or "уверенность ocr" in notes
    if status!="anonymous" and not nickname.strip():
        checks["nickname"]="missing"
    elif doubtful_nick and "nickname" not in edited and "status" not in edited:
        checks["nickname"]="uncertain"
    if optional_score(score)<0:
        checks["score"]="missing"
    elif "очки" in notes and "score" not in edited:
        checks["score"]="uncertain"
    if row.role=="survivor" and outcome=="unknown":
        checks["outcome"]="missing"
    if "свой ник" in notes and "status" not in edited:
        checks["status"]="uncertain"
    return checks


def set_review_entry_warning(entry, warning):
    theme.entry_warning(entry,warning)


def classify(character, nickname, bot, my_nick):
    # A BOT badge means the original player may have disconnected. It must
    # never override a visible nickname, including our own.
    if nickname and text_key(nickname) == text_key(my_nick):
        return "self"
    if same_character(character, nickname):
        return "anonymous"
    return "player" if nickname.strip() else "skip"

def strip_bot_badge(text):
    return re.sub(r"(?:^|\s+)BOT\s*$", "", text, flags=re.I).strip()


def bot_badge_at(source,x0,x1):
    """Confirm an orange in-game badge, not an ordinary nickname ending BOT."""
    if source is None:
        return False
    h,w=source.shape[:2]
    left=max(0,round(x0),round(x1)-52)
    right=min(w,round(x1)+3)
    if right-left<8:return False
    b,g,r=source[:,left:right].astype(np.float32).transpose(2,0,1)
    warm=(r>g*1.12)&(g>b*1.4)&(r-b>22)&(r>45)
    cols=warm.mean(axis=0)>.25
    # The background badge is a continuous warm rectangle; a few orange
    # letters or decorative pixels alone are not sufficient.
    longest=run=0
    for value in cols:
        run=run+1 if value else 0
        longest=max(longest,run)
    return longest>=12 and warm.mean()>=.22

def ocr_distance(a,b):
    # Nickname spelling is preserved as read; this comparison is for
    # deciding whether OCR variants disagree enough to interrupt the user.
    a,b=text_key(a),text_key(b)
    prev=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        curr=[i]
        for j,y in enumerate(b,1):
            curr.append(min(curr[-1]+1,prev[j]+1,prev[j-1]+(x!=y)))
        prev=curr
    return prev[-1]

def similar_nick(a,b):
    if text_key(a)==text_key(b): return True
    size=max(len(a),len(b))
    # Even a single wrong character in a very short name is meaningful.
    return size>=4 and ocr_distance(a,b)<= (2 if size>=12 else 1)

def choose_row(candidates, my_nick, threshold=0.80, role=None):
    valid=[(canonical_character(c[0]),c[1].strip(),c[2],c[3],c[4])
           for c in candidates if c[0] and c[1].strip()]
    if not valid:
        # If only the character is visible, preserve it for quick review.
        names=[canonical_character(c[0]) for c in candidates if c[0]]
        name=next((n for n in names if n in CHARACTERS),names[0] if names else "")
        return name,"",0.0,"skip",["ник не прочитан"]
    # A split or joined character name may be misread as part of a nickname.
    # Prefer candidates with an exact catalog identity, not fuzzy nick guesses.
    def known_character(c):
        return c[0] in CHARACTERS and (role is None or CHARACTERS[c[0]]["role"]==role)
    known=[c for c in valid if known_character(c)]
    # Our exact known nickname is much more reliable than a competing OCR typo.
    own=[c for c in valid if text_key(c[1])==text_key(my_nick) and c[2]>=0.65]
    if known:valid=known+[c for c in own if c not in known]
    ranked=own or valid
    def votes(c):
        return sum(text_key(d[1])==text_key(c[1]) for d in valid)
    name,nick,conf,bot,separate=max(ranked,key=lambda c:(votes(c),c[2],c[4]))
    agreeing=[c for c in valid if text_key(c[1])==text_key(nick)]
    conf=max(c[2] for c in agreeing)
    count=len(agreeing)
    # Never silently combine a character from a competing nickname with
    # the selected nickname. Only fall back to other reads if none of
    # the agreeing ones has a known character.
    matched=[c for c in agreeing if known_character(c)]
    same_char=max(matched or valid,key=lambda c:(known_character(c),sum(char_key(d[0])==char_key(c[0]) for d in valid),c[4],c[2]))
    name=canonical_character(same_char[0])
    status=classify(name,nick,bot,my_nick)
    reasons=[]
    if not name:
        reasons.append("персонаж не прочитан")
    elif not known_character(same_char) or all(char_key(c[0])!=char_key(name) for c in agreeing):
        reasons.append("не удалось определить персонажа")
    elif any(known_character(c) and c[0]!=name and c[2]>=max(.75,conf-.12) for c in agreeing):
        reasons.append("различаются варианты персонажа")
    if status=="self":
        return name,nick,conf,status,reasons
    tied_nick=any(text_key(c[1])!=text_key(nick) and votes(c)>=count and c[2]>=max(.62,conf-.18) for c in valid)
    if status=="anonymous":
        # Do not save character-name placeholders as real nicknames.
        if tied_nick or (count==1 and any(not similar_nick(nick,c[1]) for c in valid)):
            reasons.append("неясно, скрыт ли ник")
        return name,nick,conf,status,reasons
    if count>=2:
        if tied_nick:
            reasons.append("различаются варианты ника")
        if conf<max(0.60,threshold-0.14):
            reasons.append("очень низкая уверенность OCR")
    else:
        if conf<threshold:
            reasons.append("неуверенно прочитан ник")
        elif len(valid)>1 and any(c[2]>=max(0.62,conf-0.18) and text_key(nick)!=text_key(c[1]) for c in valid):
            # Even a single substitution can denote another real player.
            reasons.append("различаются варианты ника")
    if any(same_character(c[0],c[1]) for c in valid) and status=="player":
        # A variant that reads the character name as the nickname may be a
        # hidden nickname; don't allow a typo to defeat the anonymity rule.
        reasons.append("неясно, скрыт ли ник")
    return name,nick,conf,status,reasons

def review_status(character,nickname,selected,my_nick):
    actual=classify(character,nickname,False,my_nick)
    if actual=="self": return "self"
    if selected=="self": return "self"
    if selected in ("skip","anonymous"): return selected
    return actual

def prefix_split(text):
    # Handles joined name/nick boxes, including a name OCR rendered without spaces.
    for name in KNOWN_NAMES:
        wanted = char_key(name)
        actual = ""
        for i, ch in enumerate(text):
            if ch.isalnum():
                actual += char_key(ch)
            if actual == wanted:
                end = i + 1
                if len(text) == end or not text[end].isalnum():
                    return name, text[end:].strip(" ,;")
                break
            if not wanted.startswith(actual):
                break
    # Unknown/legendary outfits: preserve the visible uppercase name.
    m = re.match(r"^([A-ZÀ-ÖØ-ÞА-ЯЁ0-9][A-ZÀ-ÖØ-ÞА-ЯЁ0-9 .'’\-]*(?: [A-ZÀ-ÖØ-ÞА-ЯЁ0-9][A-ZÀ-ÖØ-ÞА-ЯЁ0-9 .'’\-]*)?)\s+(.+)$", text)
    if m and m.group(2) and not m.group(2).isupper():
        return m.group(1).strip(), m.group(2).strip()
    return text.strip(), ""

# Coarse numeric descriptors learned from the supplied scoreboard screenshots.
# No external assets or game files are used. Unfamiliar glyphs remain unknown.
ICON_REFERENCES = {'escaped': [[0.584, 0.502, 0.333, 0.502, 0.416, 0.502, 0.0, 0.0, 0.333, 0.125, 0.0, 0.753, 0.584, 1.0, 0.749, 0.376, 0.0, 0.875, 0.333, 0.749, 0.584, 0.0, 0.251, 0.753, 0.333, 0.0, 0.169, 0.0, 0.333, 0.753, 0.416, 0.502, 0.333, 0.502, 0.584, 0.376, 0.438], [0.416, 0.251, 0.251, 0.416, 0.251, 0.416, 0.082, 0.0, 0.416, 0.082, 0.0, 0.502, 0.416, 0.627, 0.918, 0.416, 0.0, 0.667, 0.0, 0.875, 0.584, 0.169, 0.0, 0.835, 0.251, 0.125, 0.251, 0.0, 0.0, 0.918, 0.333, 0.251, 0.333, 0.502, 0.502, 0.667, 0.467], [0.502, 0.502, 0.416, 0.251, 0.333, 1.0, 0.0, 0.0, 0.502, 0.125, 0.0, 1.0, 0.251, 0.753, 0.667, 0.502, 0.0, 1.0, 0.169, 0.875, 0.667, 0.125, 0.0, 1.0, 0.416, 0.0, 0.333, 0.0, 0.0, 1.0, 0.416, 0.251, 0.416, 0.502, 0.502, 0.502, 0.438], [0.416, 0.251, 0.251, 0.416, 0.376, 0.835, 0.082, 0.0, 0.416, 0.251, 0.0, 0.502, 0.502, 0.376, 0.918, 0.502, 0.0, 0.667, 0.0, 0.753, 0.584, 0.251, 0.0, 0.667, 0.251, 0.251, 0.251, 0.082, 0.0, 0.584, 0.251, 0.251, 0.333, 0.502, 0.251, 0.502, 0.467]], 'dead': [[0.0, 0.051, 0.478, 0.478, 0.102, 0.0, 0.0, 0.353, 0.278, 0.639, 0.6, 0.761, 0.161, 0.349, 0.439, 0.478, 0.302, 0.961, 0.639, 0.0, 0.0, 0.0, 0.0, 0.278, 0.8, 0.102, 0.0, 0.0, 0.0, 0.0, 0.761, 0.0, 0.0, 0.0, 0.0, 0.0, 0.653], [0.416, 1.0, 1.0, 0.875, 0.667, 0.125, 0.667, 0.333, 0.89, 0.667, 0.667, 1.0, 0.749, 0.627, 0.667, 0.875, 0.502, 0.627, 0.333, 0.502, 0.251, 0.627, 0.416, 0.251, 0.0, 0.835, 0.11, 0.0, 0.443, 0.0, 0.0, 0.251, 0.502, 0.376, 0.667, 0.0, 0.477], [0.125, 1.0, 1.0, 1.0, 0.749, 0.376, 0.667, 0.443, 1.0, 0.835, 0.667, 1.0, 1.0, 0.584, 0.753, 0.627, 0.502, 0.875, 0.0, 0.835, 0.251, 0.627, 0.667, 0.376, 0.0, 0.443, 0.0, 0.0, 0.443, 0.0, 0.0, 0.169, 0.502, 0.376, 0.667, 0.0, 0.445]]}

# Ordinary small scoreboard skull (distinct from the sacrifice glyph).
# Only coarse shape statistics from the supplied crop are retained.
ICON_REFERENCES["dead"].extend([
    [0.169, 0.667, 1.0, 1.0, 1.0, 1.0, 0.627, 1.0, 1.0, 1.0, 1.0, 1.0, 0.502, 0.333, 0.333, 0.835, 0.0, 0.667, 0.667, 0.667, 1.0, 0.667, 1.0, 0.667, 0.0, 1.0, 0.749, 0.749, 1.0, 0.502, 0.0, 0.667, 0.835, 1.0, 1.0, 0.169, 0.35],
    [0.333, 1.0, 1.0, 1.0, 1.0, 0.667, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.667, 0.333, 0.835, 0.667, 0.502, 1.0, 0.502, 0.502, 0.753, 0.749, 0.627, 0.749, 0.0, 0.667, 0.667, 1.0, 0.667, 0.0, 0.333, 0.667, 0.667, 0.667, 0.667, 0.0, 0.332],
    [0.4, 0.933, 1.0, 1.0, 1.0, 0.702, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.753, 0.251, 1.0, 0.753, 0.251, 1.0, 0.8, 0.733, 0.6, 0.8, 0.733, 0.8, 0.0, 0.8, 0.702, 0.8, 1.0, 0.0, 0.102, 0.933, 0.8, 0.8, 0.733, 0.0, 0.338],
    [0.4, 0.933, 1.0, 1.0, 1.0, 0.6, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.753, 0.169, 0.875, 0.627, 0.251, 0.627, 0.702, 0.667, 0.6, 0.702, 0.667, 0.8, 0.0, 0.467, 0.702, 0.702, 0.733, 0.0, 0.0, 0.667, 0.702, 0.8, 0.667, 0.0, 0.338],
    [0.4, 0.867, 1.0, 1.0, 1.0, 0.4, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.627, 0.169, 0.753, 0.627, 0.251, 0.376, 0.702, 0.667, 0.502, 0.702, 0.6, 0.4, 0.0, 0.333, 0.502, 0.702, 0.4, 0.0, 0.0, 0.6, 0.702, 0.702, 0.667, 0.0, 0.338],
    [0.0, 0.502, 1.0, 1.0, 1.0, 0.667, 0.502, 1.0, 1.0, 1.0, 1.0, 1.0, 0.0, 0.502, 0.667, 1.0, 0.502, 1.0, 0.667, 0.835, 1.0, 0.333, 0.835, 0.667, 0.0, 0.251, 1.0, 1.0, 1.0, 0.0, 0.0, 0.502, 0.667, 0.667, 0.667, 0.0, 0.35],
    [0.0, 0.502, 0.667, 1.0, 1.0, 0.667, 0.502, 1.0, 1.0, 1.0, 1.0, 1.0, 0.0, 0.502, 0.667, 1.0, 0.333, 0.667, 0.333, 0.502, 1.0, 0.333, 0.835, 0.333, 0.0, 0.251, 0.502, 1.0, 0.753, 0.0, 0.0, 0.502, 0.667, 0.667, 0.667, 0.0, 0.35],
])

def outcome_descriptor(image, relative=None):
    a=np.asarray(image.convert("RGB"),dtype=np.float32)
    gray=a.mean(2)
    if relative is None:
        mask=(gray>=145)&((a.max(2)-a.min(2))<75)
    else:
        # Local contrast rather than a fixed white level, for dimmed rows.
        baseline,peak=np.percentile(gray,(50,97))
        if peak-baseline<12:return None
        neutral=(a.max(2)-a.min(2))<max(15,(peak-baseline)*.65)
        mask=(gray>=baseline+relative*(peak-baseline))&neutral
        if not .025<=mask.mean()<=.40:return None
    ys,xs=np.where(mask)
    if len(xs)<35: return None
    x0,x1=int(np.percentile(xs,2)),int(np.percentile(xs,98))+1
    y0,y1=int(np.percentile(ys,2)),int(np.percentile(ys,98))+1
    if x1-x0<8 or y1-y0<12: return None
    img=Image.fromarray((mask[y0:y1,x0:x1]*255).astype("uint8"))
    small=np.asarray(img.resize((6,6),Image.Resampling.BOX),dtype=float)/255
    return np.r_[small.flatten(),(x1-x0)/(y1-y0)*.7]

def detect_outcome(icon):
    def classify_feature(f,limit,margin):
        if f is None:return "unknown"
        scores=sorted((min(float(np.linalg.norm(f-np.asarray(v))) for v in refs),name)
                       for name,refs in ICON_REFERENCES.items())
        return scores[0][1] if scores[0][0]<=limit and scores[1][0]-scores[0][0]>=margin else "unknown"
    result=classify_feature(outcome_descriptor(icon),1.10,.35)
    if result!="unknown":return result
    # Dimmed rows need two agreeing contrast masks, not relaxed distances.
    votes=[classify_feature(outcome_descriptor(icon,t),1.10,.35) for t in (.50,.60)]
    if votes[0]==votes[1]:return votes[0]
    # Low-resolution scaling thickens pale strokes. If the wider mask
    # failed but the narrower mask matched, confirm with a still tighter
    # mask. Do not override two contradictory recognized outcomes.
    if votes[0]=="unknown" and votes[1]!="unknown":
        tighter=classify_feature(outcome_descriptor(icon,.65),1.10,.35)
        if tighter==votes[1]:return tighter
    return "unknown"

def scoreboard_title(boxes):
    title=char_key(" ".join(b[2] for b in boxes))
    return "SCOREBOARD" in title or ("ТАБЛИЦА" in title and ("РЕЗУЛЬТАТОВ" in title or "МАТЧА" in title))


def parse_score_text(text):
    # isdigit() includes e.g. superscript characters that int() rejects.
    digits=re.sub(r"\s","",text)
    return int(digits) if re.fullmatch(r"[0-9]{1,7}",digits) else None


def choose_score(reads):
    """Prefer supported numbers to a single optimistic OCR confidence."""
    values=collections.defaultdict(list)
    for value,confidence in reads:
        if value is not None:
            values[value].append(confidence)
    if not values:
        return None,True
    def rank(value):
        scores=values[value]
        return sum(c>=.55 for c in scores),max(scores),len(scores)
    best=max(values,key=rank)
    votes,confidence,_=rank(best)
    contradictory=any(v!=best and max(cs)>=.60 for v,cs in values.items())
    tied=any(v!=best and rank(v)[0]>=votes and max(cs)>=.60 for v,cs in values.items())
    return best,confidence<.65 or tied or (contradictory and votes<2)

class Reader:
    def __init__(self, cfg):
        # Lazy OCR imports keep startup and database-only tests lightweight.
        global cv2
        from dbd_tracker.performance_monitor import configure_opencv
        cv2=configure_opencv()
        from dbd_tracker.runtime_worker import make_ocr
        self.cfg = cfg
        self.references = PerkReferences()
        self.ocr = make_ocr(intra_op_num_threads=2, inter_op_num_threads=2)
        self._cyrillic=None
        self._cyrillic_attempted=False

    def cyrillic(self):
        if not self._cyrillic_attempted:
            self._cyrillic_attempted=True
            model=DATA/"overlays"/"models"/"cyrillic.onnx"
            keys=model.with_suffix(".txt")
            if model.is_file():
                try:
                    from dbd_tracker.runtime_worker import make_ocr
                    self._cyrillic=make_ocr(intra_op_num_threads=2,inter_op_num_threads=1,rec_model_path=str(model),**({"rec_keys_path":str(keys)} if keys.is_file() else {}))
                except Exception:
                    pass
        return self._cyrillic

    @staticmethod
    def sharpen(crop):
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        base = cv2.GaussianBlur(gray, (0, 0), 3)
        return np.clip((gray.astype(float)-base.astype(float))*5 + 100, 0, 255).astype("uint8")

    def boxes(self, crop, engine=None):
        if crop.ndim == 2:
            crop = cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR)
        enlarged = cv2.resize(crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        enlarged = cv2.copyMakeBorder(enlarged, 12,12,12,12, cv2.BORDER_CONSTANT, value=(100,100,100))
        result, _ = (engine if engine is not None else self.ocr)(enlarged, use_cls=False, text_score=0.45)
        boxes = []
        for box, txt, conf in result or []:
            x0 = (min(p[0] for p in box)-12)/3
            x1 = (max(p[0] for p in box)-12)/3
            boxes.append((x0,x1,txt.strip(),float(conf)))
        return sorted(boxes)

    def direct(self, crop):
        if crop.ndim == 2:
            crop = cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR)
        result,_ = self.ocr(cv2.resize(crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC),use_det=False,use_cls=False)
        return (result[0][0].strip(), float(result[0][1])) if result else ("",0.0)

    @staticmethod
    def parse_boxes(boxes, badge_source=None):
        # The name starts near x=6 or x=46 with a cross-play icon.
        chars = [(i,b) for i,b in enumerate(boxes) if -8 <= b[0] <= 65 and (sum(c.isalpha() for c in b[2])>=3 or re.match(r"^(?:2[BБ]|[AА]2)(?:\s|$)", b[2], re.I))]
        if not chars:
            return "", "", 0., False, False
        i, first = chars[0]
        name, initial = prefix_split(first[2])
        if not initial:
            name = canonical_character(first[2].strip(" ,;."))
        # RapidOCR sometimes separates the character's first and last names.
        # Extend only a contiguous initial run that exactly matches the catalog.
        if canonical_character(name) not in CHARACTERS:
            for end in range(i+1,min(i+4,len(boxes))):
                if boxes[end][0]-boxes[end-1][1]>24:break
                joined=" ".join(b[2] for b in boxes[i:end+1])
                candidate,tail=prefix_split(joined)
                if canonical_character(candidate) in CHARACTERS:
                    name,initial=candidate,tail
                    first=(first[0],boxes[end][1],joined,min(b[3] for b in boxes[i:end+1]))
                    i=end
                    break
        pattern=r"(?:^|\s)(?:BOT|B0T|БОТ|ВОТ)\s*$" if badge_source is not None else r"(?:^|\s)BOT\s*$"
        def has_badge(text,box):
            return bool(re.search(pattern,text,flags=re.I)) and (badge_source is None or bot_badge_at(badge_source,*box[:2]))
        bot=has_badge(initial,first)
        if bot:initial=re.sub(pattern,"",initial,flags=re.I).strip()
        parts = [initial] if initial else []
        confidence = first[3] if initial else 1.
        previous = first[1]
        # Only read consecutive boxes; ignore decorative banner fragments far to the right.
        for x0,x1,txt,conf in boxes[i+1:]:
            if x0-previous > 32:
                break
            if has_badge(txt,(x0,x1)):
                bot=True
                txt=re.sub(pattern,"",txt,flags=re.I).strip()
                if txt:
                    parts.append(txt)
                    confidence=min(confidence,conf)
                break
            parts.append(txt); confidence = min(confidence, conf); previous=x1
        nick = " ".join(parts).strip()
        return canonical_character(name), nick, confidence if nick else 0., bot, not bool(initial)

    def read(self, image):
        from dbd_tracker.ocr_filters import filtered_bgr
        from dbd_tracker.scoreboard_layout import height_normalized, locate, non_perk_shape
        self.review_image=None
        source=height_normalized(image)
        original=cv2.cvtColor(np.asarray(source),cv2.COLOR_RGB2BGR)
        layout=locate(source)
        self.layout_verified=layout.verified
        if not layout.verified and abs(source.width-2048)>45:
            raise ValueError("Не удалось определить расположение итоговой таблицы. Проверь масштаб интерфейса.")
        normalized_image=layout.normalize(source)
        a=cv2.cvtColor(np.asarray(normalized_image),cv2.COLOR_RGB2BGR)
        title_crop=original[65:195,:max(460,round(source.width*.25))]
        title_boxes=self.boxes(title_crop)
        if not scoreboard_title(title_boxes):
            title_boxes=self.boxes(self.sharpen(title_crop))
        if not scoreboard_title(title_boxes):
            wider=original[:335,:min(source.width,1000)]
            title_boxes=self.boxes(filtered_bgr(wider))
        if not scoreboard_title(title_boxes):
            cyrillic=self.cyrillic()
            if cyrillic is not None:title_boxes=self.boxes(wider,cyrillic)
        if not scoreboard_title(title_boxes):
            raise ValueError("Не найден MATCH SCOREBOARD. Открой итоговую таблицу после завершения матча.")
        rows=[]
        for idx in range(5):
            role="killer" if idx==4 else "survivor"
            y=298+116*idx
            crop=a[y-14:y+14,268:750]
            boost=self.sharpen(crop)
            candidates = [self.parse_boxes(self.boxes(v),crop) for v in (crop,boost,255-boost)]
            # Use the relaxed threshold even if an old config still has
            # min_nickname_confidence=0.97. The new option is opt-in tuning.
            threshold=float(self.cfg.get("auto_review_min_confidence",0.80))
            name,nick,conf,status,reasons=choose_row(candidates,self.cfg["my_nickname"],threshold,role)
            if reasons or status=="skip" or name not in CHARACTERS:
                # A larger text crop can recover clipped glyphs, especially
                # when the UI is scaled. Do not merge partial nickname guesses.
                wider=a[y-17:y+19,264:775]
                candidates.append(self.parse_boxes(self.boxes(wider),wider))
                candidates.append(self.parse_boxes(self.boxes(filtered_bgr(wider)),wider))
                cyrillic=self.cyrillic()
                if cyrillic is not None:
                    candidates.extend(self.parse_boxes(self.boxes(v,cyrillic),wider) for v in (wider,self.sharpen(wider)))
                name,nick,conf,status,reasons=choose_row(candidates,self.cfg["my_nickname"],threshold,role)
            score_crop=a[y+41:y+71,755:876]
            score_text, score_conf=self.direct(score_crop)
            alternatives=[(parse_score_text(score_text),score_conf)]
            if alternatives[0][0] is None or score_conf<.85:
                score_boost=self.sharpen(score_crop)
                for variant in (score_boost,255-score_boost,filtered_bgr(score_crop)):
                    t,p=self.direct(variant)
                    alternatives.append((parse_score_text(t),p))
            score,score_uncertain=choose_score(alternatives)
            if score is None:
                reasons.append("очки не прочитаны")
            elif score_uncertain:
                reasons.append("проверь очки")
            outcome=detect_outcome(normalized_image.crop((220,y-20,260,y+23))) if role=="survivor" else "unknown"
            if role=="survivor" and outcome=="unknown": reasons.append("проверь исход")
            perks=tuple(None if non_perk_shape(c) else self.references.suggest(c,role)[0] for c in perk_crops(normalized_image,idx+1))
            rows.append(Row(idx+1,name,nick,role,score,status,conf,bool(reasons),"; ".join(reasons),outcome,normalize_perks(perks,role)))
        if sum(r.status=="self" for r in rows)!=1:
            # The match needs one manual correction, but don't flag every row.
            target=next((r for r in rows if r.status=="self"), rows[0])
            target.uncertain=True
            target.notes=(target.notes+"; " if target.notes else "")+"не удалось однозначно найти свой ник"
        self.review_image=normalized_image
        return rows

def optional_score(value):
    # Legacy DB columns are non-null. Use -1 internally for unknown scores,
    # never a fabricated zero; exports turn it back into an empty cell.
    try:
        number=int(str(value).replace(" ", "").replace("\u00a0", ""))
        return number if 0<=number<=9999999 else -1
    except (TypeError, ValueError):
        return -1

def auto_record_ready(rows,my_nick,layout_verified=True):
    """Do not silently record doubtful identities, scores or outcomes.

    Unknown perks require review while the original screenshot is available.
    """
    if not layout_verified or len(rows)!=5 or sorted(r.slot for r in rows)!=[1,2,3,4,5]:return False
    own=[r for r in rows if r.status=="self" and text_key(r.nickname)==text_key(my_nick) and r.confidence>=.80]
    if not my_nick.strip() or len(own)!=1 or sum(r.status=="self" for r in rows)!=1:return False
    for r in rows:
        role="killer" if r.slot==5 else "survivor"
        if r.role!=role or CHARACTERS.get(canonical_character(r.character),{}).get("role")!=role:return False
        if any(perk is None for perk in r.perks):return False
        if r.uncertain or r.status not in ("self","player","anonymous") or optional_score(r.score)<0:return False
        if not r.nickname.strip() or r.confidence<.80:return False
        if role=="survivor" and (r.outcome=="unknown" or r.outcome not in OUTCOMES):return False
    return True


def normalize_submission(rows,my_nick):
    # The review UI is deliberately permissive. Incomplete OCR fields must
    # not prevent saving the other visible nicknames.
    normalized=[]
    for r in rows:
        character=canonical_character(r.character)
        nick=r.nickname.strip()
        status=review_status(character,nick,r.status,my_nick)
        if status=="player" and not nick:
            status="skip"
        normalized.append(replace(r,character=character,nickname=nick,score=optional_score(r.score),status=status,outcome=r.outcome if r.role=="survivor" and r.outcome in OUTCOMES else "unknown",perks=normalize_perks(r.perks,r.role)))
    exact=[r for r in normalized if r.nickname and text_key(r.nickname)==text_key(my_nick)]
    marked=[r for r in normalized if r.status=="self"]
    # Prefer the selected own row if exact nickname is not known.
    # If more than one row is marked as self, preserve the first valid one;
    # skip any extra self-labelled rows rather than storing them as a player.
    own=exact[0] if exact else (marked[0] if marked else None)
    if own is not None:
        normalized=[replace(r,status="self" if r.slot==own.slot else "skip" if r.status=="self" else r.status) for r in normalized]
    else:
        own=Row(0,"",my_nick,"unknown",-1,"self",0.0,False)
    return normalized,own

def validate(rows,my_nick):
    # Retain the helper for clients, but field validation is now non-blocking.
    return normalize_submission(rows,my_nick)[1]

def signature(rows):
    # Preserve the existing match fingerprint for complete scoreboards, to
    # avoid duplicating already recorded matches after updating the app.
    keys=sorted((r.role,char_key(canonical_character(r.character)),optional_score(r.score)) for r in rows)
    if any(score<0 or not char for role,char,score in keys):
        # For incomplete scoreboards include the visible names as evidence:
        # avoid treating all missing-score matches as one match.
        payload=[keys,sorted((r.role,text_key(r.nickname)) for r in rows)]
    else:
        payload=keys
    return hashlib.sha256(json.dumps(payload,ensure_ascii=False).encode()).hexdigest()

def local_datetime(value):
    if not value: return ""
    try: return datetime.fromisoformat(value).strftime("%d.%m.%Y %H:%M")
    except (ValueError,TypeError): return str(value)

def sheet_date(value):
    # Native Sheets serial date, preserving the local wall-clock time.
    if not value: return ""
    try:
        dt=datetime.strptime(value,"%d.%m.%Y %H:%M")
        return (dt-datetime(1899,12,30)).total_seconds()/86400
    except (ValueError,TypeError):
        return value

def safe_date_order(value):
    try: return datetime.fromisoformat(value).timestamp()
    except (ValueError,TypeError): return 0

def ratio(a,b): return a/b if b else ""
def average(values): return sum(values)/len(values) if values else ""

@dataclass
class MatchData:
    id: int
    date: str
    role: str
    character: str
    score: int
    my_outcome: str
    dead: Optional[int]
    escaped: Optional[int]
    left: Optional[int]
    known: int
    my_perks_json: str = "[]"
    map_id: str = ""
    @property
    def complete(self):
        return self.known==4 and (self.dead or 0)+(self.escaped or 0)==4

# Stable dashboard layout indices used by Sheets and CSV formatting.
DASH_SECTION_ROW=14
DASH_HEADER_ROW=15
DASH_DATA_START=16
DASH_TOP_PERCENTAGES=((5,1),(5,8),(8,1),(8,8),(9,8))

def build_dashboard(matches, now=None, language="en"):
    now=(now or datetime.now().astimezone()).timestamp()
    def recent(m,days):
        return now-days*86400<=safe_date_order(m.date)<=now
    surv=[m for m in matches if m.role=="survivor"]
    kill=[m for m in matches if m.role=="killer"]
    surv_valid=[m for m in surv if m.my_outcome in ("escaped","dead")]
    kill_valid=[m for m in kill if m.complete]
    se=sum(m.my_outcome=="escaped" for m in surv_valid)
    dead=sum(m.my_outcome=="dead" for m in surv_valid)
    kills=sum(m.dead or 0 for m in kill_valid)
    distribution=[sum(m.dead==k for m in kill_valid) for k in range(5)]
    total=len(matches)
    def line(left,right=()):
        return (list(left)+[""]*6)[:6]+[""]+(list(right)+[""]*6)[:6]
    unknown=total-len(surv)-len(kill)
    rows=[
        line(["Всего матчей",total,"За 7 дней",sum(recent(m,7) for m in matches),"За 30 дней",sum(recent(m,30) for m in matches)],["Без определённой роли",unknown] if unknown else []),
        line(["ВЫЖИВШИЙ"],["УБИЙЦА"]),
        line(["Матчей всего",len(surv)],["Матчей всего",len(kill)]),
        line(["Матчей за 7 дней",sum(recent(m,7) for m in surv)],["Матчей за 7 дней",sum(recent(m,7) for m in kill)]),
        line(["Матчей за 30 дней",sum(recent(m,30) for m in surv)],["Матчей за 30 дней",sum(recent(m,30) for m in kill)]),
        line(["Доля матчей",ratio(len(surv),total)],["Доля матчей",ratio(len(kill),total)]),
        line(["Личные побеги",se],["Убийств (в учтённых матчах)",kills]),
        line(["Личные смерти",dead],["Среднее убийств за матч",average([m.dead for m in kill_valid])]),
        line(["Побеги, %",ratio(se,len(surv_valid))],["Убийства, %",ratio(kills,len(kill_valid)*4)]),
        line(["Личные выходы",sum(m.my_outcome=="left" for m in surv)],["3–4 убийства, %",ratio(distribution[3]+distribution[4],len(kill_valid))]),
        line(["Матчей с известным итогом",f"{len(surv_valid)} / {len(surv)}"],["Матчей с полным итогом",f"{len(kill_valid)} / {len(kill)}"]),
        line(["Средние очки",round(average([m.score for m in surv if m.score>=0])) if any(m.score>=0 for m in surv) else ""],["Средние очки",round(average([m.score for m in kill if m.score>=0])) if any(m.score>=0 for m in kill) else ""]),
        line([],["0K",distribution[0],"1K",distribution[1],"2K",distribution[2]]),
        line([],["3K",distribution[3],"4K",distribution[4]]),
        line(["ПО ПЕРСОНАЖАМ"],["ПО УБИЙЦАМ"]),
        line(["Персонаж","Матчи","Доля","Побеги","Побеги, %","С итогом"],["Убийца","Матчи","Доля","Ср. убийств","Убийства, %","С итогом"])
    ]
    def by_char(group, killer):
        result=collections.defaultdict(list)
        for m in group: result[canonical_character(m.character) or "Не определён"].append(m)
        out=[]
        for char,ms in sorted(result.items(),key=lambda p:(-len(p[1]),p[0].casefold())):
            valid=[m for m in ms if m.complete] if killer else [m for m in ms if m.my_outcome in ("escaped","dead")]
            outcomes=sum((m.dead or 0) if killer else (m.my_outcome=="escaped") for m in valid)
            out.append([character_display_name(char,language),len(ms),ratio(len(ms),len(group)),average([m.dead for m in valid]) if killer else outcomes,ratio(outcomes,len(valid)*(4 if killer else 1)),len(valid)])
        return out
    ls,rs=by_char(surv,False),by_char(kill,True)
    for i in range(max(len(ls),len(rs))):
        rows.append(line(ls[i] if i<len(ls) else [],rs[i] if i<len(rs) else []))
    if not ls and not rs: rows.append(line(["Нет матчей"],["Нет матчей"]))
    rows.append(line(["Проценты: только известные исходы."],["0–4K: только матчи с четырьмя известными исходами."]))
    return rows

def dashboard_percentage(r,c):
    return (r,c) in DASH_TOP_PERCENTAGES or (r>=DASH_DATA_START and c in (2,4,9,11))

@dataclass(frozen=True)
class Encounter:
    date: str
    nick: str
    character: str
    role: str
    relation: str
    my_role: str
    my_character: str
    score: int
    match_id: int
    outcome: str
    status: str
    slot: int
    perks_json: str = "[]"
    identity: str = ""  # Explicit local evidence, never inferred from a character or perk.

    @property
    def named(self):
        return self.status=="player" and bool(self.nick.strip())

    @property
    def display_nick(self):
        if self.named:return self.nick
        return {"anonymous":"Аноним","skip":"Ник не записан",
                "bot":"Ник не записан","legacy_missing":"Ник не сохранён"}.get(self.status,"Ник не записан")

def fill_legacy_participants(match, entries):
    """Render missing historical seats without inventing identities or scores.

    The old tracker stored only named encounters; the match row still records
    our role and sometimes all four survivor outcomes. Anonymous/unreadable
    historical seats cannot be distinguished from deliberately skipped seats.
    """
    if match.role not in ("survivor","killer"):
        return entries  # Don't guess which of five rows belongs to us.
    expected={"survivor":3 if match.role=="survivor" else 4,
              "killer":1 if match.role=="survivor" else 0}
    actual=collections.Counter(e.role for e in entries)
    if any(role not in expected or count>expected[role] for role,count in actual.items()):
        return entries  # Preserve any inconsistent legacy data as-is.
    missing={role:expected[role]-actual[role] for role in expected}
    if not any(missing.values()):return entries

    # The survivor outcome for a missing seat is recoverable only when the
    # recorded totals and all other known survivor results uniquely imply it.
    implied="unknown"
    valid=("dead","escaped","left")
    known_results=[e.outcome for e in entries if e.role=="survivor"]
    if match.role=="survivor":known_results.append(match.my_outcome)
    totals={"dead":match.dead,"escaped":match.escaped,"left":match.left}
    if (missing["survivor"] and match.known==4
            and all(v is not None and v>=0 for v in totals.values())
            and sum(totals.values())==4
            and all(o in valid for o in known_results)):
        seen=collections.Counter(known_results)
        left={k:totals[k]-seen[k] for k in valid}
        if all(v>=0 for v in left.values()) and sum(left.values())==missing["survivor"]:
            same=[k for k,v in left.items() if v==missing["survivor"]]
            if len(same)==1:implied=same[0]

    result=[]
    for role in ("survivor","killer"):
        result.extend(e for e in entries if e.role==role)
        result.extend(Encounter(match.date,"","",role,
                     "ally" if role==match.role else "opponent",match.role,match.character,
                     -1,match.id,implied if role=="survivor" else "unknown","legacy_missing",0)
                     for _ in range(missing[role]))
    return result

def encounter_values(match_id, row, own):
    # Never retain a hidden, skipped or otherwise unapproved nickname.
    nick=row.nickname.strip() if row.status=="player" else ""
    status=row.status if row.status in ("player","anonymous","skip","bot") else "skip"
    return (match_id,row.slot,nick,text_key(nick),row.character,row.role,
            ("ally" if row.role==own.role else "opponent") if own.role!="unknown" else "unknown",
            row.score,row.outcome,status,json.dumps(row.perks,ensure_ascii=False))

ENCOUNTER_INSERT="""INSERT OR IGNORE INTO encounters
(match_id,slot,nickname,nickname_key,character,role,relation,score,outcome,status,perks)
VALUES(?,?,?,?,?,?,?,?,?,?,?)"""


MATCH_COLUMNS="id,played_at,my_role,my_character,my_score,my_outcome,dead_count,escape_count,left_count,outcome_count,my_perks,map_id"

def match_result(rows, own):
    counts=collections.Counter(r.outcome for r in rows if r.role=="survivor")
    known=sum(counts[k] for k in ("dead","escaped","left"))
    return (own.outcome if own.role=="survivor" else "unknown",
            counts["dead"] if known else None,counts["escaped"] if known else None,
            counts["left"] if known else None,known)

def match_values(rows,own,result):
    return (own.role,own.character,own.score,sum(r.status=="anonymous" for r in rows),
            sum(r.status=="bot" for r in rows),sum(r.status=="skip" for r in rows),
            *result,json.dumps(own.perks,ensure_ascii=False),own.slot)

def history_outcome(match):
    if match.role=="survivor":return OUTCOMES.get(match.my_outcome,"Не определён")
    if match.role=="killer":return f"{match.dead}K" if match.complete else "Частичный итог" if match.known else "Не определён"
    return "Не определён"

def history_search_terms(character):
    base=canonical_character(character)
    data=CHARACTERS.get(base,{})
    return (character,character_display_name(base,"en"),character_display_name(base,"ru"),*data.get("aliases",()))




class Store:
    def __init__(self, path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS matches(
              id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, played_at TEXT NOT NULL,
              my_role TEXT NOT NULL, my_character TEXT NOT NULL, my_score INTEGER NOT NULL,
              anonymous_count INTEGER NOT NULL, bot_count INTEGER NOT NULL, skipped_count INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS encounters(
              match_id INTEGER NOT NULL REFERENCES matches(id), slot INTEGER NOT NULL,
              nickname TEXT NOT NULL, nickname_key TEXT NOT NULL, character TEXT NOT NULL,
              role TEXT NOT NULL, relation TEXT NOT NULL, score INTEGER NOT NULL,
              PRIMARY KEY(match_id,slot)
            );
            CREATE TABLE IF NOT EXISTS match_capture_aliases(
              fingerprint TEXT PRIMARY KEY, match_id INTEGER NOT NULL REFERENCES matches(id)
            );
            CREATE TABLE IF NOT EXISTS player_identity_labels(
              match_id INTEGER NOT NULL REFERENCES matches(id), slot INTEGER NOT NULL,
              nickname_key TEXT NOT NULL, label TEXT NOT NULL,
              PRIMARY KEY(match_id,slot)
            );
            CREATE TABLE IF NOT EXISTS player_twitch_candidates(
              nickname_key TEXT NOT NULL, login TEXT NOT NULL, checked_at REAL NOT NULL,
              PRIMARY KEY(nickname_key,login)
            );
            CREATE TABLE IF NOT EXISTS deleted_matches(
              id INTEGER PRIMARY KEY, played_at TEXT NOT NULL
            );
            """)
            # Non-destructive, repeatable migration. Previous results are unknown,
            # never inferred from scores, character choices or death assumptions.
            for table,columns in {
              "matches":{"my_outcome":"TEXT NOT NULL DEFAULT 'unknown'","dead_count":"INTEGER","escape_count":"INTEGER","left_count":"INTEGER","outcome_count":"INTEGER NOT NULL DEFAULT 0","my_perks":"TEXT NOT NULL DEFAULT '[]'","my_slot":"INTEGER NOT NULL DEFAULT 0","manually_edited":"INTEGER NOT NULL DEFAULT 0","map_id":"TEXT NOT NULL DEFAULT ''"},
              "encounters":{"outcome":"TEXT NOT NULL DEFAULT 'unknown'","status":"TEXT NOT NULL DEFAULT 'player'","perks":"TEXT NOT NULL DEFAULT '[]'"}
            }.items():
                present={r[1] for r in db.execute(f"PRAGMA table_info({table})")}
                for name,definition in columns.items():
                    if name not in present: db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

    def encounter_counts(self,names):
        keys={name:text_key(name) for name in names if text_key(name)}
        if not keys:return {}
        values=list(set(keys.values()))
        marks=",".join("?" for _ in values)
        with closing(sqlite3.connect(self.path)) as db:
            counts=dict(db.execute(f"""SELECT e.nickname_key,COUNT(DISTINCT e.match_id)
                FROM encounters e JOIN matches m ON m.id=e.match_id
                WHERE e.status='player' AND e.nickname_key IN ({marks})
                GROUP BY e.nickname_key""",values).fetchall())
            ambiguous={r[0] for r in db.execute(f"""SELECT nickname_key FROM encounters
                WHERE status='player' AND nickname_key IN ({marks})
                GROUP BY nickname_key,match_id HAVING COUNT(*)>1
                UNION SELECT nickname_key FROM player_identity_labels WHERE nickname_key IN ({marks})""",values+values)}
        return {name:None if key in ambiguous else counts.get(key,0) for name,key in keys.items()}

    @staticmethod
    def legacy_alias_fingerprint(db, rows, own, fingerprint):
        if len(rows)!=5 or own.role not in ("killer","survivor") or any(
            not r.character or r.score<0 for r in rows
        ):
            return fingerprint
        if db.execute("SELECT 1 FROM matches WHERE fingerprint=?",(fingerprint,)).fetchone():
            return fingerprint
        # Match only complete historical scoreboards with the same own role and
        # score, and the same multiset of canonical (role, character, score).
        wanted=sorted((r.role,canonical_character(r.character),r.score) for r in rows)
        for mid,old_fp,old_char in db.execute(
            "SELECT id,fingerprint,my_character FROM matches WHERE my_role=? AND my_score=?",
            (own.role,own.score)
        ):
            saved=db.execute("SELECT role,character,score FROM encounters WHERE match_id=?",(mid,)).fetchall()
            if len(saved)!=4:
                continue
            old=sorted([(own.role,canonical_character(old_char),own.score)]+[
                (role,canonical_character(char),score) for role,char,score in saved])
            if old==wanted:
                return old_fp
        return fingerprint

    def add(self, rows, my_nick, timeline_id=None, *, played_at=None,map_id=""):
        rows,own=normalize_submission(rows,my_nick)
        survivors=[r for r in rows if r.role=="survivor"]
        result_data=match_result(rows,own)
        known=result_data[-1]
        fingerprint=signature(rows)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            alias=db.execute("SELECT m.fingerprint FROM match_capture_aliases a JOIN matches m ON m.id=a.match_id WHERE a.fingerprint=?",(fingerprint,)).fetchone()
            if alias:fingerprint=alias[0]
            else:fingerprint=self.legacy_alias_fingerprint(db,rows,own,fingerprint)
            next_id=db.execute("SELECT MAX(value)+1 FROM (SELECT COALESCE(MAX(id),0) AS value FROM matches UNION ALL SELECT COALESCE(MAX(id),0) FROM deleted_matches)").fetchone()[0]
            result=db.execute("""INSERT OR IGNORE INTO matches(id,fingerprint,played_at,my_role,my_character,my_score,anonymous_count,bot_count,skipped_count,my_outcome,dead_count,escape_count,left_count,outcome_count,my_perks,my_slot,map_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(next_id,fingerprint,played_at or datetime.now().astimezone().isoformat(timespec="seconds"),*match_values(rows,own,result_data),canonical_map_id(map_id)))
            if not result.rowcount:
                mid,old_known,old_role,old_my_perks,edited=db.execute("SELECT id,outcome_count,my_role,my_perks,manually_edited FROM matches WHERE fingerprint=?",(fingerprint,)).fetchone()
                if timeline_id:
                    from dbd_tracker.timeline import TimelineStore
                    TimelineStore.link(db,timeline_id,mid,rows)
                if edited:return False
                if canonical_map_id(map_id):db.execute("UPDATE matches SET map_id=? WHERE id=? AND map_id=''",(map_id,mid))
                if known and known>=old_known:
                    db.execute("UPDATE matches SET my_outcome=CASE WHEN ?='unknown' THEN my_outcome ELSE ? END,dead_count=?,escape_count=?,left_count=?,outcome_count=? WHERE id=?",(result_data[0],result_data[0],*result_data[1:],mid))
                    for r in survivors:
                        if r.outcome!="unknown" and r.status=="player":
                            key=text_key(r.nickname)
                            if sum(text_key(x.nickname)==key and x.character==r.character for x in survivors if x.status=="player")!=1:continue
                            seats=db.execute("SELECT slot FROM encounters WHERE match_id=? AND nickname_key=? AND character=? AND status='player'",(mid,key,r.character)).fetchall()
                            if len(seats)==1:
                                db.execute("UPDATE encounters SET outcome=? WHERE match_id=? AND slot=?",(r.outcome,mid,seats[0][0]))
                # Recapturing a legacy scoreboard can fill its missing seats.
                # Require the same own role and compatible saved seat identities.
                # Preserve previous corrected visible nicknames.
                if old_role==own.role and own.role in ("survivor","killer"):
                    incoming={r.slot:r for r in rows if r.status!="self"}
                    existing=db.execute("SELECT slot,character,role,score,status FROM encounters WHERE match_id=?",(mid,)).fetchall()
                    def compatible(saved):
                        slot,char,role,score,status=saved
                        r=incoming.get(slot)
                        return (r is not None and r.role==role
                                and (not char or not r.character or same_character(char,r.character))
                                and (score<0 or r.score<0 or score==r.score))
                    if len(incoming)==4 and all(compatible(e) for e in existing):
                        db.execute("UPDATE matches SET my_perks=? WHERE id=?",(json.dumps(merge_perks(old_my_perks,own.perks,own.role),ensure_ascii=False),mid))
                        for r in incoming.values():
                            db.execute(ENCOUNTER_INSERT,encounter_values(mid,r,own))
                            saved=db.execute("SELECT perks FROM encounters WHERE match_id=? AND slot=?",(mid,r.slot)).fetchone()[0]
                            db.execute("UPDATE encounters SET perks=? WHERE match_id=? AND slot=?", (json.dumps(merge_perks(saved,r.perks,r.role),ensure_ascii=False),mid,r.slot))
                            if r.status=="player":
                                db.execute("""UPDATE encounters SET nickname=?,nickname_key=?,status='player',
                                    character=CASE WHEN character='' THEN ? ELSE character END,
                                    score=CASE WHEN score<0 THEN ? ELSE score END
                                    WHERE match_id=? AND slot=? AND status<>'player'""",
                                    (r.nickname,text_key(r.nickname),r.character,r.score,mid,r.slot))
                            if r.outcome!="unknown" and known>=old_known:
                                db.execute("UPDATE encounters SET outcome=? WHERE match_id=? AND slot=?",(r.outcome,mid,r.slot))
                return False
            mid=result.lastrowid
            # A named encounter and an occupied seat are different concepts.
            # All other participants belong in match history, even if their
            # nick is hidden, skipped or unreadable. Only named players aggregate.
            db.executemany(ENCOUNTER_INSERT,[encounter_values(mid,r,own) for r in rows if r.status!="self"])
            if timeline_id:
                from dbd_tracker.timeline import TimelineStore
                TimelineStore.link(db,timeline_id,mid,rows)
            return True

    def fill_detected_map(self,fingerprint,map_id):
        """Backfill a verified map only for the exact unedited saved match."""
        if not canonical_map_id(map_id):return False,False
        with closing(sqlite3.connect(self.path,timeout=.2)) as db, db:
            row=db.execute("SELECT id,map_id,manually_edited FROM matches WHERE fingerprint=?",(fingerprint,)).fetchone()
            if row is None:
                row=db.execute("""SELECT id,map_id,manually_edited FROM matches
                    WHERE id=(SELECT match_id FROM match_capture_aliases WHERE fingerprint=?)""",(fingerprint,)).fetchone()
            if row is None:return False,False
            if row[1] or row[2]:return True,False
            updated=db.execute("UPDATE matches SET map_id=? WHERE id=? AND map_id='' AND manually_edited=0",(map_id,row[0])).rowcount
            return True,bool(updated)

    def list_matches(self, role="", query=""):
        """Return list metadata without calculating the entire statistics report."""
        q=text_key(query)
        with closing(sqlite3.connect(self.path)) as db, db:
            matches=[MatchData(*r) for r in db.execute(f"SELECT {MATCH_COLUMNS} FROM matches ORDER BY id DESC")]
            matches.sort(key=lambda m:(safe_date_order(m.date),m.id),reverse=True)
            if role:matches=[m for m in matches if m.role==role]
            if not q:return matches
            terms=collections.defaultdict(list)
            for mid,nick,char in db.execute("SELECT match_id,nickname,character FROM encounters"):
                terms[mid].extend([nick,*history_search_terms(char)])
        return [m for m in matches if any(q in text_key(str(v)) for v in (str(m.id),local_datetime(m.date),*history_search_terms(m.character),map_label(m.map_id,"ru"),map_label(m.map_id,"en"),*terms[m.id]))]

    def matchup_history(self):
        """Consistent snapshot of survivor matches and opposing killer seats, without nicknames."""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN")
            matches=[MatchData(*r) for r in db.execute(f"SELECT {MATCH_COLUMNS} FROM matches WHERE my_role='survivor' ORDER BY id DESC")]
            seats=[]
            for mid,character in db.execute("""SELECT e.match_id,e.character FROM encounters e
                JOIN matches m ON m.id=e.match_id WHERE m.my_role='survivor' AND e.role='killer'"""):
                base=canonical_character(character)
                seats.append((mid,base if CHARACTERS.get(base,{}).get("role")=="killer" else ""))
        return matches,seats

    def player_history(self):
        """One consistent read snapshot containing only named encounters."""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN")
            entries=[Encounter(*r) for r in db.execute("""SELECT m.played_at,e.nickname,e.character,e.role,e.relation,m.my_role,m.my_character,e.score,m.id,e.outcome,e.status,e.slot,e.perks,COALESCE(i.label,'')
                FROM encounters e JOIN matches m ON m.id=e.match_id
                LEFT JOIN player_identity_labels i ON i.match_id=e.match_id AND i.slot=e.slot AND i.nickname_key=e.nickname_key
                WHERE e.status='player' AND trim(e.nickname)<>'' ORDER BY m.id DESC,e.slot""")]
            matches={m.id:m for m in (MatchData(*r) for r in db.execute(f"SELECT {MATCH_COLUMNS} FROM matches"))}
        return entries,matches

    def set_player_identity(self, match_id, slot, nickname, label):
        """Assign an explicit local label to one encounter; no account ID guessing."""
        label=" ".join(label.split())[:80]
        key=text_key(nickname)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM encounters WHERE match_id=? AND slot=? AND nickname_key=? AND status='player'",(match_id,slot,key)).fetchone():
                raise ValueError("Встреча больше не существует.")
            if label:
                others=db.execute("SELECT label FROM player_identity_labels WHERE match_id=? AND nickname_key=? AND slot<>?",(match_id,key,slot))
                if any(text_key(x[0])==text_key(label) for x in others):
                    raise ValueError("Два участника одного матча не могут быть одним игроком.")
                db.execute("INSERT OR REPLACE INTO player_identity_labels VALUES(?,?,?,?)",(match_id,slot,key,label))
            else:
                db.execute("DELETE FROM player_identity_labels WHERE match_id=? AND slot=?",(match_id,slot))

    def remember_twitch(self, values):
        """Keep only positive nickname candidates for actually recorded players."""
        from dbd_tracker.twitch_api import LOGIN,candidates
        with closing(sqlite3.connect(self.path)) as db,db:
            for name,(login,checked) in values.items():
                if not LOGIN.fullmatch(login) or login not in candidates(name):continue
                key=text_key(name)
                db.execute("""INSERT INTO player_twitch_candidates(nickname_key,login,checked_at)
                    SELECT ?,?,? WHERE EXISTS(SELECT 1 FROM encounters WHERE nickname_key=? AND status='player')
                    ON CONFLICT(nickname_key,login) DO UPDATE SET checked_at=MAX(checked_at,excluded.checked_at)""",
                    (key,login,checked,key))

    def player_twitch(self, nickname):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT login,checked_at FROM player_twitch_candidates WHERE nickname_key=? ORDER BY checked_at DESC,login",(text_key(nickname),)).fetchall()

    @staticmethod
    def _prune_player_metadata(db):
        db.execute("""DELETE FROM player_identity_labels WHERE NOT EXISTS(
            SELECT 1 FROM encounters e WHERE e.match_id=player_identity_labels.match_id
            AND e.slot=player_identity_labels.slot AND e.nickname_key=player_identity_labels.nickname_key
            AND e.status='player')""")
        db.execute("""DELETE FROM player_twitch_candidates WHERE NOT EXISTS(
            SELECT 1 FROM encounters e WHERE e.nickname_key=player_twitch_candidates.nickname_key AND e.status='player')""")

    def perk_observations(self):
        """Read all participant builds in a single snapshot, including anonymous seats."""
        from dbd_tracker.perk_analysis import Observation
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN")
            matches=[MatchData(*r) for r in db.execute(f"SELECT {MATCH_COLUMNS} FROM matches")]
            history=collections.defaultdict(list)
            for r in db.execute("""SELECT m.played_at,e.nickname,e.character,e.role,e.relation,m.my_role,m.my_character,e.score,m.id,e.outcome,e.status,e.slot,e.perks
                FROM encounters e JOIN matches m ON m.id=e.match_id ORDER BY m.id,e.slot"""):
                e=Encounter(*r);history[e.match_id].append(e)
        result=[]
        for m in matches:
            killer_result=(m.dead or 0)/4 if m.complete else None
            def outcome(role,value):
                if role=="survivor":
                    return 1.0 if value=="escaped" else 0.0 if value=="dead" else None
                return killer_result if role=="killer" else None
            def outcome_label(role,value):
                return ("partial" if m.known and not m.complete else "unknown") if role=="killer" else value
            result.append(Observation(m.id,m.date,m.role,"self",decode_perks(m.my_perks_json,m.role),
                                      outcome(m.role,m.my_outcome),canonical_character(m.character),m.score,outcome_label(m.role,m.my_outcome)))
            for e in fill_legacy_participants(m,history[m.id]):
                result.append(Observation(m.id,e.date,e.role,e.relation,decode_perks(e.perks_json,e.role),
                                          outcome(e.role,e.outcome),canonical_character(e.character),e.score,outcome_label(e.role,e.outcome)))
        return result

    @staticmethod
    def _load_match(db, match_id, my_nick):
        item=db.execute(f"SELECT {MATCH_COLUMNS},my_slot FROM matches WHERE id=?",(match_id,)).fetchone()
        if item is None:raise ValueError("Матч не найден.")
        m=MatchData(*item[:-1]); own_slot=item[-1]
        entries=[Encounter(*r) for r in db.execute("""SELECT m.played_at,e.nickname,e.character,e.role,e.relation,m.my_role,m.my_character,e.score,m.id,e.outcome,e.status,e.slot,e.perks
             FROM encounters e JOIN matches m ON m.id=e.match_id WHERE m.id=? ORDER BY e.slot""",(match_id,))]
        occupied={e.slot:e for e in entries}
        if any(slot not in range(1,6) or e.role!=("killer" if slot==5 else "survivor") for slot,e in occupied.items()):
            raise ValueError("Не удалось безопасно открыть старые строки матча.")
        if m.role in ("survivor","killer"):
            choices=[i for i in (range(1,5) if m.role=="survivor" else (5,)) if i not in occupied]
            if not choices:raise ValueError("Не удалось безопасно открыть старые строки матча.")
            if own_slot not in choices:own_slot=choices[0]
        else:own_slot=0
        legacy=fill_legacy_participants(m,entries)
        implied=next((e.outcome for e in legacy if e.slot==0 and e.role=="survivor"),"unknown")
        rows=[]
        for slot in range(1,6):
            role="killer" if slot==5 else "survivor"
            if slot==own_slot:
                rows.append(Row(slot,m.character,my_nick,role,m.score,"self",1.,False,outcome=m.my_outcome,perks=normalize_perks(decode_perks(m.my_perks_json,role),role)))
            elif slot in occupied:
                e=occupied[slot]
                status=e.status if e.status in ("player","anonymous","skip") else "skip"
                rows.append(Row(slot,e.character,e.nick if e.named else "",role,e.score,status,1.,False,outcome=e.outcome,perks=normalize_perks(decode_perks(e.perks_json,role),role)))
            else:
                rows.append(Row(slot,"","",role,-1,"skip",0.,False,outcome=implied if role=="survivor" else "unknown"))
        return m,rows

    def load_match(self, match_id, my_nick):
        with closing(sqlite3.connect(self.path)) as db, db:
            return self._load_match(db, match_id, my_nick)

    def edit_match(self, match_id, rows, my_nick, *, map_id=None):
        # The stored seat marked "self" is authoritative in history editing,
        # even if the configured nickname has changed since that match.
        if sorted(r.slot for r in rows)!=[1,2,3,4,5] or any(r.role!=("killer" if r.slot==5 else "survivor") for r in rows):
            raise ValueError("Ожидается пять участников матча.")
        if sum(r.status=="self" for r in rows)>1:raise ValueError("Выбери только одну собственную строку.")
        rows,own=normalize_submission(sorted(rows,key=lambda r:r.slot),"")
        result=match_result(rows,own)
        fingerprint=signature(rows)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            old,old_rows=self._load_match(db,match_id,my_nick)
            # Preserve old aggregate results if a legacy seat had no individual
            # outcome and only another field was edited.
            if old.role==own.role and all(a.outcome==b.outcome for a,b in zip(old_rows,rows)):
                result=(result[0],old.dead,old.escaped,old.left,old.known)
            other=db.execute("""SELECT id FROM matches WHERE fingerprint=? AND id<>?
                              UNION SELECT match_id FROM match_capture_aliases WHERE fingerprint=? AND match_id<>?""",(fingerprint,match_id,fingerprint,match_id)).fetchone()
            if other:raise ValueError("Изменения совпадают с другим сохранённым матчем.")
            db.execute("INSERT OR IGNORE INTO match_capture_aliases(fingerprint,match_id) VALUES(?,?)",(fingerprint,match_id))
            db.execute("""UPDATE matches SET my_role=?,my_character=?,my_score=?,anonymous_count=?,bot_count=?,skipped_count=?,
                         my_outcome=?,dead_count=?,escape_count=?,left_count=?,outcome_count=?,my_perks=?,my_slot=?,map_id=?,manually_edited=1 WHERE id=?""",
                       (*match_values(rows,own,result),old.map_id if map_id is None else canonical_map_id(map_id),match_id))
            db.execute("DELETE FROM encounters WHERE match_id=?",(match_id,))
            db.executemany(ENCOUNTER_INSERT,[encounter_values(match_id,r,own) for r in rows if r.status!="self"])
            self._prune_player_metadata(db)

    def delete_match(self, match_id):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            played=db.execute("SELECT played_at FROM matches WHERE id=?",(match_id,)).fetchone()
            if played is None:raise ValueError("Матч не найден.")
            # Only minimal identity evidence is retained: never reuse IDs or
            # mistake an explicitly deleted row for an unknown remote record.
            db.execute("INSERT INTO deleted_matches(id,played_at) VALUES(?,?)",(match_id,played[0]))
            db.execute("DELETE FROM match_capture_aliases WHERE match_id=?",(match_id,))
            db.execute("DELETE FROM encounters WHERE match_id=?",(match_id,))
            self._prune_player_metadata(db)
            db.execute("DELETE FROM matches WHERE id=?",(match_id,))

    def deleted_match_dates(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            return {str(i):local_datetime(date) for i,date in db.execute("SELECT id,played_at FROM deleted_matches")}

    def tables(self, language="en"):
        with closing(sqlite3.connect(self.path)) as db, db:
            history=[Encounter(*r) for r in db.execute("""SELECT m.played_at,e.nickname,e.character,e.role,e.relation,m.my_role,m.my_character,e.score,m.id,e.outcome,e.status,e.slot,e.perks
             FROM encounters e JOIN matches m ON m.id=e.match_id ORDER BY m.id DESC,e.slot""")]
            matches=[MatchData(*r) for r in db.execute("""SELECT id,played_at,my_role,my_character,my_score,my_outcome,dead_count,escape_count,left_count,outcome_count,my_perks,map_id FROM matches ORDER BY id DESC""")]
        groups={}
        by_match=collections.defaultdict(list)
        for e in history:
            by_match[e.match_id].append(e)
            if not e.named:continue
            key=text_key(e.nick)
            g=groups.setdefault(key,[e.nick,set(),set(),e.date,e.date])
            g[1].add(e.match_id)
            if e.relation in ("ally","opponent"):g[2].add(e.relation)
            if safe_date_order(e.date)<safe_date_order(g[3]):g[3]=e.date
            if safe_date_order(e.date)>safe_date_order(g[4]):g[4]=e.date
        players=[[g[0],len(g[1]),", ".join(RELATIONS[x] for x in ("ally","opponent") if x in g[2]) or "Не определено",local_datetime(g[3]),local_datetime(g[4])] for g in groups.values()]
        players.sort(key=lambda p:(-p[1],p[0].casefold()))
        match_rows=[];encounter_rows=[];perk_observations=[]
        for m in matches:
            entries=fill_legacy_participants(m,by_match[m.id])
            named=sum(e.named for e in entries)
            outcome=OUTCOMES.get(m.my_outcome,"Не определён") if m.role=="survivor" else (f"{m.dead}K" if m.role=="killer" and m.complete else "Частичный итог" if m.known else "Не определён")
            nickname_coverage=f"{named}/4" if m.role in ("survivor","killer") and len(entries)==4 else ""
            own_perks=decode_perks(m.my_perks_json,m.role)
            killer_result=(m.dead/4 if m.complete else None)
            own_result=(1 if m.my_outcome=="escaped" else 0 if m.my_outcome=="dead" else None) if m.role=="survivor" else killer_result
            perk_observations.append((m.role,"self",own_perks,m.date,own_result))
            match_rows.append([m.id,local_datetime(m.date),ROLES.get(m.role,"Не определена"),character_display_name(m.character,language),m.score if m.score>=0 else "",outcome,m.dead if m.known else "",m.escaped if m.known else "",f"{m.known}/4" if m.known else "",nickname_coverage,*perk_display(own_perks)])
            for e in entries:
                perks=decode_perks(e.perks_json,e.role)
                result=(1 if e.outcome=="escaped" else 0 if e.outcome=="dead" else None) if e.role=="survivor" else killer_result
                perk_observations.append((e.role,e.relation,perks,e.date,result))
                encounter_rows.append([local_datetime(e.date),e.display_nick,character_display_name(e.character,language),ROLES.get(e.role,"Не определена"),RELATIONS.get(e.relation,"Не определено"),ROLES.get(e.my_role,"Не определена"),character_display_name(e.my_character,language),e.score if e.score>=0 else "",e.match_id,OUTCOMES.get(e.outcome,"Не определён") if e.role=="survivor" else "",*perk_display(perks)])
        match_header=["Матч","Дата","Моя роль","Мой персонаж","Мои очки","Мой итог","Погибло","Сбежало","Исходы выживших","Ники других игроков","Мой перк 1","Мой перк 2","Мой перк 3","Мой перк 4","Перки прочитаны"]
        role_tables={name:[match_header.copy()]+[row for row in match_rows if row[2]==ROLES[role]] for name,role in ROLE_MATCH_TABS.items()}
        tables = {
            "Моя статистика":build_dashboard(matches,language=language),
            "Игроки":[["Ник","Матчей","Отношение","Первая встреча","Последняя встреча"]]+players,
            "Встречи":[["Дата","Ник","Персонаж","Роль игрока","Отношение","Моя роль","Мой персонаж","Очки","Матч","Исход игрока","Перк 1","Перк 2","Перк 3","Перк 4","Перки прочитаны"]]+encounter_rows,
            "Матчи":[match_header]+match_rows,
            **role_tables,
            "Мои перки":perk_stats(perk_observations,True),
            "Перки":perk_stats(perk_observations,False),
            "Билды":build_stats(perk_observations)
        }

        # Translate only output cells, after aggregating canonical identities.
        if language == "ru":
            columns = {"Встречи":range(10,14), "Матчи":range(10,14),
                       **{name:range(10,14) for name in ROLE_MATCH_TABS},
                       "Мои перки":(2,), "Перки":(2,), "Билды":range(2,6)}
            # Role-specific match tabs share row objects with the master tab.
            # Localizing a name twice is idempotent.
            for name, indexes in columns.items():
                for row in tables[name][1:]:
                    for i in indexes:
                        row[i] = perk_display_name(row[i], language)
        return tables

    def export(self, directory, language="en"):
        directory=Path(directory)
        directory.mkdir(parents=True,exist_ok=True)
        for name,rows in self.tables(language).items():
            p=directory/(name+".csv")
            tmp=p.with_suffix(".tmp")
            with tmp.open("w",encoding="utf-8-sig",newline="") as f:
                def csv_value(v,r,c):
                    if isinstance(v,(int,float)) and ((name=="Моя статистика" and dashboard_percentage(r,c)) or (name in ("Мои перки","Перки") and r>0 and c in (7,8,9,11)) or (name=="Билды" and r>0 and c in (8,10))):
                        v=f"{v:.1%}"
                    elif isinstance(v,float): v=round(v,2)
                    # Never execute an arbitrary nickname as a spreadsheet formula.
                    return "'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v
                csv.writer(f,delimiter=";").writerows([[csv_value(v,r,c) for c,v in enumerate(row)] for r,row in enumerate(rows)])
            os.replace(tmp,p)

def sheet_tab_name(name):
    return name if name in ("Моя статистика","Мои перки") else "DBD_"+name

def sheet_cell_value(value):
    # Native values, never USER_ENTERED or formulas from arbitrary nicknames.
    if value == "" or value is None:return {}
    if isinstance(value,bool):return {"userEnteredValue":{"boolValue":value}}
    if isinstance(value,(int,float)):return {"userEnteredValue":{"numberValue":value}}
    return {"userEnteredValue":{"stringValue":str(value)}}

# One semantic palette across the dashboard, player history and match history.
def rgb(r,g,b):
    return {"red":r,"green":g,"blue":b}

WHITE=rgb(1,1,1)
INK=rgb(.13,.17,.22)
NAVY=rgb(.13,.23,.33)
SURVIVOR=rgb(.12,.32,.55)
KILLER=rgb(.35,.20,.50)
FRIEND=rgb(.12,.36,.23)
ENEMY=rgb(.61,.16,.19)
AMBER=rgb(.45,.30,.07)
MUTED=rgb(.32,.37,.43)
SURVIVOR_LIGHT=rgb(.88,.94,.99)
KILLER_LIGHT=rgb(.94,.90,.98)
FRIEND_LIGHT=rgb(.87,.96,.89)
ENEMY_LIGHT=rgb(.99,.88,.87)
AMBER_LIGHT=rgb(.99,.94,.82)
MUTED_LIGHT=rgb(.92,.94,.96)
STRIPE=rgb(.95,.97,.99)
SEPARATOR=rgb(.74,.79,.86)

TAB_COLORS={"Моя статистика":NAVY,"Игроки":FRIEND,"Встречи":SURVIVOR,"Матчи":MUTED,"Мои перки":KILLER,"Перки":SURVIVOR,"Билды":NAVY,
            "Матчи (выживший)":SURVIVOR,"Матчи (убийца)":KILLER}

def encounter_blocks(rows):
    """Consecutive ranges based on match ID, even when some IDs were skipped."""
    if len(rows)<=1:return []
    blocks=[]
    start=1
    for i in range(2,len(rows)):
        if rows[i][8]!=rows[start][8]:
            blocks.append((start,i))
            start=i
    blocks.append((start,len(rows)))
    return blocks

def semantic_rules(name, sheet_id, nrows):
    """Text-based rules stay correct when records are sorted or filtered."""
    roles=[("Выживший",SURVIVOR,SURVIVOR_LIGHT),("Убийца",KILLER,KILLER_LIGHT),("Не определена",MUTED,MUTED_LIGHT)]
    relations=[("Друг",FRIEND,FRIEND_LIGHT),("Враг",ENEMY,ENEMY_LIGHT),
               ("Друг, Враг",AMBER,AMBER_LIGHT),("Не определено",MUTED,MUTED_LIGHT)]
    outcomes=[("Побег",FRIEND,FRIEND_LIGHT),("Погиб",ENEMY,ENEMY_LIGHT),
              ("Выход",AMBER,AMBER_LIGHT),("Не определён",MUTED,MUTED_LIGHT),
              ("Частичный итог",MUTED,MUTED_LIGHT)]
    killer_outcomes=[(f"{k}K",*( (ENEMY,ENEMY_LIGHT) if k<2 else (AMBER,AMBER_LIGHT) if k==2 else (FRIEND,FRIEND_LIGHT))) for k in range(5)]
    columns={
        "Игроки":[([2],relations)],
        "Встречи":[([3,5],roles),([4],relations),([9],outcomes[:4]),([1],[(v,MUTED,MUTED_LIGHT) for v in ("Аноним","Ник не записан","Ник не сохранён")])],
        "Матчи":[([2],roles),([5],outcomes+killer_outcomes),([9],[(f"{k}/4",*( (MUTED,MUTED_LIGHT) if k==0 else (AMBER,AMBER_LIGHT) if k<4 else (FRIEND,FRIEND_LIGHT))) for k in range(5)])],
        "Мои перки":[([0],roles)],"Перки":[([0],roles),([1],relations)],"Билды":[([0],roles),([1],relations)]
    }.get(name,[])
    if name in ("Встречи","Матчи"):
        columns=columns+[([10,11,12,13],[(v,MUTED,MUTED_LIGHT) for v in (PERK_UNKNOWN,PERK_UNRECORDED,PERK_EMPTY)]),
                     ([14],[(f"{k}/4",*((MUTED,MUTED_LIGHT) if k==0 else (AMBER,AMBER_LIGHT) if k<4 else (FRIEND,FRIEND_LIGHT))) for k in range(5)])]
    rules=[]
    for cols,styles in columns:
        for text,fg,bg in styles:
            rules.append({
                "ranges":[{"sheetId":sheet_id,"startRowIndex":1,"endRowIndex":nrows,
                           "startColumnIndex":c,"endColumnIndex":c+1} for c in cols],
                "booleanRule":{"condition":{"type":"TEXT_EQ","values":[{"userEnteredValue":text}]},
                               "format":{"backgroundColor":bg,"textFormat":{"foregroundColor":fg,"bold":True}}}
            })
    return rules

def rule_signature(rule):
    # Compare only our exact text/color/column combinations, ignoring the
    # changing grid size and Google's optional ColorStyle representation.
    boolean=rule.get("booleanRule",{})
    cond=boolean.get("condition",{})
    if cond.get("type")!="TEXT_EQ":return None
    values=cond.get("values",[])
    if len(values)!=1:return None
    fmt=boolean.get("format",{})
    tf=fmt.get("textFormat",{})
    if not tf.get("bold"):return None
    def color(obj,key):
        c=obj.get(key+"Style",{}).get("rgbColor",obj.get(key,{}))
        if not c:return None
        return tuple(round(c.get(k,0),2) for k in ("red","green","blue"))
    bg,fg=color(fmt,"backgroundColor"),color(tf,"foregroundColor")
    if bg is None or fg is None:return None
    rng=tuple(sorted((r.get("startRowIndex",0),r.get("startColumnIndex",0),r.get("endColumnIndex",-1) if r.get("endColumnIndex") is not None else -1) for r in rule.get("ranges",[])))
    return (values[0].get("userEnteredValue"),rng,bg,fg)

def format_requests(name, sheet_id, rows, nrows, target_cols, existing_rules=()):
    # Match views use the identical schema, date format and result rules.
    name = "Матчи" if name in ROLE_MATCH_TABS else name
    count=len(rows);cols=max(map(len,rows))
    req=[]
    def grid(r0,r1,c0,c1):
        return {"sheetId":sheet_id,"startRowIndex":r0,"endRowIndex":r1,"startColumnIndex":c0,"endColumnIndex":c1}
    def fmt(r0,r1,c0,c1,style,fields="userEnteredFormat"):
        if r1>r0 and c1>c0:
            req.append({"repeatCell":{"range":grid(r0,r1,c0,c1),"cell":{"userEnteredFormat":style},"fields":fields}})
    def width(c,w):
        req.append({"updateDimensionProperties":{"range":{"sheetId":sheet_id,"dimension":"COLUMNS","startIndex":c,"endIndex":c+1},"properties":{"pixelSize":w},"fields":"pixelSize"}})
    def heights(r0,r1,h):
        if r1>r0:
            req.append({"updateDimensionProperties":{"range":{"sheetId":sheet_id,"dimension":"ROWS","startIndex":r0,"endIndex":r1},"properties":{"pixelSize":h},"fields":"pixelSize"}})
    def height(r,h):heights(r,r+1,h)
    def border_top(r,c0,c1,color=SEPARATOR):
        req.append({"updateBorders":{"range":grid(r,r+1,c0,c1),"top":{"style":"SOLID","colorStyle":{"rgbColor":color}}}})
    def fill(r0,r1,c0,c1,color):
        fmt(r0,r1,c0,c1,{"backgroundColor":color},"userEnteredFormat.backgroundColor")
    def align(r0,r1,c0,c1,alignment):
        fmt(r0,r1,c0,c1,{"horizontalAlignment":alignment},"userEnteredFormat.horizontalAlignment")
    def bold(r0,r1,c0,c1):
        fmt(r0,r1,c0,c1,{"textFormat":{"bold":True}},"userEnteredFormat.textFormat.bold")
    def number(r0,r1,c0,c1,typ,pattern):
        fmt(r0,r1,c0,c1,{"numberFormat":{"type":typ,"pattern":pattern}},"userEnteredFormat.numberFormat")
    base={"backgroundColor":WHITE,"textFormat":{"fontFamily":"Arial","fontSize":10,"foregroundColor":INK},
          "verticalAlignment":"MIDDLE","wrapStrategy":"CLIP"}
    def band(bg,fg=WHITE,size=11):
        return {"backgroundColor":bg,"textFormat":{"fontFamily":"Arial","fontSize":size,"bold":True,"foregroundColor":fg},
                "verticalAlignment":"MIDDLE","wrapStrategy":"WRAP"}
    # Clear old borders/fills and obsolete formatted rows, then rebuild. Only
    # tracker-owned columns on tracker-owned tabs are touched.
    fmt(0,nrows,0,target_cols,base)
    heights(0,nrows,24)
    if name=="Моя статистика":
        for c,w in enumerate([250,92,105,95,115,93,24,250,92,105,100,115,93]):width(c,w)
        # Top totals and per-role sections.
        fmt(0,1,0,13,band(NAVY,size=12));height(0,36)
        for c in (1,3,5,8):align(0,1,c,c+1,"CENTER")
        fmt(1,2,0,6,band(SURVIVOR,size=12));fmt(1,2,7,13,band(KILLER,size=12));height(1,32)
        for r in range(2,DASH_SECTION_ROW):
            if r%2==0:
                fill(r,r+1,0,6,STRIPE);fill(r,r+1,7,13,STRIPE)
        # Period counters are adjacent; emphasize all-time, rolling 7 & 30 days.
        for start,light,fg in ((0,SURVIVOR_LIGHT,SURVIVOR),(7,KILLER_LIGHT,KILLER)):
            fmt(2,5,start,start+2,band(light,fg,11))
            align(2,DASH_SECTION_ROW,start+1,start+6,"CENTER")
            fmt(8,9,start,start+2,band(light,fg,12))
            align(8,9,start+1,start+2,"CENTER")
            border_top(5,start,start+6);border_top(10,start,start+6)
        for r in (2,3,4,8):height(r,28)
        for r,c in DASH_TOP_PERCENTAGES:
            number(r,r+1,c,c+1,"PERCENT","0.0%")
        number(7,8,8,9,"NUMBER","0.00")
        for c in (1,8):number(11,12,c,c+1,"NUMBER","#,##0")
        # Kill-count distribution: muted result colors, not an overall win label.
        for r,c,fg,bg in [(12,7,ENEMY,ENEMY_LIGHT),(12,9,ENEMY,ENEMY_LIGHT),
                          (12,11,AMBER,AMBER_LIGHT),(13,7,FRIEND,FRIEND_LIGHT),
                          (13,9,FRIEND,FRIEND_LIGHT)]:
            fmt(r,r+1,c,c+2,band(bg,fg,10));align(r,r+1,c+1,c+2,"CENTER")
        fmt(DASH_SECTION_ROW,DASH_SECTION_ROW+1,0,6,band(SURVIVOR))
        fmt(DASH_SECTION_ROW,DASH_SECTION_ROW+1,7,13,band(KILLER))
        height(DASH_SECTION_ROW,30)
        fmt(DASH_HEADER_ROW,DASH_DATA_START,0,6,band(SURVIVOR_LIGHT,SURVIVOR,10))
        fmt(DASH_HEADER_ROW,DASH_DATA_START,7,13,band(KILLER_LIGHT,KILLER,10))
        height(DASH_HEADER_ROW,34)
        end=count-1
        for r in range(DASH_DATA_START,end,2):
            fill(r,r+1,0,6,STRIPE);fill(r,r+1,7,13,STRIPE)
        for c in (1,2,3,4,5,8,9,10,11,12):
            align(DASH_DATA_START,end,c,c+1,"CENTER")
        for c in (2,4,9,11):number(DASH_DATA_START,end,c,c+1,"PERCENT","0.0%")
        number(DASH_DATA_START,end,10,11,"NUMBER","0.00")
        for c,light in ((4,SURVIVOR_LIGHT),(11,KILLER_LIGHT)):
            # Character lists are contiguous and independently sized.
            active_end=DASH_DATA_START+sum(isinstance(rows[r][c-3],int) for r in range(DASH_DATA_START,end))
            bold(DASH_DATA_START,active_end,c,c+1)
            fill(DASH_DATA_START,active_end,c,c+1,light)
        fmt(end,count,0,13,{"textFormat":{"fontFamily":"Arial","fontSize":9,"italic":True,"foregroundColor":MUTED},
                             "wrapStrategy":"WRAP","verticalAlignment":"MIDDLE"});height(end,52)
    else:
        widths={
            "Игроки":[230,100,155,168,168],
            "Встречи":[168,215,205,120,142,125,205,100,84,140,180,180,180,180,125],
            "Матчи":[84,168,125,220,110,150,105,105,155,155,180,180,180,180,125],
            "Мои перки":[120,105,240,110,115,105,110,120,95,95,120,130],
            "Перки":[120,105,240,110,115,105,110,120,95,95,120,130],
            "Билды":[120,105,200,200,200,200,120,110,115,120,130]
        }[name]
        perk_columns={"Встречи":range(10,14),"Матчи":range(10,14),
                      "Мои перки":(2,),"Перки":(2,),"Билды":range(2,6)}.get(name,())
        for c in perk_columns:
            widths[c]=max(widths[c],240)
        for c,w in enumerate(widths):width(c,w)
        # Combined names can span more than one line. Keep the actual cell
        # value intact and make long labels readable without horizontal overflow.
        for c in perk_columns:
            fmt(1,count,c,c+1,{"wrapStrategy":"WRAP"},"userEnteredFormat.wrapStrategy")
        if perk_columns:
            for r,row in enumerate(rows[1:],1):
                longest=max(len(str(row[c])) for c in perk_columns)
                if longest>32:height(r,54 if longest>60 else 42)
        fmt(0,1,0,cols,band(NAVY));height(0,34)
        if name=="Встречи":
            for group,(start,end) in enumerate(encounter_blocks(rows)):
                if group%2:fill(start,end,0,cols,STRIPE)
                if group:border_top(start,0,cols)
            bold(1,count,8,9)
        else:
            for r in range(2,count,2):fill(r,r+1,0,cols,STRIPE)
        for c in {"Игроки":[3,4],"Встречи":[0],"Матчи":[1]}.get(name,[]):
            number(1,count,c,c+1,"DATE_TIME","dd.mm.yyyy hh:mm")
        for c in {"Игроки":[1,2],"Встречи":[3,4,5,7,8,9,14],"Матчи":[0,2,4,5,6,7,8,9,14],"Мои перки":[0,1,*range(3,12)],"Перки":[0,1,*range(3,12)],"Билды":[0,1,*range(6,11)]}[name]:
            align(1,count,c,c+1,"CENTER")
        for c in {"Игроки":[1],"Встречи":[7,8],"Матчи":[0,4,6,7],"Мои перки":[3,4,5,6,10],"Перки":[3,4,5,6,10],"Билды":[6,7,9]}[name]:
            number(1,count,c,c+1,"NUMBER","#,##0")
        if name in ("Мои перки","Перки"):
            for c in (7,8,9,11):number(1,count,c,c+1,"PERCENT","0.0%")
            bold(1,count,2,3);bold(1,count,7,8)
            fill(1,count,7,8,SURVIVOR_LIGHT)
            height(0,42)
        if name=="Билды":
            for c in (8,10):number(1,count,c,c+1,"PERCENT","0.0%")
            bold(1,count,8,9);fill(1,count,8,9,SURVIVOR_LIGHT)
            height(0,42)
        if name=="Игроки":bold(1,count,1,2)
        if name=="Матчи":bold(1,count,0,1)
        req.append({"setBasicFilter":{"filter":{"range":grid(0,max(1,count),0,cols)}}})
        # Refresh only our own conditional rules, retaining unrelated custom
        # rules. Otherwise every sync would add duplicate rules indefinitely.
        rules=semantic_rules(name,sheet_id,nrows)
        keys={rule_signature(rule) for rule in rules}
        for i in reversed(range(len(existing_rules))):
            if rule_signature(existing_rules[i]) in keys:
                req.append({"deleteConditionalFormatRule":{"sheetId":sheet_id,"index":i}})
        for rule in reversed(rules):
            req.append({"addConditionalFormatRule":{"index":0,"rule":rule}})
    return req

def sync_google(store,cfg):
    sid=parse_spreadsheet_id(cfg.get("spreadsheet_id",""))
    if not sid:
        return "Google Sheets не подключён; CSV сохранены локально."
    tables=store.tables(language_of(cfg))
    if len(tables["Матчи"])<=1:
        return "Локальная база пуста. Google Таблица не изменена."
    from google.oauth2.service_account import Credentials
    from google.auth.transport.requests import AuthorizedSession
    key=cfg.get("service_account_file","")
    if not key:
        raise ValueError("Выбери ключ сервисного аккаунта в настройках.")
    creds=Credentials.from_service_account_file(str(credential_path(key)),scopes=["https://www.googleapis.com/auth/spreadsheets"])
    session=AuthorizedSession(creds)
    base="https://sheets.googleapis.com/v4/spreadsheets/"+sid
    def call(method,url,**kw):
        response=session.request(method,url,timeout=30,**kw)
        response.raise_for_status()
        return response.json()
    meta=call("GET",base,params={"fields":"sheets(properties(sheetId,title,index,hidden,gridProperties),conditionalFormats)"})
    existing={s["properties"]["title"]:s["properties"] for s in meta.get("sheets",[])}
    previous_rules={s["properties"]["sheetId"]:s.get("conditionalFormats",[]) for s in meta.get("sheets",[])}
    requests=[]
    # Do not erase an existing tracker history after reinstalling or pointing
    # a second installation at the same spreadsheet.
    # Validate every existing match tab before writing; the legacy master is
    # kept hidden and up to date, including any matches with an unknown role.
    for remote_tab in (sheet_tab_name(name) for name in ("Матчи",*ROLE_MATCH_TABS)):
        if remote_tab not in existing:continue
        from urllib.parse import quote
        a1="'"+remote_tab.replace("'","''")+"'!A:B"
        remote=call("GET",base+"/values/"+quote(a1,safe=""),params={"valueRenderOption":"UNFORMATTED_VALUE","dateTimeRenderOption":"SERIAL_NUMBER"}).get("values",[])
        if remote and remote[0][:2]!=["Матч","Дата"]:
            raise ValueError("В целевой вкладке уже есть другие данные. Используй отдельную таблицу.")
        saved={**store.deleted_match_dates(),**{str(row[0]):str(row[1]) for row in tables["Матчи"][1:]}}
        def same_match(row):
            if len(row)<2:return False
            try:
                n=float(str(row[0]).replace(" ","").replace("\u00a0","").replace("\u202f",""))
                if not n.is_integer():return False
                expected=saved.get(str(int(n)))
            except (ValueError,TypeError,OverflowError):
                return False
            if not expected:return False
            if isinstance(row[1],(int,float)):
                return abs(row[1]-sheet_date(expected))<1e-7
            return str(row[1])==expected or local_datetime(str(row[1]))==expected
        for row in remote[1:]:
            if any(cell not in ("",None) for cell in row) and not same_match(row):
                raise ValueError("В Google Таблице есть матчи, отсутствующие в локальной базе. Восстанови свою базу или используй новую таблицу.")
    next_id=max((p["sheetId"] for p in existing.values()),default=-1)+1
    # The user specifically asked to reuse the default first tab as a dashboard.
    # Leave all other, non-managed tabs untouched.
    dashboard="Моя статистика"
    if dashboard not in existing:
        default=next((p for p in existing.values() if p.get("index",0)==0 and p["title"].replace(" ","").casefold() in ("лист1","sheet1")),None)
        if default is not None:
            from urllib.parse import quote
            title="'"+default["title"].replace("'","''")+"'"
            values=call("GET",base+"/values/"+quote(title,safe=""),params={"valueRenderOption":"FORMULA"}).get("values",[])
            if not any(any(cell not in ("",None) for cell in row) for row in values):
                requests.append({"updateSheetProperties":{"properties":{"sheetId":default["sheetId"],"title":dashboard,"index":0},"fields":"title,index"}})
                existing[dashboard]={**default,"title":dashboard}
    dates={"Игроки":{3,4},"Встречи":{0},"Матчи":{1},**{name:{1} for name in ROLE_MATCH_TABS}}
    for name,rows in tables.items():
        title=sheet_tab_name(name)
        cols=max(map(len,rows));count=len(rows)
        old_cols={"Игроки":6,"Встречи":15,"Матчи":15,**{name:15 for name in ROLE_MATCH_TABS}}.get(name,cols)
        target_cols=max(cols,old_cols)
        frozen=0 if name==dashboard else 1
        if title not in existing:
            sheet_id=next_id;next_id+=1
            nrows=max(1000,count);ncols=max(13,target_cols)
            prop={"sheetId":sheet_id,"title":title,"gridProperties":{"rowCount":nrows,"columnCount":ncols,"frozenRowCount":frozen,"hideGridlines":True},"tabColorStyle":{"rgbColor":TAB_COLORS[name]}}
            if name==dashboard:prop["index"]=0
            if name=="Матчи":prop["hidden"]=True
            requests.append({"addSheet":{"properties":prop}})
        else:
            prop=existing[title];sheet_id=prop["sheetId"]
            grid=prop.get("gridProperties",{})
            nrows=max(2,count,grid.get("rowCount",1000));ncols=max(target_cols,grid.get("columnCount",13))
            new_prop={"sheetId":sheet_id,"gridProperties":{"rowCount":nrows,"columnCount":ncols,"frozenRowCount":frozen,"hideGridlines":True},"tabColorStyle":{"rgbColor":TAB_COLORS[name]}}
            fields="gridProperties(rowCount,columnCount,frozenRowCount,hideGridlines),tabColorStyle"
            if name==dashboard:
                new_prop["index"]=0;fields+=",index"
            if name=="Матчи" or name in ROLE_MATCH_TABS:
                new_prop["hidden"]=(name=="Матчи");fields+=",hidden"
            requests.append({"updateSheetProperties":{"properties":new_prop,"fields":fields}})
        # Always include the nickname-coverage column, even over a legacy 9-column sync.
        # A single atomic API batch clears obsolete columns and rows and writes
        # the new layout. Native dates and numeric percentages remain sortable.
        values=[]
        for ri,row in enumerate(rows):
            values.append({"values":[sheet_cell_value(sheet_date(v) if ri>0 and ci in dates.get(name,set()) else v) for ci,v in enumerate(row)]})
        requests.append({"updateCells":{"range":{"sheetId":sheet_id,"startRowIndex":0,"endRowIndex":nrows,"startColumnIndex":0,"endColumnIndex":target_cols},"rows":values,"fields":"userEnteredValue"}})
        requests.extend(format_requests(name,sheet_id,rows,nrows,target_cols,previous_rules.get(sheet_id,[])))
    call("POST",base+":batchUpdate",json={"requests":requests})
    return "Google Таблица обновлена."

@dataclass(frozen=True)
class GameWindow:
    hwnd: int
    title: str
    window_class: str
    executable: str
    bbox: tuple[int, int, int, int]

def select_game_window(windows, foreground):
    candidates = []
    for window in windows:
        name = re.sub(r"[^a-z0-9]", "", window.title.casefold())
        executable = window.executable.replace("\\", "/").rsplit("/", 1)[-1].casefold()
        game_executable = (executable.startswith("deadbydaylight") and executable.endswith(".exe"))
        game_title = name.startswith("deadbydaylight")
        unreal_window = "unrealwindow" in window.window_class.casefold()
        x1,y1,x2,y2 = window.bbox
        width,height = x2-x1,y2-y1
        if width < 1000 or height < 600:
            continue
        # Prefer a verified DBD executable. If Windows denies its path, use the
        # game's Unreal window class and compact title as a fallback.
        if not game_executable and not (game_title and unreal_window):
            continue
        # Real game clients are either Unreal windows or have the game's title.
        # This avoids splash screens and the separate launcher when possible.
        rank = (int(game_executable and unreal_window),
                int(game_executable and game_title),
                int(game_executable),
                int(window.hwnd == foreground),
                int(game_title),
                width*height)
        candidates.append((rank, window))
    if not candidates:
        return None
    return max(candidates, key=lambda item: item[0])[1]

def find_game_window(require_foreground=False, include_minimized=False):
    if sys.platform != "win32":
        raise RuntimeError("Захват окна работает только на Windows.")
    from ctypes import wintypes
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    # Explicit pointer-sized signatures are important on 64-bit Windows.
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.IsIconic.argtypes = [wintypes.HWND]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowThreadProcessId.restype = wintypes.DWORD
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    k.QueryFullProcessImageNameW.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    foreground = u.GetForegroundWindow()
    windows = []
    executable_cache = {}

    def get_process_name(hwnd):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        if pid.value not in executable_cache:
            path = ""
            # PROCESS_QUERY_LIMITED_INFORMATION: only query executable path.
            # No memory access, injection, game-file access or process modification.
            handle = k.OpenProcess(0x1000, False, pid.value)
            if handle:
                try:
                    buffer = ctypes.create_unicode_buffer(32768)
                    length = wintypes.DWORD(len(buffer))
                    if k.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
                        path = buffer.value
                finally:
                    k.CloseHandle(handle)
            executable_cache[pid.value] = path
        return executable_cache[pid.value]

    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def visit(hwnd, lparam):
        try:
            if not u.IsWindowVisible(hwnd) or (u.IsIconic(hwnd) and not include_minimized):
                return True
            title = ctypes.create_unicode_buffer(512)
            cls = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, title, len(title))
            u.GetClassNameW(hwnd, cls, len(cls))
            rect = wintypes.RECT()
            pt = wintypes.POINT(0, 0)
            if not u.GetClientRect(hwnd, ctypes.byref(rect)) or not u.ClientToScreen(hwnd, ctypes.byref(pt)):
                return True
            if rect.right < 1000 or rect.bottom < 600:
                return True
            # All candidate windows are inspected only as OS metadata; no
            # screenshot is taken until a specific DBD window has been selected.
            bbox = (pt.x, pt.y, pt.x+rect.right, pt.y+rect.bottom)
            windows.append(GameWindow(hwnd, title.value, cls.value, get_process_name(hwnd), bbox))
        except Exception:
            # One invalid/stale handle must not prevent checking other windows.
            pass
        return True

    if require_foreground:
        # For continuous overlays, only the foreground window can possibly
        # qualify. Never enumerate unrelated processes/windows on every poll.
        if not foreground:return None
        visit(foreground,0)
    else:
        u.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        u.EnumWindows.restype = wintypes.BOOL
        u.EnumWindows(visit, 0)
    selected = select_game_window(windows, foreground)
    if require_foreground:
        return selected if selected is not None and selected.hwnd == foreground else None
    if selected is None:
        active = next((w.title for w in windows if w.hwnd == foreground), "(не определено)")
        raise RuntimeError("Не найдено видимое окно DBD. Не сворачивай игру. Активное окно: " + active[:100])
    return selected

def capture_game(require_foreground=False,crop_region=None,grab=None):
    from PIL import ImageGrab
    selected = find_game_window(require_foreground=True) if require_foreground else find_game_window()
    if selected is None:raise RuntimeError("Игра больше не на переднем плане. / Game is no longer in the foreground.")
    # Read only the selected game's visible client rectangle, including negative
    # coordinates when its display is left/above the Windows primary monitor.
    # If another window covers the game, OCR validation will refuse a bad capture.
    image=(grab or ImageGrab.grab)(bbox=crop_region(selected.bbox) if crop_region else selected.bbox, all_screens=True)
    if require_foreground and find_game_window(require_foreground=True)!=selected:
        raise RuntimeError("Окно игры сменилось. / Game window changed.")
    return image


def hotkey_messages(user32,stop,msg):
    """Wait for posted messages with a bounded timeout so shutdown can unregister keys."""
    while not stop.is_set():
        # QS_ALLINPUT; wait without doing work while the queue is empty.
        user32.MsgWaitForMultipleObjects(0,None,False,100,0x04FF)
        while not stop.is_set() and user32.PeekMessageW(ctypes.byref(msg),None,0,0,1):
            if msg.message==0x0012:return  # WM_QUIT
            yield msg


def shutdown_gui(root, stop, controllers):
    """Stop workers and native overlays while the Tcl interpreter still exists."""
    import tkinter as tk
    stop.set()
    try:
        for controller in controllers:
            try:
                controller.close()
            except tk.TclError:
                # A window may already have been closed externally. Do not
                # prevent the remaining controllers or the updater from exiting.
                pass
    finally:
        try:root.destroy()
        except tk.TclError:pass


def run_gui(cfg, store, *, preview_driver=None):
    import tkinter as tk
    from tkinter import ttk,messagebox,filedialog
    from PIL import ImageTk
    from ctypes import wintypes
    if sys.platform!="win32" and preview_driver is None:
        raise SystemExit("GUI предназначен для Windows; для проверки снимка используй --image.")
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    theme.set_app_identity()
    root=tk.Tk()
    root.title("DBD Tracker")
    theme.apply_theme(root)
    L=lambda text:translate(language_of(cfg),text)
    logo=ImageTk.PhotoImage(Image.open(ROOT/"assets"/"logo.png"),master=root)
    theme.set_app_icon(root,logo,ROOT/"assets"/"logo.ico")
    root._logo=logo
    root.geometry(f"{min(1260,root.winfo_screenwidth()-40)}x{min(800,root.winfo_screenheight()-80)}")
    root.minsize(min(1000,root.winfo_screenwidth()-50),min(630,root.winfo_screenheight()-90))
    root.resizable(True,True)
    theme.dark_titlebar(root,hide_caption=True)
    first_demo=False
    if not cfg.get("my_nickname"):
        from dbd_tracker.setup_wizard import open_setup
        root.withdraw()
        first,first_demo=open_setup(root,cfg,validate_settings,save_config)
        if first is None:
            root.destroy()
            return
        cfg.clear();cfg.update(first)
        root.deiconify()
    import logging
    from logging.handlers import RotatingFileHandler
    runtime_log=logging.getLogger("dbd_tracker.runtime")
    if not runtime_log.handlers and preview_driver is None:
        try:
            DATA.mkdir(parents=True,exist_ok=True)
            handler=RotatingFileHandler(DATA/"runtime.log",maxBytes=512*1024,backupCount=2,encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            runtime_log.addHandler(handler);runtime_log.setLevel(logging.INFO);runtime_log.propagate=False
        except OSError:pass
    runtime_log.info("Tracker %s started",VERSION)
    events=queue.Queue()
    busy=threading.Event()
    capture_lock=threading.Lock()
    manual_capture_lock=threading.Lock()
    from dbd_tracker.auto_record import MatchScreenMonitor
    stop=threading.Event()
    reader=None
    stats_window=None
    heatmap_window=None
    map_stats_window=None
    sessions_window=None
    matchups_window=None
    diagnostics_window=None
    players_window=None
    graph_window=None
    perk_window=None
    characters_window=None
    overview_window=None
    history_window=None
    status=tk.StringVar(master=root,value=L("Готов к записи. Распознавание выполняется локально."))
    update_tag=None
    update_checking=False
    catalog_checking=False
    catalog_status=tk.StringVar(master=root,value="")
    pending_update=None
    def ref_text():
        return L("Эталонов перков: {count}").format(count=PerkReferences().count())
    ref_status=tk.StringVar(master=root,value=ref_text())
    from dbd_tracker.desktop_shell import Workspace,open_overview
    root._nav_logo=ImageTk.PhotoImage(Image.open(ROOT/"assets"/"logo.png").resize((32,32),Image.Resampling.LANCZOS),master=root)
    workspace=Workspace(root,L,root._nav_logo,VERSION,status,ref_status,lambda:not busy.is_set() and root.grab_current() is None,animations=lambda:cfg.get("ui_animations",True) and not busy.is_set())
    root._workspace=workspace
    from dbd_tracker.perk_icons import PerkArtwork
    artwork=PerkArtwork(DATA/"perk-icons",canonical_perk,perk_icon_name)
    from dbd_tracker.character_artwork import CharacterArtwork
    from dbd_tracker.portrait_view import PortraitRows,PortraitLabel
    portraits=CharacterArtwork(DATA/"character-portraits",CHARACTERS,canonical_character)
    from dbd_tracker.notifications import Notifications
    notices=Notifications(None if preview_driver is not None else DATA/"notifications.json")
    notification_page=None
    def notice_changed():
        workspace.set_notification_count(notices.unread)
        if notification_page is not None and notification_page.winfo_exists():
            notification_page.refresh_notifications()
    def notify(code,**params):
        try:changed=notices.post(code,**params)
        except ValueError:return
        if changed:notice_changed()
    def open_notification_page():
        nonlocal notification_page
        if busy.is_set() or root.grab_current() is not None:return
        if notification_page is None or not notification_page.winfo_exists():
            from dbd_tracker.notification_view import open_notifications
            notification_page=open_notifications(workspace.content,notices,lambda:language_of(cfg),
                    notice_changed,lambda:check_updates(True),lambda:not busy.is_set())
        notification_page.refresh_notifications()
        workspace.show("notifications",notification_page)
    workspace.install_notifications(open_notification_page)
    notice_changed()
    from dbd_tracker.changelog import SeenRelease,load_release_notes
    changelog_seen=SeenRelease(None if preview_driver is not None else DATA/"changelog-seen.txt")
    changelog_page=None
    def open_changelog_page():
        nonlocal changelog_page
        if busy.is_set() or root.grab_current() is not None:return
        if changelog_page is None or not changelog_page.winfo_exists():
            from dbd_tracker.changelog_view import ChangelogView
            language=language_of(cfg)
            changelog_page=ChangelogView(workspace.content,load_release_notes(ROOT,VERSION,language),VERSION,language)
        workspace.show("changelog",changelog_page)
        changelog_seen.mark_seen(VERSION)
        workspace.set_changelog_unread(False)
    workspace.install_changelog(open_changelog_page,changelog_seen.unread(VERSION))
    from dbd_tracker.map_overlay import OverlayController
    from dbd_tracker.overlay_view import open_overlay
    from dbd_tracker.hook_timers import TimerController
    from dbd_tracker.hook_timer_view import open_timers
    from dbd_tracker.capture_broker import CaptureBroker
    from dbd_tracker.recognition_cache import OCRPool
    from dbd_tracker.runtime_worker import ScreenCapture
    native_capture=ScreenCapture() if sys.platform=="win32" and preview_driver is None else None
    captures=CaptureBroker(grab=native_capture.grab if native_capture else None,close_grab=native_capture.close if native_capture else None)
    ocr_pool=OCRPool()
    # UI transactions serialize saving/review, not independent live detection.
    live_blocked=stop.is_set
    def game_frame(require_foreground=False,crop_region=None):
        grab=(lambda **kwargs:native_capture.grab(**kwargs,lock_timeout=3)) if native_capture else None
        return capture_game(require_foreground,crop_region,grab)
    overlay=OverlayController(root,DATA,lambda:find_game_window(require_foreground=True),live_blocked,captures,ocr_pool)
    timers=TimerController(root,DATA,lambda:find_game_window(require_foreground=True),live_blocked,captures)
    from dbd_tracker.lobby_streamers import StreamerController
    from dbd_tracker.streamer_view import open_streamers
    from dbd_tracker.window_capture import GameTarget, capture_window, is_foreground
    streamers=StreamerController(root,DATA,GameTarget(lambda:find_game_window(include_minimized=True),async_refresh=True),live_blocked,CHARACTERS,lambda:cfg.get("my_nickname",""),store.encounter_counts,store.remember_twitch,captures,ocr_pool=OCRPool(),window_capture=capture_window,foreground=is_foreground)
    from dbd_tracker.timeline_capture import TimelineController
    try:
        timeline=TimelineController(root,store.path,DATA/"overlays"/"models",lambda:find_game_window(require_foreground=True),live_blocked,lambda:cfg.get("timeline_enabled",False),lambda:list(timers.settings.profiles.values()),lambda:overlay.settings.game_language,captures,ocr_pool)
        from dbd_tracker.timeline_hud import classify_state
        timeline.state_reader=classify_state
        timers.on_release=timeline.timer_release
        from dbd_tracker.game_phase import PhaseController
        def enabled_modules():
            return (overlay.settings.enabled and overlay.settings.automatic and not overlay.suspended,
                    timers.settings.enabled and not timers.calibrating,
                    streamers.settings.enabled and not streamers.suspended,
                    timeline.enabled())
        phases=PhaseController(root,DATA/"overlays"/"models",lambda:find_game_window(require_foreground=True),live_blocked,
                               lambda:any(enabled_modules()) or cfg.get("map_tracking_enabled",True) or cfg.get("auto_record_matches",True),lambda:list(timers.settings.profiles.values()),lambda:overlay.settings.game_language,captures,ocr_pool)
        overlay.phase=timers.phase=timeline.phase=phases.current
        streamers.phase=phases.current
        streamers.early_exit=lambda:phases.streamer_phase() in ("loading","results")
        for module,controller in (("maps",overlay),("timers",timers),("streamers",streamers),("timeline",timeline),("phase",phases)):
            controller.capture_interval=lambda module=module:capture_interval(cfg,module)
        overlay.map_hint=timeline.map_hint=phases.map_hint
        def confirmed_map(map_id,now):
            # Only confirmed automatic OCR reaches here; manual overlay selection never does.
            if cfg.get("map_tracking_enabled",True):
                phases.map_visit.note_map(map_id,now,confirmed=True)
            timeline.begin_from_map(map_id,now)
        overlay.on_map_detected=confirmed_map
        phases.track_maps=lambda:cfg.get("map_tracking_enabled",True)
        phases.timeline_maps=timeline.enabled
        streamers.confirmed_gameplay=timeline.confirmed_gameplay
        phases.hud_hint=lambda:timeline.last_observation.now if timeline.confirmed_gameplay() and not timeline.recorder.gap and sum(s is not None for s in timeline.recorder.stable)>=3 else None
        timeline.window_alive=lambda hwnd:bool(ctypes.windll.user32.IsWindow(ctypes.c_void_p(hwnd)))
        # A confirmed independent phase now gates lobby checks; timeline is not required.
        captures.can_share=lambda:sum(on and phases.allows(module) for on,module in zip(enabled_modules(),("maps","timers","streamers","timeline")))>=1
    except Exception:
        shutdown_gui(root,stop,(overlay,timers,streamers,captures))
        raise
    from dbd_tracker.map_overlay import region as overlay_region
    screen_monitor=MatchScreenMonitor(
        lambda:game_frame(require_foreground=True),DATA/"overlays"/"models",
        lambda:overlay.settings.game_language,
        lambda:cfg.get("auto_record_matches",True),
        lambda:cfg.get("map_tracking_enabled",True) and (not phases.map_visit.map_id or phases.current() in ("unknown","loading","lobby") or phases.map_visit.last_scoreboard_at>=phases.map_visit.confirmed_at),
        lambda map_id,at,verified:events.put(("map_evidence",map_id,at,verified)),
        lambda at:phases.map_visit.at_capture(at) if cfg.get("map_tracking_enabled",True) else "",
        stop,captures.monitor,capture_banner=lambda:game_frame(require_foreground=True,crop_region=lambda rect:overlay_region(rect,"map")),on_scoreboard=lambda at:events.put(("scoreboard_seen",at)))
    live_timeline_window=None
    timeline_page=None
    def toggle_timeline(enabled):
        updated={**cfg,"timeline_enabled":bool(enabled)}
        try:save_config(updated)
        except OSError as exc:
            messagebox.showerror("DBD Tracker",str(exc),parent=root);return
        cfg.update(updated);timeline.sync_enabled()
    def open_live_timeline_window():
        nonlocal live_timeline_window
        if live_timeline_window is None or not live_timeline_window.winfo_exists():
            from dbd_tracker.live_timeline_view import open_live_timeline
            def known_character(name):
                # Public character names and standard bot labels only; do not
                # guess a character from an arbitrary nickname.
                candidate=canonical_character(re.sub(r"_\d{2}$","",name))
                return candidate if CHARACTERS.get(candidate,{}).get("role")=="survivor" else None
            live_timeline_window=open_live_timeline(workspace.content,timeline,language_of(cfg),embedded=True,set_enabled=toggle_timeline,portraits=portraits,character_for_name=known_character,chase_gap=lambda:cfg.get("chase_merge_gap",5))
        workspace.show("live_timeline",live_timeline_window)
    def show_history_timeline(mid,from_players=False):
        nonlocal timeline_page
        if timeline_page is not None and timeline_page.winfo_exists():timeline_page.destroy()
        from dbd_tracker.timeline_view import open_timeline
        timeline_page=open_timeline(workspace.content,mid,timeline.store.load(mid),language_of(cfg),embedded=True,
            on_back=open_players_window if from_players else open_history,
            back_label=("← Игроки" if language_of(cfg)=="ru" else "← Players") if from_players else None,chase_gap=cfg.get("chase_merge_gap",5))
        workspace.show("timeline",timeline_page)
    root._timeline=timeline
    root._streamers=streamers
    root._overlay=overlay
    root._hook_timers=timers
    overlay_page=None
    def open_overlay_page():
        nonlocal overlay_page
        if overlay_page is None or not overlay_page.winfo_exists():
            from dbd_tracker.overlay_workspace import OverlayTabs
            from dbd_tracker.overlay_layout_view import open_layout
            lang=language_of(cfg)
            overlay_page=OverlayTabs(workspace.content,lang,(
                ("maps",lambda parent:open_overlay(parent,overlay,lang)),
                ("timers",lambda parent:open_timers(parent,timers,lang)),
                ("streamers",lambda parent:open_streamers(parent,streamers,lang)),
                ("layout",lambda parent:open_layout(parent,overlay,timers,streamers,lang)),
            ))
        workspace.show("overlays",overlay_page)
    def open_overview_page():
        nonlocal overview_window
        if overview_window is None or not overview_window.winfo_exists():
            lang=language_of(cfg)
            overview_window=open_overview(workspace.content,store.list_matches,lang,lambda v:character_display_name(v,lang),local_datetime,history_outcome,open_history,edit_player_match,portraits=portraits)
        else:overview_window.refresh_overview()
        workspace.show("overview",overview_window)
    def refresh_overview():
        if overview_window is not None and overview_window.winfo_exists():
            try:overview_window.refresh_overview()
            except (sqlite3.Error,tk.TclError):pass
    def refresh_history():
        if history_window is not None and history_window.winfo_exists():
            try:history_window.refresh_history()
            except (sqlite3.Error,tk.TclError):pass
    def edit_settings(wizard=False):
        nonlocal reader,stats_window,heatmap_window,map_stats_window,sessions_window,matchups_window,diagnostics_window
        nonlocal players_window,graph_window,perk_window,characters_window,overview_window,history_window
        nonlocal overlay_page,live_timeline_window,timeline_page,notification_page,changelog_page
        if busy.is_set():
            messagebox.showinfo("DBD Tracker",L("Дождись завершения текущей операции."),parent=root)
            return
        busy.set()
        old_language=language_of(cfg);try_demo=False
        imported=[]
        def transfer(parent):
            from dbd_tracker.data_archive_view import open_transfer
            result=open_transfer(parent,store,cfg,CONFIG,DATA,language_of(cfg),notify)
            if result is None:return None
            updated,groups=result;imported.extend(groups)
            if "layout" in groups:
                overlay.settings=type(overlay.settings).load(overlay.path);overlay.finish_match()
                timers.settings=type(timers.settings).load(timers.path);timers.finish_match()
                streamers.settings=type(streamers.settings).load(streamers.path);streamers.finish_match()
            return updated
        try:
            if wizard:
                from dbd_tracker.setup_wizard import open_setup
                changed,try_demo=open_setup(root,cfg,validate_settings,save_config)
            else:changed=settings_dialog(root,cfg,transfer,check_catalog,catalog_status)
            if changed:
                cfg.clear();cfg.update(changed)
                if not cfg.get("map_tracking_enabled",True):
                    phases.map_visit.reset();overlay.last_verified_map=None;overlay.automatic_map=None
                timeline.sync_enabled()
                if live_timeline_window is not None and live_timeline_window.winfo_exists():live_timeline_window.refresh_live()
                reader=None
                workspace.relocalize()
                ref_status.set(ref_text())
                status.set(L("Настройки сохранены. Можно продолжать играть."))
                if not imported:notify("settings_saved")
        finally:
            busy.clear()
        if old_language!=language_of(cfg) or imported:
            if notification_page is not None and notification_page.winfo_exists():notification_page.destroy()
            notification_page=None
            if changelog_page is not None and changelog_page.winfo_exists():changelog_page.destroy()
            changelog_page=None
            if stats_window is not None and stats_window.winfo_exists():stats_window.destroy()
            if heatmap_window is not None and heatmap_window.winfo_exists():heatmap_window.destroy()
            if map_stats_window is not None and map_stats_window.winfo_exists():map_stats_window.destroy()
            if sessions_window is not None and sessions_window.winfo_exists():sessions_window.destroy()
            if matchups_window is not None and matchups_window.winfo_exists():matchups_window.destroy()
            if diagnostics_window is not None and diagnostics_window.winfo_exists():diagnostics_window.destroy()
            if players_window is not None and players_window.winfo_exists():players_window.destroy()
            if graph_window is not None and graph_window.winfo_exists():graph_window.destroy()
            if perk_window is not None and perk_window.winfo_exists():perk_window.destroy()
            if characters_window is not None and characters_window.winfo_exists():characters_window.destroy()
            if overview_window is not None and overview_window.winfo_exists():overview_window.destroy()
            if history_window is not None and history_window.winfo_exists():history_window.destroy()
            if overlay_page is not None and overlay_page.winfo_exists():overlay_page.destroy()
            if live_timeline_window is not None and live_timeline_window.winfo_exists():live_timeline_window.destroy()
            if timeline_page is not None and timeline_page.winfo_exists():timeline_page.destroy()
            stats_window=heatmap_window=map_stats_window=sessions_window=matchups_window=diagnostics_window=None
            players_window=graph_window=perk_window=characters_window=overview_window=history_window=None
            overlay_page=live_timeline_window=timeline_page=None
            open_overview_page()
            if cfg.get("auto_sync_google",False) and not imported:manual_sync()
            else:
                try:store.export(DATA,language_of(cfg))
                except (OSError,sqlite3.Error) as exc:status.set(L("CSV не обновлён: ")+str(exc));notify("csv_error")
        if try_demo:open_demo()
    def reference_import():
        nonlocal reader
        if busy.is_set():return
        answer=messagebox.askyesnocancel(L("Эталоны перков"),L("Выбери источник эталонов.\nДа: ZIP-файл; Нет: папка с PNG.\nИмпорт не изменяет файлы игры."),parent=root)
        if answer is None:return
        location=filedialog.askopenfilename(parent=root,filetypes=[("ZIP","*.zip")]) if answer else filedialog.askdirectory(parent=root)
        if not location:return
        busy.set()
        status.set(L("Импорт эталонов перков..."))
        root.update_idletasks()
        try:
            refs=PerkReferences()
            added,unmapped=refs.import_pack(location)
            reader=None
            status.set(L("Эталонов перков: {count}; добавлено вариантов: {added}. Не сопоставлено файлов: {unmapped}.").format(count=refs.count(),added=added,unmapped=unmapped))
            ref_status.set(L("Эталонов перков: {count}").format(count=refs.count()))
            notify("references_saved")
        except Exception as exc:
            status.set(L("Ошибка импорта эталонов: ")+L(str(exc)));notify("references_error")
        finally:
            busy.clear()
    def import_perk_icons():
        if busy.is_set():return
        from dbd_tracker.artwork_import import open_artwork_import
        def imported(message):
            status.set(message)
            refresh_perk_analysis();refresh_characters();refresh_players();refresh_overview();refresh_history();refresh_personal_stats()
        open_artwork_import(root,language_of(cfg),artwork,portraits,busy,imported)

    def beep(success):
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_OK if success else winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass
    def refresh_personal_stats():
        if stats_window is not None and stats_window.winfo_exists():
            try:stats_window.refresh_stats()
            except (sqlite3.Error,tk.TclError):pass
        if heatmap_window is not None and heatmap_window.winfo_exists():
            try:heatmap_window.refresh_heatmap()
            except (sqlite3.Error,tk.TclError):pass
        if map_stats_window is not None and map_stats_window.winfo_exists():
            try:map_stats_window.refresh_maps()
            except (sqlite3.Error,tk.TclError):pass
        for page in (sessions_window,matchups_window):
            if page is not None and page.winfo_exists() and page.winfo_ismapped():
                try:page.refresh_analytics()
                except (sqlite3.Error,tk.TclError):pass
    def open_sessions_window():
        nonlocal sessions_window
        lang=language_of(cfg)
        if sessions_window is None or not sessions_window.winfo_exists():
            from dbd_tracker.match_analytics_view import open_sessions
            sessions_window=open_sessions(workspace.content,store.list_matches,lang,lambda c:character_display_name(c,lang),edit_player_match,open_personal_stats,portraits=portraits)
        else:sessions_window.refresh_analytics()
        workspace.show("sessions",sessions_window)
    def open_matchups_window():
        nonlocal matchups_window
        lang=language_of(cfg)
        if matchups_window is None or not matchups_window.winfo_exists():
            from dbd_tracker.match_analytics_view import open_matchups
            matchups_window=open_matchups(workspace.content,store.matchup_history,lang,lambda c:character_display_name(c,lang),edit_player_match,open_personal_stats,portraits=portraits)
        else:matchups_window.refresh_analytics()
        workspace.show("matchups",matchups_window)
    def open_map_stats():
        nonlocal map_stats_window
        lang=language_of(cfg)
        if map_stats_window is None or not map_stats_window.winfo_exists():
            from dbd_tracker.map_stats_view import open_maps
            map_stats_window=open_maps(workspace.content,store.list_matches,lang,lambda c:character_display_name(c,lang),edit_player_match)
        else:map_stats_window.refresh_maps()
        workspace.show("map_stats",map_stats_window)
    def open_diagnostics():
        nonlocal diagnostics_window
        if diagnostics_window is None or not diagnostics_window.winfo_exists():
            from dbd_tracker.performance_view import open_performance
            diagnostics_window=open_performance(workspace.content,captures.monitor,lambda:normalize_rates(cfg.get("capture_fps")),timeline,language_of(cfg))
        workspace.show("diagnostics",diagnostics_window)
    def open_heatmap_window():
        nonlocal heatmap_window
        lang=language_of(cfg)
        if heatmap_window is None or not heatmap_window.winfo_exists():
            from dbd_tracker.activity_heatmap_view import open_heatmap
            heatmap_window=open_heatmap(workspace.content,store.list_matches,lang,canonical_character,
                                        lambda c:character_display_name(c,lang),open_personal_stats)
        else:heatmap_window.refresh_heatmap()
        workspace.show("heatmap",heatmap_window)
    def open_personal_stats():
        nonlocal stats_window
        if stats_window is not None and stats_window.winfo_exists():
            refresh_personal_stats();workspace.show("statistics",stats_window);return
        from dbd_tracker.statistics_view import open_dashboard
        try:
            stats_window=open_dashboard(workspace.content,store.list_matches,language_of(cfg),embedded=True,open_heatmap=open_heatmap_window,open_maps=open_map_stats,open_sessions=open_sessions_window,open_matchups=open_matchups_window,portraits=portraits,display_character=lambda n:character_display_name(n,language_of(cfg)))
            workspace.show("statistics",stats_window)
        except (sqlite3.Error,tk.TclError) as exc:
            messagebox.showerror("DBD Tracker",L("Не удалось открыть статистику: ")+str(exc),parent=root)
    def refresh_players():
        if players_window is not None and players_window.winfo_exists():
            try:players_window.refresh_players()
            except (sqlite3.Error,tk.TclError):pass
        if graph_window is not None and graph_window.winfo_exists():graph_window.refresh_graph()
    def edit_player_match(mid,parent):
        if busy.is_set():
            messagebox.showinfo("DBD Tracker",L("Дождись завершения текущей операции."),parent=parent);return
        busy.set()
        def closed():
            busy.clear()
            if parent.winfo_exists():parent.lift()
        def saved():
            notify("match_edited")
            try:
                store.export(DATA,language_of(cfg))
                status.set(L("Изменения сохранены локально."))
            except (OSError,sqlite3.Error) as exc:
                status.set(L("CSV не обновлён: ")+str(exc));notify("csv_error")
            finally:
                closed()
                refresh_personal_stats();refresh_players();refresh_perk_analysis();refresh_characters();refresh_overview();refresh_history()
        try:
            m,rows=store.load_match(mid,cfg["my_nickname"])
            review(None,rows,history={"window":parent,"id":mid,"date":local_datetime(m.date),"map_id":m.map_id,"saved":saved,"closed":closed})
        except (ValueError,sqlite3.Error,tk.TclError) as exc:
            closed()
            messagebox.showerror("DBD Tracker",L(str(exc)),parent=parent)
    def open_players_window():
        nonlocal players_window
        if players_window is not None and players_window.winfo_exists():
            players_window.refresh_players();workspace.show("players",players_window);return
        from dbd_tracker.players_view import open_players
        lang=language_of(cfg)
        def player_perks(e):
            values=decode_perks(e.perks_json,e.role)
            return [L("Не записан")]*4 if not values else [L("Не распознан") if v is None else L("Нет перка") if v=="" else perk_display_name(v,lang) for v in values]
        try:
            players_window=open_players(workspace.content,store.player_history,lang,lambda v:character_display_name(v,lang),local_datetime,player_perks,edit_player_match,embedded=True,
                decode=decode_perks,perk_name=lambda n:perk_display_name(n,lang),
                twitch=store.player_twitch,set_identity=assign_player_identity,open_graph=open_graph_window,
                open_history=lambda mid:open_history(mid),open_timeline=lambda mid:show_history_timeline(mid,True),artwork=artwork,portraits=portraits)
            workspace.show("players",players_window)
        except (sqlite3.Error,tk.TclError) as exc:
            messagebox.showerror("DBD Tracker",L("Не удалось открыть игроков: ")+str(exc),parent=root)
    def assign_player_identity(mid,slot,nick,label):
        store.set_player_identity(mid,slot,nick,label)
        if graph_window is not None and graph_window.winfo_exists():graph_window.refresh_graph()
    def open_player_key(key):
        open_players_window()
        if players_window is not None and players_window.winfo_exists():players_window.open_player(key)
    def open_graph_window(key=None):
        nonlocal graph_window
        if graph_window is None or not graph_window.winfo_exists():
            from dbd_tracker.encounter_graph_view import open_graph
            graph_window=open_graph(workspace.content,store.player_history,language_of(cfg),local_datetime,
                                    open_player_key,lambda mid:open_history(mid))
        workspace.show("graph",graph_window)
        if key is not None:graph_window.focus_player(key)
    def open_player_encounter(mid,slot):
        open_players_window()
        if players_window is not None and players_window.winfo_exists():
            players_window.open_encounter(mid,slot)
    def refresh_perk_analysis():
        if perk_window is not None and perk_window.winfo_exists():
            try:perk_window.refresh_perks()
            except (sqlite3.Error,tk.TclError):pass
    def open_perk_window():
        nonlocal perk_window
        if perk_window is not None and perk_window.winfo_exists():
            refresh_perk_analysis();workspace.show("perks",perk_window);return
        from dbd_tracker.perk_analysis_view import open_perk_analysis
        lang=language_of(cfg)
        try:
            perk_window=open_perk_analysis(workspace.content,store.perk_observations,lang,lambda n:perk_display_name(n,lang),perk_search_choices,embedded=True,artwork=artwork,import_icons=import_perk_icons)
            workspace.show("perks",perk_window)
        except (sqlite3.Error,tk.TclError) as exc:
            messagebox.showerror("DBD Tracker",L("Не удалось открыть перки и билды: ")+str(exc),parent=root)
    def refresh_characters():
        if characters_window is not None and characters_window.winfo_exists():
            try:characters_window.refresh_characters()
            except (sqlite3.Error,tk.TclError):pass
    def open_characters_window():
        nonlocal characters_window
        if characters_window is not None and characters_window.winfo_exists():
            refresh_characters();workspace.show("characters",characters_window);return
        from dbd_tracker.character_view import open_characters
        lang=language_of(cfg)
        def search_character(name,query):
            q=char_key(query)
            return bool(q and name and any(q in char_key(term) for term in history_search_terms(name)))
        try:
            characters_window=open_characters(workspace.content,store.perk_observations,CHARACTERS,lang,
                  lambda n:character_display_name(n,lang),search_character,lambda n:perk_display_name(n,lang),local_datetime,edit_player_match,embedded=True,artwork=artwork,portraits=portraits,import_artwork=import_perk_icons)
            workspace.show("characters",characters_window)
        except (sqlite3.Error,tk.TclError) as exc:
            messagebox.showerror("DBD Tracker",L("Не удалось открыть персонажей: ")+str(exc),parent=root)
    def finish(msg, ok=True):
        status.set(msg);busy.clear()
        refresh_personal_stats();refresh_players();refresh_perk_analysis();refresh_characters();refresh_overview();refresh_history()
        beep(ok)
    sync_lock=threading.Lock()
    sync_pending=False
    sync_running=False
    def sync_worker():
        nonlocal sync_pending,sync_running
        while not stop.is_set():
            with sync_lock:sync_pending=False
            try:
                msg=L(sync_google(store,dict(cfg)))
                events.put(("notice","sync_success" if cfg.get("spreadsheet_id") else "sync_unconfigured"))
                events.put(("sync_complete",msg,True))
            except Exception as exc:
                events.put(("notice","sync_error"))
                events.put(("sync_complete",L("Синхронизация не удалась. Данные в SQLite сохранены; повтори позже. ")+L(str(exc))[:300],False))
            with sync_lock:
                if not sync_pending or stop.is_set():
                    sync_running=False
                    return
        with sync_lock:sync_running=False
    def request_sync():
        nonlocal sync_pending,sync_running
        with sync_lock:
            sync_pending=True
            if sync_running:return
            sync_running=True
            try:threading.Thread(target=sync_worker,daemon=True,name="dbd-google-sync").start()
            except RuntimeError:
                sync_running=False
                raise
    def manual_sync():
        if not busy.is_set():
            busy.set();status.set(L("Синхронизация..."))
            def prepare():
                try:
                    store.export(DATA,language_of(cfg))
                    events.put(("sync_prepared",True,""))
                    try:request_sync()
                    except RuntimeError:
                        events.put(("notice","sync_error"))
                        events.put(("sync_complete",L("Синхронизация не удалась."),False))
                except Exception as exc:
                    events.put(("notice","sync_error"))
                    events.put(("sync_prepared",False,str(exc)[:200]))
            threading.Thread(target=prepare,daemon=True,name="dbd-sync-prepare").start()
    def check_catalog(manual=False):
        nonlocal catalog_checking
        if catalog_checking:return
        catalog_checking=True
        ru=language_of(cfg)=="ru"
        catalog_status.set("Проверка…" if ru else "Checking…")
        def worker():
            try:
                doc,changed=catalog_updates.check(CATALOG_PATH,CATALOG_CACHE,CATALOG)
                events.put(("catalog",doc["revision"],changed,manual))
            except Exception:
                events.put(("catalog",None,False,manual))
        threading.Thread(target=worker,daemon=True,name="dbd-catalog").start()

    def periodic_catalog():
        if stop.is_set():return
        if cfg.get("auto_check_catalog",True):check_catalog()
        root.after(6*60*60*1000,periodic_catalog)

    def check_updates(manual=False):
        nonlocal update_checking
        if update_checking or (manual and busy.is_set()):
            return
        if not FROZEN and not (ROOT/".git").exists():
            if manual: messagebox.showinfo("DBD Tracker",L("Для обновления из приложения установи трекер через git clone."),parent=root)
            return
        update_checking=True
        workspace.set_update_checking(True)
        if manual:status.set(L("Проверка обновлений..."))
        rate_limit_message=L("Лимит GitHub исчерпан. Скачай обновление со страницы релизов или повтори позже.")
        def worker():
            try:
                if FROZEN:
                    from scripts.windows_update import latest_installer
                    tag=latest_installer(VERSION)
                else:
                    tag=latest_release(VERSION)
                    # Validate without touching the checkout before offering an install.
                    if tag:validate_checkout(ROOT)
                events.put(("update",tag,None,manual))
            except UpdateRateLimited:
                events.put(("update",None,rate_limit_message,manual))
            except Exception as exc:
                events.put(("update",None,str(exc),manual))
        threading.Thread(target=worker,daemon=True).start()
    def offer_update():
        nonlocal update_tag,pending_update
        if pending_update is None or busy.is_set() or root.grab_current() is not None:
            return False
        if root.state()=="iconic":
            return False
        release=pending_update
        pending_update=None
        tag=release.tag if FROZEN else release
        busy.set()
        downloading=False
        try:
            if messagebox.askyesno("DBD Tracker",L("Доступна версия {tag}. Установить и перезапустить трекер?").format(tag=tag),parent=root):
                if FROZEN:
                    status.set(L("Загрузка установщика обновления..."))
                    def download():
                        try:
                            from scripts.windows_update import download_installer
                            events.put(("installer_ready",download_installer(release)))
                        except Exception as exc:
                            events.put(("installer_error",str(exc)))
                    threading.Thread(target=download,daemon=True).start()
                    downloading=True
                    return False
                update_tag=tag
                stop.set()
                root.quit()
                return True
            status.set(L("Новая версия доступна."))
        finally:
            if not downloading:busy.clear()
        return False
    def save_worker(rows, learning=(), timeline_id=None, played_at=None,map_id=""):
        saved=False
        try:
            rows,own=normalize_submission(rows,cfg["my_nickname"])
            added=store.add(rows,cfg["my_nickname"],timeline_id,played_at=played_at,map_id=map_id)
            saved=True
            events.put(("notice","match_saved" if added else "match_duplicate"))
            try:store.remember_twitch(streamers.recent_candidates())
            except (sqlite3.Error,ValueError):pass  # Optional metadata never blocks a match.
            named=sum(r.status=="player" for r in rows)
            participants=sum(r.status!="self" for r in rows)
            refs=reader.references if reader else PerkReferences()
            learned=False
            for role,name,feature in learning:
                learned=refs.add(role,name,feature) or learned
            learning_warning=""
            if learned:
                try:refs.save()
                except OSError:learning_warning=L(" Эталоны не удалось сохранить локально. ");events.put(("notice","references_error"))
            prefix=L("Матч сохранён: участников {participants}, ников {named}. ").format(participants=participants,named=named) if added else L("Этот матч уже сохранён; итог обновлён при наличии новых данных. ")
            if own.role=="unknown":prefix+=L("Своя роль не определена. ")
            prefix+=L("Перков определено: {count}/20. ").format(count=sum(v is not None for r in rows for v in r.perks))+learning_warning
            try:
                store.export(DATA,language_of(cfg))
                events.put(("complete",prefix+L("Данные сохранены локально."),True))
            except Exception as exc:
                events.put(("notice","csv_error"))
                events.put(("complete",prefix+L("CSV не обновлён: ")+str(exc),False))
            if cfg.get("auto_sync_google",False):
                try:request_sync()
                except RuntimeError:events.put(("notice","sync_error"))
        except Exception as exc:
            events.put(("notice","post_save_error" if saved else "match_error"))
            events.put(("complete",L("Ошибка сохранения: ")+L(str(exc)),False))
    def start_save(rows,learning=(),timeline_id=None,map_id=""):
        status.set(L("Сохранение..."))
        saved_at=datetime.now().astimezone().isoformat(timespec="seconds")
        threading.Thread(target=save_worker,args=(rows,learning,timeline_id,saved_at,map_id),daemon=True).start()
    def review(image, rows, *, demo=False, history=None, timeline_id=None,map_id="",capture_time=None):
        editing_history=history is not None
        text_only=image is None
        review_nick="" if editing_history else cfg["my_nickname"]
        root.deiconify()
        ui_status={k:L(v) for k,v in STATUS.items()}
        ui_outcomes={k:L(v) for k,v in OUTCOMES.items()}
        win=tk.Toplevel(history["window"] if editing_history else root);win.title(L("DBD Tracker · Редактирование матча" if editing_history else "DBD Tracker · Тестовый матч" if demo else "DBD Tracker · Проверка матча"))
        win.configure(bg=theme.BG);theme.dark_titlebar(win)
        compact=win.winfo_screenwidth()<1500
        win.geometry(f"{min(1480,win.winfo_screenwidth()-40)}x{min(810,win.winfo_screenheight()-90)}")
        win.minsize(min(1000,win.winfo_screenwidth()-60),min(500,win.winfo_screenheight()-100))
        win.attributes("-topmost",True)
        mast=ttk.Frame(win,padding=(20,14,20,8));mast.pack(fill="x")
        ttk.Label(mast,text=(L("Матч №{id}").format(id=history["id"]) if editing_history else L("Тестовый матч" if demo else "Проверка матча")),style="Heading.TLabel").pack(side="left")
        if editing_history:ttk.Label(mast,text=history["date"],style="Muted.TLabel").pack(side="right")
        lang=language_of(cfg);map_options=map_choices(lang)
        map_var=tk.StringVar(master=win,value=map_label(history.get("map_id","") if editing_history else map_id,lang))
        map_box=ttk.Combobox(mast,textvariable=map_var,values=list(map_options),state="readonly",width=30)
        map_box.pack(side="right",padx=(8,14))
        map_edited=False
        def map_selected(event=None):
            nonlocal map_edited
            map_edited=True
        map_box.bind("<<ComboboxSelected>>",map_selected)
        def fill_late_map():
            if map_edited or capture_time is None or editing_history or demo or not cfg.get("map_tracking_enabled",True):return
            if map_options.get(map_var.get(),""):return
            detected=phases.map_visit.scoreboard_map(capture_time,overlay.last_verified_map)
            if detected:map_var.set(map_label(detected,lang))
        map_poll=None
        def poll_map():
            nonlocal map_poll
            map_poll=None
            if not win.winfo_exists():return
            fill_late_map()
            if not map_edited and not map_options.get(map_var.get(),""):map_poll=win.after(300,poll_map)
        def stop_map_poll(event):
            if event.widget is win and map_poll is not None:
                try:win.after_cancel(map_poll)
                except tk.TclError:pass
        win.bind("<Destroy>",stop_map_poll,add="+")
        if capture_time is not None:poll_map()
        ttk.Label(mast,text="Карта" if lang=="ru" else "Map",style="Muted.TLabel").pack(side="right")
        ttk.Label(win,text=L("Измени данные участников и сохрани исправления в локальной истории." if editing_history else "Попробуй изменить ники, исходы и перки, затем нажми «Пробное сохранение»." if demo else "Проверь ники, исходы и перки. Исправь нужные поля и нажми «Сохранить»."),style="Muted.TLabel",wraplength=950).pack(anchor="w",padx=20,pady=(0,7))
        if demo:
            tk.Label(win,text=L("ТЕСТОВЫЙ РЕЖИМ: данные не сохраняются и не отправляются в Google Sheets."),bg=theme.UNCERTAIN_BG,fg=theme.UNCERTAIN_TEXT,font=("Segoe UI",10,"bold"),padx=10,pady=5,anchor="w").pack(fill="x",padx=20,pady=(0,8))
        legend=ttk.Frame(win);legend.pack(fill="x",padx=20,pady=(0,8))
        tk.Label(legend,text=L("  НЕ РАСПОЗНАНО  "),bg=theme.MISSING_BG,fg=theme.MISSING_TEXT,font=("Segoe UI",9,"bold"),pady=3).pack(side="left",padx=(0,8))
        tk.Label(legend,text=L("  ПРОВЕРИТЬ  "),bg=theme.UNCERTAIN_BG,fg=theme.UNCERTAIN_TEXT,font=("Segoe UI",9,"bold"),pady=3).pack(side="left",padx=(0,8))
        ttk.Label(legend,text=L("Сохранение доступно всегда. Анонимы сохраняются без ника."),style="Muted.TLabel",wraplength=640).pack(side="left",fill="x",expand=True)
        ttk.Separator(win).pack(fill="x",padx=20)
        # Keep the primary action visible even on shorter displays.
        foot=ttk.Frame(win,padding=(20,10));foot.pack(side="bottom",fill="x")
        body=ttk.Frame(win,padding=(20,0,12,0));body.pack(fill="both",expand=True)
        canvas=tk.Canvas(body,bg=theme.BG,highlightthickness=0,bd=0)
        yscroll=ttk.Scrollbar(body,orient="vertical",command=canvas.yview)
        xscroll=ttk.Scrollbar(body,orient="horizontal",command=canvas.xview)
        canvas.configure(yscrollcommand=yscroll.set,xscrollcommand=xscroll.set)
        body.columnconfigure(0,weight=1);body.rowconfigure(0,weight=1)
        canvas.grid(row=0,column=0,sticky="nsew");yscroll.grid(row=0,column=1,sticky="ns")
        grid=ttk.Frame(canvas,padding=(0,8,6,3))
        viewport=canvas.create_window((0,0),window=grid,anchor="nw")
        def size_grid(event=None):
            required=grid.winfo_reqwidth()
            width=max(canvas.winfo_width(),required)
            if int(float(canvas.itemcget(viewport,"width") or 0))!=width:
                canvas.itemconfigure(viewport,width=width)
            canvas.configure(scrollregion=canvas.bbox("all"))
            if required>canvas.winfo_width():
                xscroll.grid(row=1,column=0,sticky="ew")
            else:
                xscroll.grid_remove()
        canvas.bind("<Configure>",size_grid);grid.bind("<Configure>",size_grid)
        def scroll_review(event):
            # A menu or dropdown owns its own wheel events.
            if isinstance(event.widget,(tk.Listbox,ttk.Combobox)):return
            delta=event.delta or (120 if getattr(event,"num",0)==4 else -120)
            canvas.yview_scroll(-1 if delta>0 else 1,"units")
        win.bind("<MouseWheel>",scroll_review)
        win.bind("<Button-4>",scroll_review);win.bind("<Button-5>",scroll_review)
        def reveal_field(event):
            widget=event.widget
            if not hasattr(widget,"winfo_rooty") or not str(widget).startswith(str(grid)+"."):return
            canvas.update_idletasks()
            y=widget.winfo_rooty()-canvas.winfo_rooty()
            h=widget.winfo_height()
            region=canvas.bbox("all")
            if not region:return
            x=widget.winfo_rootx()-canvas.winfo_rootx()
            w=widget.winfo_width()
            if x<0:canvas.xview_moveto(max(0,(canvas.canvasx(0)+x-8)/max(1,region[2])))
            elif x+w>canvas.winfo_width():
                canvas.xview_moveto(max(0,(canvas.canvasx(0)+x+w-canvas.winfo_width()+8)/max(1,region[2])))
            if y<0:canvas.yview_moveto(max(0,(canvas.canvasy(0)+y-8)/max(1,region[3])))
            elif y+h>canvas.winfo_height():
                canvas.yview_moveto(max(0,(canvas.canvasy(0)+y+h-canvas.winfo_height()+8)/max(1,region[3])))
        win.bind("<FocusIn>",reveal_field,add="+")
        for j,t in enumerate(("Участник" if text_only else "Фрагмент","Персонаж","Ник","Очки","Исход","Статус","Примечание")):
            grid.columnconfigure(j,weight=(2 if j in (1,2) else 1))
            ttk.Label(grid,text=L(t),style="Column.TLabel").grid(row=0,column=j,sticky="w",padx=5,pady=(0,7))
        vals=[]; photos=[]; nick_entries=[]; perk_vars=[]; refresh_rows=[]; first_warning=[]
        refs=None if text_only else (reader.references if reader else PerkReferences())
        im=None if text_only else image.convert("RGB").resize((2048,1148),Image.Resampling.LANCZOS)
        for i,r in enumerate(rows):
            y=298+116*i
            # Horizontal divisions separate players, with a red rule for the killer.
            if i:
                tk.Frame(grid,height=2 if r.role=="killer" else 1,bg=theme.KILLER if r.role=="killer" else theme.LINE).grid(row=3*i,column=0,columnspan=7,sticky="ew",pady=(5,5))
            if text_only:
                # Stored history has no original screenshot; display role instead.
                fragment=tk.Frame(grid,width=155 if compact else 172,height=44,bg=theme.SURFACE)
                fragment.grid(row=3*i+1,column=0,pady=(5,2),padx=4)
                fragment.pack_propagate(False)
                portrait=PortraitLabel(fragment,portraits)
                portrait.show(r.role,r.character);portrait.pack(side="left",padx=(3,0))
                tk.Label(fragment,text=(L(ROLES.get(r.role,"Не определена"))+((" · "+L("Я")) if r.status=="self" else "")),bg=theme.SURFACE,fg=theme.KILLER if r.role=="killer" else theme.SURVIVOR,font=("Segoe UI",9,"bold"),anchor="w",padx=4).pack(side="left",fill="both",expand=True)
            else:
                p=ImageTk.PhotoImage(im.crop((215,y-19,700,y+19)).resize((225 if compact else 280,32)),master=win)
                photos.append(p);ttk.Label(grid,image=p).grid(row=3*i+1,column=0,pady=(5,2),padx=4)
            c=tk.StringVar(master=win,value=character_display_name(r.character,language_of(cfg)));n=tk.StringVar(master=win,value=r.nickname);s=tk.StringVar(master=win,value="" if optional_score(r.score)<0 else str(r.score));st=tk.StringVar(master=win,value=ui_status[r.status])
            if text_only:
                c.trace_add("write",lambda *_,c=c,portrait=portrait,role=r.role:portrait.show(role,c.get()))
            outcome=tk.StringVar(master=win,value=ui_outcomes.get(r.outcome,ui_outcomes["unknown"]) if r.role=="survivor" else "")
            vals.append((c,n,s,st,outcome,r))
            fields={}
            edited=set()
            for j,(key,var,width) in enumerate((("character",c,14 if compact else 18),("nickname",n,14 if compact else 19),("score",s,8)),start=1):
                entry=tk.Entry(grid,textvariable=var,width=width,font=("Segoe UI",10),relief="flat",exportselection=False)
                bind_review_edit_shortcuts(entry)
                entry.grid(row=3*i+1,column=j,padx=4,ipady=3,sticky="ew")
                fields[key]=entry
                if j==2: nick_entries.append(entry)
            wrappers={}
            if r.role=="survivor":
                wrapper=tk.Frame(grid,padx=2,pady=2,bg=theme.BG);wrapper.grid(row=3*i+1,column=4,padx=4,sticky="ew")
                ttk.Combobox(wrapper,textvariable=outcome,values=list(ui_outcomes.values()),state="readonly",width=11).pack(fill="x")
                wrappers["outcome"]=wrapper
            else:
                ttk.Label(grid,text="—").grid(row=3*i+1,column=4)
            wrapper=tk.Frame(grid,padx=2,pady=2,bg=theme.BG);wrapper.grid(row=3*i+1,column=5,padx=4,sticky="ew")
            combo=ttk.Combobox(wrapper,textvariable=st,values=[v for k,v in ui_status.items() if k!="bot"],state="readonly",width=10)
            combo.pack(fill="x")
            wrappers["status"]=wrapper
            # Recalculate auto status when an OCR nickname is corrected;
            # deliberate user status selections are kept.
            manual={"selected":False}
            def on_select(event,manual=manual,st=st,edited=edited):
                manual["selected"]=True
                edited.add("status")
                if st.get()==ui_status["self"]:
                    for _,other_n,_,other_st,_,_ in vals:
                        if other_st is not st and other_st.get()==ui_status["self"]:
                            if editing_history:
                                other_st.set(ui_status["skip"]);other_n.set("")
                            else:other_st.set(ui_status["player"])
                for refresh in refresh_rows:
                    refresh()
            combo.bind("<<ComboboxSelected>>",on_select)
            def on_edit(*_,c=c,n=n,st=st,r=r,manual=manual):
                if not manual["selected"] and r.status!="self":
                    st.set(ui_status[classify(c.get(),n.get(),False,review_nick)])
            c.trace_add("write",on_edit);n.trace_add("write",on_edit)
            note=tk.Label(grid,wraplength=115 if compact else 150,justify="left",font=("Segoe UI",9,"bold"),padx=4,pady=2)
            note.grid(row=3*i+1,column=6,sticky="w")
            def refresh(*_,c=c,n=n,s=s,st=st,outcome=outcome,r=r,fields=fields,wrappers=wrappers,edited=edited,note=note):
                status_key=next((k for k,v in ui_status.items() if v==st.get()),"skip")
                outcome_key=next((k for k,v in ui_outcomes.items() if v==outcome.get()),"unknown")
                warnings=review_field_warnings(r,c.get(),n.get(),s.get(),outcome_key,status_key,edited)
                if sum(v.get()==ui_status["self"] for _,_,_,v,_,_ in vals)==1:
                    warnings.pop("status",None)
                for key,entry in fields.items():
                    set_review_entry_warning(entry,warnings.get(key))
                for key,wrapper in wrappers.items():
                    wrapper.configure(bg=theme.WARNING.get(warnings.get(key),(theme.BG,theme.BG,theme.TEXT))[1])
                labels={k:L(v) for k,v in {"character":"персонаж","nickname":"ник","score":"очки","outcome":"исход","status":"свой игрок"}.items()}
                note.configure(text=L("Проверь: ")+", ".join(labels[k] for k in warnings) if warnings else "OK",
                               fg=theme.MISSING_TEXT if "missing" in warnings.values() else theme.UNCERTAIN_TEXT if warnings else theme.OK,
                               bg=theme.MISSING_BG if "missing" in warnings.values() else theme.UNCERTAIN_BG if warnings else theme.BG)
                return warnings
            def edited_field(*_,key,edited=edited,refresh=refresh):
                edited.add(key)
                refresh()
            for key,var in (("character",c),("nickname",n),("score",s),("outcome",outcome)):
                var.trace_add("write",lambda *args,key=key,callback=edited_field:callback(*args,key=key))
            st.trace_add("write",lambda *_: [callback() for callback in refresh_rows])
            refresh_rows.append(refresh)
            perk_line=ttk.Frame(grid)
            perk_line.grid(row=3*i+2,column=0,columnspan=7,sticky="ew",padx=4,pady=(3,6))
            crop_list=[None]*4 if text_only else perk_crops(im,r.slot)
            variables=[]; refresh_perks=[]
            for j,crop in enumerate(crop_list):
                perk_line.columnconfigure(j,weight=1,uniform="perk")
                cell=ttk.Frame(perk_line);cell.grid(row=0,column=j,padx=(0,8),sticky="ew")
                if text_only:
                    from dbd_tracker.perk_icon_view import PerkSlot
                    tile=PerkSlot(cell,artwork,size=36)
                    tile.pack(side="left",padx=(0,3))
                    tile.show(r.role,r.perks[j])
                    ranked=[]
                else:
                    icon=ImageTk.PhotoImage(crop.resize((48,48),Image.Resampling.LANCZOS),master=win);photos.append(icon)
                    ttk.Label(cell,image=icon).pack(side="left",padx=(0,3))
                    accepted,ranked=refs.suggest(crop,r.role)
                value=r.perks[j]
                var=tk.StringVar(master=win,value=L(PERK_UNKNOWN) if value is None else L(PERK_EMPTY) if value=="" else perk_display_name(value,language_of(cfg)))
                if text_only:
                    var.trace_add("write",lambda *_,tile=tile,var=var,role=r.role:tile.show(role,canonical_perk(var.get(),role)))
                preferred=[perk_display_name(name,language_of(cfg)) for name,score in ranked]
                choices=list(dict.fromkeys(preferred+[L(PERK_UNKNOWN),L(PERK_EMPTY)]+sorted({perk_display_name(unified_perk_name(p),language_of(cfg)) for p in PERK_NAMES.get(r.role,[])},key=str.casefold)))
                field,entry=make_perk_picker(cell,var,choices,13 if compact else 19,tk,ttk,L("Нет совпадений"),r.role)
                field.pack(side="left",fill="x",expand=True)
                flag=tk.Label(cell,text="?" if value is None else "✓",font=("Segoe UI",10,"bold"),
                              fg=theme.MISSING_TEXT if value is None else theme.OK,bg=theme.BG)
                flag.pack(side="left",padx=3)
                def flag_edit(*_,var=var,flag=flag,role=r.role,entry=entry,variables=variables):
                    name=canonical_perk(var.get(),role)
                    known=bool(var.get().strip()) and name is not None
                    duplicate=bool(name) and sum(canonical_perk(v.get(),role)==name for v,_,_ in variables)>1
                    warning="uncertain" if duplicate else None if known else "missing"
                    set_review_entry_warning(entry,warning)
                    flag.configure(text="!" if warning else "✓",fg=theme.WARNING.get(warning,(theme.BG,theme.BORDER,theme.OK))[2],
                                   bg=theme.WARNING.get(warning,(theme.BG,theme.BORDER,theme.OK))[0],padx=3)
                refresh_perks.append(flag_edit)
                var.trace_add("write",lambda *_,callbacks=refresh_perks:[callback() for callback in callbacks])
                if value is None: first_warning.append(entry)
                variables.append((var,crop,value))
            for flag_edit in refresh_perks:
                flag_edit()
            perk_vars.append(variables)
        for refresh in refresh_rows:
            refresh()
        win.photos=photos
        def cancel():
            win.destroy()
            if editing_history:
                history["closed"]()
            else:finish(L("Тестовый матч закрыт. Данные не сохранены." if demo else "Матч отменён. Можно повторить F9."),demo)
        def commit(event=None):
            out=[];learning=[]
            for (c,n,s,st,outcome,r),variables in zip(vals,perk_vars):
                st_key=next((k for k,v in ui_status.items() if v==st.get()),"player")
                character=canonical_character(c.get().strip())
                nickname=n.get().strip()
                st_key=review_status(character,nickname,st_key,review_nick)
                out_key=next((k for k,v in ui_outcomes.items() if v==outcome.get()),"unknown")
                perks=normalize_perks([canonical_perk(var.get(),r.role) if var.get().strip() else None for var,_,_ in variables],r.role)
                for name,(var,crop,initial) in zip(perks,variables):
                    # Only learn explicit corrections, not automatic guesses.
                    if not text_only and name and name!=initial:
                        learning.append((r.role,name,scoreboard_feature(crop)))
                out.append(Row(r.slot,character,nickname,r.role,optional_score(s.get()),st_key,r.confidence,False,"",out_key,perks))
            # No validation dialog here: empty scores, character names and
            # ambiguous own row do not prevent saving valid encounters.
            if editing_history:
                try:
                    store.edit_match(history["id"],out,cfg["my_nickname"],map_id=map_options.get(map_var.get(),""))
                except (ValueError,sqlite3.Error) as exc:
                    notify("history_error")
                    messagebox.showerror("DBD Tracker",L(str(exc)),parent=win)
                    return "break"
                win.destroy()
                history["saved"]()
                return "break"
            fill_late_map()
            selected_map=map_options.get(map_var.get(),"")
            win.destroy()
            if not demo:root.iconify()
            dispatch_review(out,learning,cfg["my_nickname"],demo,lambda rows,learning:start_save(rows,learning,timeline_id,selected_map),
                            lambda:finish(L("Тест завершён. Данные не сохранены.")))
            return "break"
        ttk.Button(foot,text=L("Пробное сохранение (Ctrl+Enter)" if demo else "Сохранить (Ctrl+Enter)"),command=commit,style="Accent.TButton").pack(side="right")
        ttk.Button(foot,text=L("Отмена"),command=cancel).pack(side="right",padx=(0,10))
        win.bind("<Control-Return>",commit)
        win.bind("<Escape>",lambda event:cancel())
        win.protocol("WM_DELETE_WINDOW",cancel)
        win.update_idletasks();size_grid();win.lift();win.focus_force()
        if editing_history:win.grab_set()
        first_suspicious=next((i for i,r in enumerate(rows) if r.uncertain and r.status=="player"),None)
        if first_suspicious is not None:
            nick_entries[first_suspicious].focus_set()
        elif first_warning:
            first_warning[0].focus_set()
        elif nick_entries:
            nick_entries[0].focus_set()
    def open_demo():
        if busy.is_set():
            messagebox.showinfo("DBD Tracker",L("Дождись завершения текущей операции."),parent=root)
            return
        busy.set()
        status.set(L("Открыт тестовый матч. Игра не требуется."))
        try:
            review(None,demo_match(cfg["my_nickname"]),demo=True)
        except Exception as exc:
            finish(L("Ошибка открытия тестового матча: ")+str(exc),False)
    def open_history(preferred=None):
        nonlocal history_window
        if history_window is not None and history_window.winfo_exists():
            if preferred is None:refresh_history()
            else:history_window.focus_match(preferred)
            workspace.show("history",history_window);return
        win=theme.page_window(workspace.content,L("DBD Tracker · История матчей"),(1040,680),(740,430),True)
        layout=ttk.Frame(win,padding=20);layout.pack(fill="both",expand=True)
        header=ttk.Frame(layout);header.pack(fill="x")
        ttk.Label(header,text=L("История матчей"),style="Heading.TLabel").pack(side="left")
        count=tk.StringVar(master=win)
        ttk.Label(header,textvariable=count,style="Muted.TLabel").pack(side="right")
        toolbar=ttk.Frame(layout);toolbar.pack(fill="x",pady=(14,10))
        role_options={"":L("Все роли"),"survivor":L(ROLES["survivor"]),"killer":L(ROLES["killer"]),"unknown":L(ROLES["unknown"])}
        chosen_role=tk.StringVar(master=win,value=role_options[""])
        role_select=ttk.Combobox(toolbar,values=list(role_options.values()),textvariable=chosen_role,state="readonly",width=17)
        role_select.pack(side="left",padx=(0,12))
        ttk.Label(toolbar,text=L("Поиск"),style="Muted.TLabel").pack(side="left",padx=(0,8))
        query=tk.StringVar(master=win)
        from dbd_tracker.ui_controls import search_field
        search_box,search=search_field(toolbar,query,L("Очистить"),30)
        search_box.pack(side="left",fill="x",expand=True)
        ttk.Label(layout,text=L("По номеру, дате, нику или персонажу"),style="Muted.TLabel").pack(anchor="w",pady=(0,8))
        foot=ttk.Frame(layout);foot.pack(side="bottom",fill="x",pady=(12,0))
        message=tk.StringVar(master=win,value=L("Выбери матч, чтобы открыть его участников и перки."))
        ttk.Label(layout,textvariable=message,style="Muted.TLabel",wraplength=880).pack(side="bottom",anchor="w",fill="x",pady=(8,0))
        nav=ttk.Frame(layout);nav.pack(side="bottom",fill="x",pady=(8,0))
        page_text=tk.StringVar(master=win)
        ttk.Label(nav,textvariable=page_text,style="Muted.TLabel").pack(side="left")
        table=ttk.Frame(layout);table.pack(fill="both",expand=True)
        columns=("id","date","role","character","map","score","result","outcomes")
        tree=ttk.Treeview(table,columns=columns,show="headings",selectmode="browse")
        pictures=PortraitRows(tree,portraits)
        labels=(("№",50,"center"),("Дата",145,"w"),("Моя роль",115,"w"),("Мой персонаж",165,"w"),("Карта" if language_of(cfg)=="ru" else "Map",145,"w"),("Очки",85,"e"),("Мой итог",120,"w"),("Исходы",78,"center"))
        for key,(label,width,anchor) in zip(columns,labels):
            tree.heading(key,text=L(label),anchor=anchor)
            tree.column(key,width=width,minwidth=min(width,60),anchor=anchor,stretch=key in ("date","character","result"))
        tree.tag_configure("even",background=theme.SURFACE)
        tree.tag_configure("odd",background=theme.BG)
        vs=ttk.Scrollbar(table,orient="vertical",command=tree.yview)
        hs=ttk.Scrollbar(table,orient="horizontal",command=tree.xview)
        tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
        table.columnconfigure(0,weight=1);table.rowconfigure(0,weight=1)
        tree.grid(row=0,column=0,sticky="nsew");vs.grid(row=0,column=1,sticky="ns");hs.grid(row=1,column=0,sticky="ew")
        page_size=100
        state={"page":0,"matches":[],"after":None}
        def selection():
            sel=tree.selection()
            return int(sel[0]) if sel else None
        def enable_actions(event=None):
            setting="normal" if selection() is not None else "disabled"
            edit_button.configure(state=setting);delete_button.configure(state=setting);timeline_button.configure(state=setting);player_button.configure(state=setting)
        def render(preferred=None):
            previous=selection() if preferred is None else preferred
            total=len(state["matches"])
            pages=max(1,(total+page_size-1)//page_size)
            state["page"]=min(max(0,state["page"]),pages-1)
            start=state["page"]*page_size
            tree.delete(*tree.get_children());pictures.clear()
            for i,m in enumerate(state["matches"][start:start+page_size]):
                tree.insert("","end",iid=str(m.id),image=pictures.image(m.role,m.character),values=(m.id,local_datetime(m.date),L(ROLES.get(m.role,"Не определена")),character_display_name(m.character,language_of(cfg)),map_label(m.map_id,language_of(cfg)),f"{m.score:,}".replace(","," ") if m.score>=0 else "",L(history_outcome(m)),f"{m.known}/4" if m.known else ""),tags=("odd" if i%2 else "even",))
            if previous is not None and tree.exists(str(previous)):
                tree.selection_set(str(previous));tree.see(str(previous));tree.focus(str(previous))
            count.set(L("Матчей: {count}").format(count=total))
            page_text.set(L("Страница {page} из {pages}").format(page=state["page"]+1,pages=pages))
            back.configure(state="normal" if state["page"]>0 else "disabled")
            next_page.configure(state="normal" if state["page"]+1<pages else "disabled")
            message.set(L("Выбери матч, чтобы открыть его участников и перки." if total else "Матчи не найдены."))
            enable_actions()
        def refresh(reset=False, preferred=None):
            if state["after"] is not None:
                win.after_cancel(state["after"]);state["after"]=None
            if reset:state["page"]=0
            role=next((k for k,v in role_options.items() if v==chosen_role.get()),"")
            state["matches"]=store.list_matches(role,query.get())
            render(preferred)
        def filter_soon(*_):
            if state["after"] is not None:win.after_cancel(state["after"])
            def apply():
                state["after"]=None;refresh(True)
            state["after"]=win.after(180,apply)
        query.trace_add("write",filter_soon)
        role_select.bind("<<ComboboxSelected>>",lambda _:refresh(True))
        def turn(delta):
            state["page"]+=delta;render()
        next_page=ttk.Button(nav,text=L("Далее ›"),style="Toolbar.TButton",command=lambda:turn(1))
        next_page.pack(side="right")
        back=ttk.Button(nav,text=L("‹ Назад"),style="Toolbar.TButton",command=lambda:turn(-1))
        back.pack(side="right",padx=(0,8))
        def updated(mid,notice):
            # History mutations are local; CSVs remain a derived export.
            try:store.export(DATA,language_of(cfg))
            except (OSError,sqlite3.Error) as exc:notice+=" "+L("CSV не обновлён: ")+str(exc);notify("csv_error")
            refresh(preferred=mid)
            refresh_personal_stats();refresh_players();refresh_perk_analysis();refresh_characters();refresh_overview();refresh_history()
            message.set(notice)
        def edit(event=None):
            mid=selection()
            if mid is not None:edit_player_match(mid,win)
        def delete(event=None):
            mid=selection()
            if mid is None:return
            if busy.is_set():
                messagebox.showinfo("DBD Tracker",L("Дождись завершения текущей операции."),parent=win);return
            busy.set()
            try:
                if not messagebox.askyesno(L("Удалить матч"),L("Удалить матч №{id} и всех его участников из локальной истории? Это действие нельзя отменить. При следующей синхронизации Google Sheets запись также исчезнет, если история не пуста.").format(id=mid),parent=win):return
                store.delete_match(mid)
                notify("match_deleted")
                updated(mid,L("Матч удалён из локальной истории."))
            except (ValueError,sqlite3.Error) as exc:
                notify("history_error")
                messagebox.showerror("DBD Tracker",L(str(exc)),parent=win)
            finally:
                busy.clear()
        def on_destroy(event):
            if event.widget is win and state["after"] is not None:
                win.after_cancel(state["after"]);state["after"]=None
        win.bind("<Destroy>",on_destroy)
        edit_button=ttk.Button(foot,text=L("Открыть и изменить"),command=edit,style="Accent.TButton");edit_button.pack(side="right")
        def show_timeline():
            mid=selection()
            if mid is not None:
                show_history_timeline(mid)
        timeline_button=ttk.Button(foot,text="Хронология" if language_of(cfg)=="ru" else "Timeline",command=show_timeline);timeline_button.pack(side="right",padx=(0,10))
        delete_button=ttk.Button(foot,text=L("Удалить матч"),command=delete);delete_button.pack(side="right",padx=(0,10))
        player_button=ttk.Menubutton(foot,text="Игроки матча" if language_of(cfg)=="ru" else "Match players")
        player_menu=tk.Menu(player_button,tearoff=False)
        def fill_players():
            player_menu.delete(0,"end")
            mid=selection()
            if mid is None:return
            try:_,rows=store.load_match(mid,cfg["my_nickname"])
            except (ValueError,sqlite3.Error):return
            for row in rows:
                if row.status=="player" and row.nickname.strip():
                    player_menu.add_command(label=f"{row.nickname} · {character_display_name(row.character,language_of(cfg))}",
                        command=lambda slot=row.slot:open_player_encounter(mid,slot))
            if player_menu.index("end") is None:
                player_menu.add_command(label="Нет записанных игроков" if language_of(cfg)=="ru" else "No named players",state="disabled")
        player_menu.configure(postcommand=fill_players);player_button.configure(menu=player_menu)
        player_button.pack(side="right",padx=(0,10))
        tree.bind("<<TreeviewSelect>>",enable_actions)
        tree.bind("<Double-1>",lambda event:edit() if tree.identify_row(event.y) else None)
        tree.bind("<Return>",edit);tree.bind("<Delete>",delete)
        def focus_match(mid):
            chosen_role.set(role_options[""]);query.set("")
            refresh(True)
            index=next((i for i,m in enumerate(state["matches"]) if m.id==mid),None)
            if index is not None:
                state["page"]=index//page_size;render(mid)
        win.refresh_history=refresh
        win.focus_match=focus_match
        try:
            if preferred is None:refresh()
            else:focus_match(preferred)
        except (sqlite3.Error,tk.TclError) as exc:
            win.destroy()
            messagebox.showerror("DBD Tracker",str(exc),parent=root);return
        history_window=win
        workspace.show("history",win);search.focus_set()
    # Navigation and commands share a single registry; secondary actions stay
    # accessible from the menu without crowding the main workspace.
    workspace.add_nav("overview","Обзор",open_overview_page,("overview","home","главная"),"Ctrl+1")
    workspace.add_nav("statistics","Моя статистика",open_personal_stats,("statistics","stats"),"Ctrl+2")
    workspace.add_nav("history","История матчей",open_history,("history","matches"),"Ctrl+3")
    workspace.add_nav("players","Игроки",open_players_window,("players","ник"),"Ctrl+4")
    workspace.add_nav("graph","Граф знакомств",open_graph_window,("graph","network","связи"),"Ctrl+9")
    workspace.add_nav("characters","Персонажи",open_characters_window,("characters","killer","survivor"),"Ctrl+5")
    workspace.add_nav("perks","Перки и билды",open_perk_window,("perks","builds"),"Ctrl+6")
    workspace.add_nav("overlays","Оверлеи",open_overlay_page,("overlays","maps","карты","час"),"Ctrl+7")
    workspace.add_nav("live_timeline","Журнал матча",open_live_timeline_window,("live timeline","diagnostics","хронология","журнал"),"Ctrl+8")
    workspace.add_tool("sessions","Игровые сессии",open_sessions_window,("sessions","сессии","игровой вечер"),visible=False)
    workspace.add_tool("matchups","Против убийц",open_matchups_window,("matchups","killers","убийцы","маньяки"),visible=False)
    workspace.add_tool("map_stats","Статистика карт",open_map_stats,("maps","карты","map stats"),visible=False)
    workspace.add_tool("heatmap","Тепловая карта",open_heatmap_window,("heatmap","игровые часы"),visible=False)
    workspace.add_tool("demo","Тестовый матч",open_demo,("demo","test"))
    workspace.add_tool("diagnostics","Диагностика",open_diagnostics,("performance","cpu","производительность","diagnostics"))
    workspace.add_tool("settings","Настройки",edit_settings,("settings","preferences"))
    workspace.add_tool("csv","Открыть CSV",lambda:os.startfile(str(DATA)),("export","csv"),visible=False)
    workspace.add_tool("references","Эталоны перков",reference_import,("references","import"),visible=False)
    workspace.add_tool("perk_icons","Импорт изображений",import_perk_icons,("perk icons","import artwork","иконки"),visible=False)
    workspace.add_tool("google","Google Sheets",manual_sync,("sync","синхронизация"),visible=False)
    workspace.add_tool("setup","Первичная настройка",lambda:edit_settings(True),("setup","wizard","onboarding","первый запуск"),visible=False)
    workspace.add_tool("updates","Обновления",lambda:check_updates(True),("update","version"),visible=False)
    workspace.install_updates(lambda:check_updates(True))
    open_overview_page()
    def recognize(image,automatic=False):
        nonlocal reader
        if stop.is_set():return
        started=time.perf_counter()
        try:
            if reader is None: reader=Reader(cfg)
            rows=reader.read(image)
            if not automatic:screen_monitor.inbox.remember_manual(image)
            events.put(("recognized",reader.review_image,rows,automatic,reader.layout_verified))
            reader.review_image=None
        except Exception as exc:
            if automatic:events.put(("auto_recognition_failed",))
            events.put(("notice","recognition_error"))
            events.put(("complete",L("Ошибка распознавания: ")+L(str(exc)),False))
        finally:captures.monitor.scan("scoreboard",(time.perf_counter()-started)*1000)
    def hotkey_loop():
        u=ctypes.windll.user32
        if not u.RegisterHotKey(None,1,0x4000,0x78): # MOD_NOREPEAT, VK_F9
            events.put(("notice","f9_error"))
            events.put(("complete",L("Не удалось зарегистрировать F9. Возможно, клавиша уже занята."),False))
            return
        overlay_key=bool(u.RegisterHotKey(None,2,0x4000,0x79)) # F10
        if not overlay_key:events.put(("overlay_key_error",))
        msg=wintypes.MSG()
        try:
            for msg in hotkey_messages(u,stop,msg):
                if msg.message==0x0312 and msg.wParam==1:
                    if manual_capture_lock.acquire(blocking=False):
                        try:threading.Thread(target=capture_worker,daemon=True,name="dbd-f9-capture").start()
                        except RuntimeError as exc:
                            manual_capture_lock.release()
                            events.put(("manual_capture_error",str(exc)))
                elif msg.message==0x0312 and msg.wParam==2:
                    events.put(("overlay_toggle",))
        finally:
            u.UnregisterHotKey(None,1)
            if overlay_key:u.UnregisterHotKey(None,2)
    def capture_worker():
        if stop.is_set():
            manual_capture_lock.release();return
        started=time.perf_counter()
        try:
            from dbd_tracker.auto_record import ScoreboardSnapshot
            at=time.monotonic()
            image=game_frame()
            captures.monitor.capture("scoreboard",True,(time.perf_counter()-started)*1000)
            map_id=phases.map_visit.at_capture(at) if cfg.get("map_tracking_enabled",True) else ""
            screen_monitor.inbox.offer_manual(ScoreboardSnapshot(image,at,map_id))
            events.put(("manual_captured",))
        except Exception as exc:events.put(("manual_capture_error",str(exc)))
        finally:manual_capture_lock.release()
    capture_map=""
    capture_at=None
    capture_automatic=False
    capture_snapshot=None
    dispatching=""
    pending_map_saves=[]
    def backfill_maps():
        if not cfg.get("map_tracking_enabled",True):
            pending_map_saves.clear();return
        if busy.is_set():return
        changed=False
        for item in tuple(pending_map_saves):
            at,fingerprint=item
            if time.monotonic()-at>180:
                pending_map_saves.remove(item);continue
            detected=phases.map_visit.at_capture(at)
            if not detected:continue
            try:found,updated=store.fill_detected_map(fingerprint,detected)
            except sqlite3.Error:continue
            if found:pending_map_saves.remove(item)
            changed=changed or updated
        if changed:
            try:store.export(DATA,language_of(cfg))
            except (OSError,sqlite3.Error):pass
            refresh_history();refresh_overview();refresh_personal_stats()
    last_health=0.
    ui_heartbeat=time.monotonic()
    def watch_ui():
        warned=False
        while not stop.wait(5):
            lag=time.monotonic()-ui_heartbeat
            if lag>=15 and not warned:
                runtime_log.warning("UI heartbeat delayed %.1fs ui_busy=%s",lag,busy.is_set())
                warned=True
            elif lag<15 and warned:
                runtime_log.info("UI heartbeat restored")
                warned=False
    if preview_driver is None:threading.Thread(target=watch_ui,daemon=True,name="dbd-ui-watch").start()
    def pump_once():
        nonlocal last_health,ui_heartbeat
        nonlocal update_checking,catalog_checking,pending_update,capture_map,capture_at,update_tag,capture_automatic,capture_snapshot,dispatching
        if stop.is_set():captures.close();return
        captures.prune()
        now=time.monotonic();ui_heartbeat=now
        if now-last_health>=30:
            last_health=now
            runtime_log.info("heartbeat phase=%s ui_busy=%s queue=%s native=%s shared=%s",
                             phases.current(),busy.is_set(),events.qsize(),captures.stats()["native_grabs"],captures.stats()["shared_grabs"])
        try:
            # Never starve the Tk scheduler with an endless producer queue.
            deadline=time.monotonic()+.025
            for _ in range(64):
                if time.monotonic()>=deadline:break
                e=events.get_nowait()
                dispatching=e[0]
                if e[0]=="capture_request":
                    capture_automatic=e[1]
                    capture_snapshot=e[2]
                    capture_at=capture_snapshot.at if capture_snapshot else time.monotonic()
                    capture_map=capture_snapshot.map_id if capture_snapshot and cfg.get("map_tracking_enabled",True) else ""
                    if cfg.get("map_tracking_enabled",True):
                        # Snapshot verified OCR before finish_match hides/resets the overlay.
                        capture_map=phases.map_visit.scoreboard_map(capture_at,overlay.last_verified_map) or capture_map
                    # Clear live overlays only for a recently captured result.
                    # A queued old result must not dismantle the live
                    # overlays of a later trial.
                    if not capture_snapshot or (time.monotonic()-capture_at<15 and phases.current() not in ("loading","lobby","menu","match")):
                        overlay.finish_match()
                        timers.finish_match()
                        streamers.finish_match()
                    # Both manual and automatic requests retain their exact
                    # image before the UI becomes available.
                    events.put(("image",capture_snapshot.image,capture_automatic))
                elif e[0]=="manual_captured":
                    status.set(L("Кадр F9 получен. Ожидает распознавания."))
                elif e[0]=="manual_capture_error":
                    notify("capture_error");status.set(L("Ошибка захвата F9: ")+e[1][:200])
                elif e[0]=="scoreboard_seen":
                    if cfg.get("map_tracking_enabled",True):phases.map_visit.observe("results",None,e[1])
                elif e[0]=="map_evidence":
                    if cfg.get("map_tracking_enabled",True):
                        phases.map_visit.note_map(e[1],e[2],confirmed=e[3])
                elif e[0]=="auto_recognition_failed":
                    if capture_automatic and capture_snapshot:screen_monitor.inbox.retry(capture_snapshot,time.monotonic())
                elif e[0]=="overlay_toggle":
                    overlay.toggle_visibility();timers.toggle_visibility();streamers.toggle_visibility()
                elif e[0]=="overlay_key_error":
                    status.set(L("F10 недоступна: клавиша занята."));notify("f10_error")
                elif e[0]=="image":
                    status.set(L("Распознавание... Можно выйти из итоговой таблицы."))
                    threading.Thread(target=recognize,args=(e[1],e[2]),daemon=True).start()
                elif e[0]=="recognized":
                    rows=e[2]
                    automatic,layout_verified=e[3:5]
                    if cfg.get("map_tracking_enabled",True):
                        phases.map_visit.observe("results",None,capture_at)
                        # A banner OCR job can finish during scoreboard OCR.
                        capture_map=phases.map_visit.scoreboard_map(capture_at,overlay.last_verified_map) or capture_map
                    timeline_id=None
                    if cfg.get("timeline_enabled",False) and len(rows)==5 and timeline.recorder.started<=capture_at and timeline.recorder.last<=capture_at:
                        try:
                            intro=timeline.recorder.intro
                            session=timeline.recorder.id
                            timeline_id=timeline.freeze(capture_at)
                            if not capture_map and cfg.get("map_tracking_enabled",True) and session and session==timeline_id and intro:
                                from dbd_tracker.map_stats import canonical_map_id
                                capture_map=canonical_map_id(intro[0])
                        except sqlite3.Error as exc:timeline.error=str(exc)[:160]
                    if automatic and auto_record_ready(rows,cfg["my_nickname"],layout_verified):
                        if not capture_map and cfg.get("map_tracking_enabled",True):
                            normalized,_=normalize_submission(rows,cfg["my_nickname"])
                            pending_map_saves.append((capture_at,signature(normalized)))
                            del pending_map_saves[:-8]
                        start_save(rows,timeline_id=timeline_id,map_id=capture_map)
                    else:
                        review(e[1],rows,timeline_id=timeline_id,map_id=capture_map,capture_time=capture_at)
                elif e[0]=="notice":
                    notify(e[1])
                elif e[0]=="catalog":
                    catalog_checking=False
                    _,revision,changed,manual=e
                    ru=language_of(cfg)=="ru"
                    if revision is None:
                        catalog_status.set("Проверка не удалась. Сохранён текущий каталог." if ru else "Check failed. Current catalog retained.")
                        if manual:notify("catalog_error")
                    elif revision>CATALOG["revision"]:
                        catalog_status.set(f"Редакция {revision} готова. Применится при следующем запуске." if ru else f"Revision {revision} ready. Applied next launch.")
                        if changed or manual:notify("catalog_updated")
                    else:
                        catalog_status.set("Каталог актуален." if ru else "Catalog is up to date.")
                        if manual:notify("catalog_current")
                elif e[0]=="update":
                    update_checking=False
                    workspace.set_update_checking(False)
                    _,tag,error,manual=e
                    if error:
                        notify("update_error")
                        if manual:status.set(L("Обновление не удалось: ")+error[:220])
                    elif tag:
                        version=tag.tag if FROZEN else tag
                        notify("update_available",version=version)
                        if manual:pending_update=tag
                    elif manual:
                        notify("update_current");status.set(L("Установлена последняя версия."))
                elif e[0]=="installer_ready":
                    update_tag=e[1]
                    notify("update_ready")
                    stop.set();root.quit()
                    return
                elif e[0]=="installer_error":
                    busy.clear()
                    status.set(L("Обновление не удалось: ")+e[1][:220]);notify("update_error")
                elif e[0]=="sync_prepared":
                    busy.clear()
                    if not e[1]:status.set(L("Синхронизация не удалась. ")+e[2])
                elif e[0]=="sync_complete":
                    if not busy.is_set():status.set(e[1])
                elif e[0]=="complete":
                    finish(e[1],e[2])
                    if not e[2] and not capture_automatic:
                        root.deiconify()
                    capture_automatic=False;capture_snapshot=None
        except queue.Empty:
            pass
        backfill_maps()
        # Capturing the screen never waits for the GUI. Only presenting or
        # saving its retained snapshot waits until the current operation ends.
        if not busy.is_set() and root.grab_current() is None:
            with capture_lock:
                if not busy.is_set():
                    request=screen_monitor.inbox.claim_request(cfg.get("auto_record_matches",True))
                    if request:
                        automatic,snapshot=request
                        busy.set()
                        events.put(("capture_request",automatic,snapshot))
        dispatching=""
        offer_update()

    def pump():
        nonlocal capture_snapshot,capture_automatic,dispatching
        try:pump_once()
        except Exception as exc:
            # A single Tk callback/recognition error must not permanently
            # stop the queue and silently disable both capture paths.
            if dispatching in ("capture_request","image","recognized","auto_recognition_failed"):
                if capture_snapshot and capture_automatic:screen_monitor.inbox.retry(capture_snapshot,time.monotonic())
                capture_snapshot=None;capture_automatic=False;busy.clear()
            runtime_log.warning("UI dispatch %s interrupted (%s)",dispatching,type(exc).__name__)
            status.set(L("Ошибка обработки: ")+str(exc)[:200])
            dispatching=""
        finally:
            if not stop.is_set():root.after(100,pump)
    if preview_driver is not None:
        try:
            root.update_idletasks()
            preview_driver(root,open_demo,edit_settings)
        finally:
            shutdown_gui(root,stop,(overlay,timers,streamers,timeline,phases,screen_monitor,captures))
        return None
    try:store.export(DATA,language_of(cfg))
    except (OSError,sqlite3.Error) as exc:status.set(L("CSV не обновлён: ")+str(exc));notify("csv_error")
    hotkey_worker=threading.Thread(target=hotkey_loop,daemon=True,name="dbd-hotkeys")
    hotkey_worker.start()
    root.after(100,pump)
    phases.start();overlay.start();timers.start();streamers.start();timeline.start();screen_monitor.start()
    if first_demo:root.after(400,open_demo)
    if cfg.get("spreadsheet_id") and cfg.get("auto_sync_google",False):
        root.after(400,manual_sync)
    if cfg.get("auto_check_updates",True):root.after(1500,check_updates)
    root.after(2500,periodic_catalog)
    root.protocol("WM_DELETE_WINDOW",root.quit)
    try:
        root.mainloop()
    finally:
        shutdown_gui(root,stop,(overlay,timers,streamers,timeline,phases,screen_monitor,captures))
        hotkey_worker.join(timeout=.25)
    return update_tag

def offer_portable_import():
    """Only on a new installed profile; never merge or replace existing history."""
    if CONFIG.exists() or (DATA/"dbd.sqlite").exists():
        return True
    import tkinter as tk
    from tkinter import filedialog,messagebox
    from scripts.migrate import migrate
    root=tk.Tk();root.withdraw()
    try:
        ru=(ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff)==0x19
        tr=lambda r,e:r if ru else e
        title="DBD Tracker"
        if not messagebox.askyesno(title,tr(
            "Раньше пользовался переносимой версией DBD Tracker? Закрой её и выбери старую папку, чтобы перенести данные.",
            "Used the portable version before? Close it and choose its old folder to copy your data.",
        ),parent=root):
            return True
        while True:
            path=filedialog.askdirectory(parent=root,title=tr("Старая папка DBD Tracker","Previous DBD Tracker folder"),mustexist=True)
            if not path:return False
            try:
                matches,_=migrate(path,APP_HOME)
            except (OSError,ValueError,sqlite3.Error) as exc:
                messagebox.showerror(title,str(exc),parent=root)
                continue
            messagebox.showinfo(title,tr(f"Перенесено матчей: {matches}. Оригиналы сохранены.",
                                         f"Copied {matches} matches. Original files are unchanged."),parent=root)
            return True
    finally:
        root.destroy()


def main():
    p=argparse.ArgumentParser(description="Local DBD encounter tracker")
    p.add_argument("--image",type=Path,help="Recognize a saved screenshot without writing history")
    p.add_argument("--sync",action="store_true",help="Export and synchronize the local database")
    p.add_argument("--version",action="version",version=VERSION)
    p.add_argument("--import-perks",type=Path,help="Import local perk reference PNGs/ZIP without changing the game")
    p.add_argument("--self-test",action="store_true",help="Initialize the OCR engine without using game data")
    args=p.parse_args()
    if args.import_perks:
        refs=PerkReferences();added,unmapped=refs.import_pack(args.import_perks)
        print(f"Эталонов: {refs.count()}; добавлено вариантов: {added}; не сопоставлено файлов: {unmapped}")
        return
    if args.self_test:
        try:
            reader=Reader(dict(DEFAULT_CONFIG))
            # Exercise inference as well as native library and model initialization.
            reader.ocr(np.zeros((48,160,3),dtype=np.uint8),use_cls=False)
            if FROZEN:
                import tkinter as tk
                from PIL import ImageTk
                root=tk.Tk();root.withdraw()
                try:
                    theme.apply_theme(root)
                    logo=ImageTk.PhotoImage(Image.open(ROOT/"assets"/"logo.png"),master=root)
                    theme.set_app_icon(root,logo,ROOT/"assets"/"logo.ico")
                    root.update_idletasks()
                finally:root.destroy()
        except Exception as exc:
            if sys.stderr is not None:print(f"OCR initialization failed: {exc}",file=sys.stderr)
            raise SystemExit(1)
        print("OCR initialization OK")
        return
    if args.image or args.sync:
        cfg=config(require_nick=True)
    if args.image:
        rows=Reader(cfg).read(Image.open(args.image))
        print(json.dumps([asdict(r) for r in rows],ensure_ascii=False,indent=2))
        return
    if args.sync:
        store=Store(DATA/"dbd.sqlite")
        store.export(DATA,language_of(cfg)); print(sync_google(store,cfg));return
    if sys.platform!="win32":
        raise SystemExit("GUI is supported on Windows.")
    # One GUI instance per data directory. Prevent competing hotkeys/writes.
    from ctypes import wintypes
    kernel=ctypes.windll.kernel32
    kernel.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
    kernel.CreateMutexW.restype=wintypes.HANDLE
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    kernel.GetLastError.restype=wintypes.DWORD
    mutex=kernel.CreateMutexW(None,False,"Local\\DBDTracker-"+hashlib.sha256(str(APP_HOME).casefold().encode()).hexdigest()[:24])
    error=kernel.GetLastError()
    if not mutex:raise OSError("Could not create instance lock.")
    installed_mutex=None
    try:
        if error==183:
            raise RuntimeError("DBD Tracker уже запущен / already running.")
        if FROZEN:
            installed_mutex=kernel.CreateMutexW(None,False,"Local\\DBDTrackerInstalled")
            if not installed_mutex or kernel.GetLastError()==183:
                raise RuntimeError("DBD Tracker already running.")
            if not offer_portable_import():return
        cfg=config(require_nick=False)
        update_tag=run_gui(cfg,Store(DATA/"dbd.sqlite"))
    finally:
        if installed_mutex:kernel.CloseHandle(installed_mutex)
        kernel.CloseHandle(mutex)
    if update_tag:
        if FROZEN:
            # Release the app mutex before the installer tries to replace files.
            ctypes.windll.kernel32.SetDllDirectoryW(None)
            env={**os.environ,"PYINSTALLER_RESET_ENVIRONMENT":"1"}
            subprocess.Popen([str(update_tag),"/SILENT","/NORESTART","/restarttracker=1"],
                             cwd=update_tag.parent,env=env)
        else:
            python=Path(sys.executable).with_name("python.exe")
            subprocess.Popen([str(python if python.is_file() else sys.executable),
                              str(ROOT/"scripts"/"update_app.py"),update_tag],
                             cwd=ROOT,creationflags=subprocess.CREATE_NEW_CONSOLE)

def run_cli():
    try:
        main()
    except Exception as exc:
        if sys.platform=="win32" and len(sys.argv)==1:
            import tkinter as tk
            from tkinter import messagebox
            root=tk.Tk();root.withdraw()
            messagebox.showerror("DBD Tracker",str(exc))
            root.destroy()
            sys.exit(1)
        raise


if __name__=="__main__":
    run_cli()
