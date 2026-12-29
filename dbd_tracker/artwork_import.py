"""User-initiated browser download and local artwork import.

No automated requests to NightLight, no game-directory access and no archive
extraction. Only a new or changed Default Icons ZIP can trigger auto-import.
"""
from pathlib import Path
import os
import queue
import re
import sys
import threading
import time
import webbrowser
import zipfile

from dbd_tracker.perk_icons import PerkArtwork
from dbd_tracker.character_artwork import CharacterArtwork

DEFAULT_PACK_PAGE = "https://nightlight.gg/packs/default"
MAX_ARCHIVE = 400_000_000
WAIT_SECONDS = 600


def downloads_folder():
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                value, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
                return Path(os.path.expandvars(value))
        except OSError:
            pass
    return Path.home() / "Downloads"


def snapshot(folder):
    """Only candidate ZIP names, never file contents or recursive scans."""
    result = {}
    try:
        for path in Path(folder).iterdir():
            if path.suffix.casefold() != ".zip" or not re.match(r"^default(?:[ _.-]|icons|$)", path.stem, re.I):
                continue
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                stat = path.stat()
                if 0 < stat.st_size <= MAX_ARCHIVE:
                    result[path] = (stat.st_size, stat.st_mtime_ns)
            except OSError:
                continue
    except OSError:
        pass
    return result


def is_artwork_pack(path):
    """Confirm both artwork categories before an unattended import."""
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > 40_000:
                return False
            perks = portraits = False
            for item in entries:
                if item.is_dir():
                    continue
                perks = perks or bool(PerkArtwork.accepts_path(item.filename))
                portraits |= CharacterArtwork.accepts_path(item.filename)
                if perks and portraits:
                    return True
    except (OSError, ValueError, zipfile.BadZipFile):
        pass
    return False


class DownloadWatch:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.before = snapshot(self.folder)
        self.previous = {}
        self.rejected = {}

    def poll(self):
        current = snapshot(self.folder)
        eligible = {p: stamp for p, stamp in current.items()
                    if self.before.get(p) != stamp}
        ready = [p for p, stamp in eligible.items()
                 if self.previous.get(p) == stamp and self.rejected.get(p) != stamp]
        self.previous = eligible
        for path in sorted(ready, key=lambda p: eligible[p][1], reverse=True):
            if is_artwork_pack(path):
                return path
            self.rejected[path] = eligible[path]
        return None

    def wait(self, cancel, timeout=WAIT_SECONDS):
        end = time.monotonic() + timeout
        while not cancel.is_set() and time.monotonic() < end:
            path = self.poll()
            if path is not None:
                return path
            cancel.wait(1)
        return None


def import_local(artwork, portraits, path):
    # Independent caches: the background thread never mutates UI-owned caches.
    local_perks = PerkArtwork(artwork.folder, artwork.canonical, artwork.resolve_filename)
    local_portraits = CharacterArtwork(portraits.folder, portraits.catalog, portraits.canonical_character)
    perks, _ = local_perks.import_pack(path)
    chars, _ = local_portraits.import_pack(path)
    return perks, chars


def open_artwork_import(root, language, artwork, portraits, busy, on_imported):
    import tkinter as tk
    from tkinter import ttk, filedialog
    from dbd_tracker import desktop_theme as theme

    existing = getattr(root, "_artwork_import_dialog", None)
    if existing is not None and existing.winfo_exists():
        existing.lift()
        return existing
    ru = language == "ru"
    L = lambda r, e: r if ru else e
    win = tk.Toplevel(root)
    root._artwork_import_dialog = win
    win.title(L("Изображения персонажей и перков", "Character and perk artwork"))
    win.transient(root)
    win.configure(bg=theme.BG)
    win.resizable(False, False)
    body = ttk.Frame(win, padding=20)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text=L("Изображения", "Artwork"), style="Heading.TLabel").pack(anchor="w")
    ttk.Label(body, text=L("Скачай Default Icons в браузере. Трекер сам найдёт новый ZIP в папке загрузок.",
                          "Download Default Icons in your browser. The tracker will find and import the new ZIP from Downloads."),
              wraplength=480, justify="left").pack(anchor="w", pady=(8, 14))
    status = tk.StringVar(master=win)
    status_label = ttk.Label(body, textvariable=status, wraplength=480, justify="left", style="Muted.TLabel")
    progress = ttk.Progressbar(body, mode="indeterminate")
    buttons = ttk.Frame(body)
    buttons.pack(fill="x")
    messages = queue.Queue()
    state = {"phase": "idle", "after": None, "pending": None, "cancel": threading.Event(), "watch_id": 0}

    def set_phase(phase):
        state["phase"] = phase
        download.configure(state="normal" if phase == "idle" else "disabled")
        for button in (zip_button, folder_button):
            button.configure(state="normal" if phase in ("idle", "watching") else "disabled")
        close_button.configure(state="disabled" if phase == "importing" else "normal")
        if phase != "idle":
            progress.start(15)
        else:
            progress.stop()

    def start_import(path):
        if busy.is_set() or root.grab_current() is not None:
            state["pending"] = path
            set_phase("waiting")
            status.set(L("Архив найден. Импорт начнётся после текущей операции.",
                         "Archive found. Import will start after the current operation."))
            return
        state["pending"] = None
        busy.set()
        set_phase("importing")
        status.set(L("Импорт изображений…", "Importing artwork…"))
        def work():
            try:
                result = import_local(artwork, portraits, path)
                messages.put(("done", result))
            except Exception:
                messages.put(("error", None))
        threading.Thread(target=work, daemon=True, name="dbd-artwork-import").start()

    def browse():
        folder = downloads_folder()
        watcher = DownloadWatch(folder)
        try:
            opened = webbrowser.open(DEFAULT_PACK_PAGE)
        except (OSError, webbrowser.Error):
            opened = False
        if not opened:
            status.set(L("Не удалось открыть браузер. Выбери ZIP вручную.", "Could not open browser. Choose a ZIP manually."))
            return
        state["cancel"].set()
        state["cancel"] = cancel = threading.Event()
        state["watch_id"] += 1
        watch_id = state["watch_id"]
        set_phase("watching")
        status.set(L("Ожидание нового архива Default Icons (до 10 минут).", "Waiting for a new Default Icons archive (up to 10 minutes)."))
        def watch():
            path = watcher.wait(cancel)
            if not cancel.is_set():
                messages.put(("found" if path else "timeout", (watch_id, path)))
        threading.Thread(target=watch, daemon=True, name="dbd-artwork-download-watch").start()

    def choose(folder=False):
        path = (filedialog.askdirectory(parent=win) if folder
                else filedialog.askopenfilename(parent=win, initialdir=str(downloads_folder()), filetypes=[("ZIP", "*.zip")]))
        if path:
            state["cancel"].set()
            state["watch_id"] += 1
            start_import(Path(path))

    def close():
        if state["phase"] == "importing":
            return
        state["cancel"].set()
        win.destroy()

    def poll():
        try:
            while True:
                kind, value = messages.get_nowait()
                if kind in ("found", "timeout"):
                    watch_id, path = value
                    if watch_id != state["watch_id"] or state["phase"] != "watching":
                        continue
                    if kind == "found":
                        start_import(path)
                    else:
                        set_phase("idle")
                        status.set(L("Архив не найден. Можно выбрать ZIP вручную.", "No archive found. You can choose a ZIP manually."))
                else:
                    # Clear caches only on the UI thread, even after a partial import.
                    for manager in (artwork, portraits):
                        manager.generation += 1
                        manager._cache.clear()
                        manager._tiles.clear()
                    busy.clear()
                    set_phase("idle")
                    if kind == "done":
                        perks, chars = value
                        status.set(L(f"Импортировано: перки {perks}, портреты {chars}.",
                                     f"Imported: {perks} perks, {chars} portraits.") if perks or chars else
                                   L("Совместимые изображения не найдены.", "No compatible artwork found."))
                    else:
                        status.set(L("Не удалось полностью импортировать набор.", "Could not fully import the pack."))
                    on_imported(status.get())
        except queue.Empty:
            pass
        if state["pending"] is not None and not busy.is_set() and root.grab_current() is None:
            start_import(state["pending"])
        state["after"] = win.after(150, poll)

    download = ttk.Button(buttons, text=L("Скачать стандартные изображения", "Get default artwork"), style="Accent.TButton", command=browse)
    download.pack(fill="x", pady=(0, 7))
    zip_button = ttk.Button(buttons, text=L("Выбрать ZIP", "Choose ZIP"), command=choose)
    zip_button.pack(side="left", fill="x", expand=True, padx=(0, 5))
    folder_button = ttk.Button(buttons, text=L("Выбрать папку", "Choose folder"), command=lambda: choose(True))
    folder_button.pack(side="left", fill="x", expand=True)
    status_label.pack(fill="x", pady=(14, 5))
    progress.pack(fill="x", pady=(0, 12))
    close_button = ttk.Button(body, text=L("Закрыть", "Close"), command=close)
    close_button.pack(anchor="e")
    win.protocol("WM_DELETE_WINDOW", close)
    def destroyed(event):
        if event.widget is win:
            state["cancel"].set()
            if state["after"] is not None:
                try:
                    win.after_cancel(state["after"])
                except tk.TclError:
                    pass
    win.bind("<Destroy>", destroyed, add="+")
    theme.dark_titlebar(win)
    state["after"] = win.after(150, poll)
    return win
