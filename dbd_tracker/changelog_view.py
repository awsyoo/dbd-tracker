"""Local release history in the native workspace."""
import re
import tkinter as tk
from tkinter import ttk
import webbrowser

from dbd_tracker import desktop_theme as theme
from dbd_tracker.changelog import search_notes

RELEASES_URL = "https://github.com/awsyoo/dbd-tracker/releases"


class ChangelogView(ttk.Frame):
    def __init__(self, parent, notes, version, language):
        super().__init__(parent, padding=(22, 18))
        self.notes = notes
        self.version = version
        self.selected_version = None
        tr = self.tr = lambda ru, en: ru if language == "ru" else en
        self.language = language
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(0, 16))
        ttk.Label(header, text=tr("Что нового", "What's new"), style="Heading.TLabel").pack(side="left")
        ttk.Button(header, text="GitHub Releases ↗", style="Toolbar.TButton",
                   command=lambda: webbrowser.open(RELEASES_URL)).pack(side="right")
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        rail = ttk.Frame(body, style="Surface.TFrame", padding=10, width=190)
        rail.pack(side="left", fill="y", padx=(0, 18))
        rail.pack_propagate(False)
        ttk.Label(rail, text=tr("Версии", "Versions"), style="SurfaceHeading.TLabel").pack(anchor="w", pady=(0, 8))
        self.query = tk.StringVar(master=self)
        ttk.Label(rail, text=tr("Поиск по изменениям", "Search release notes"),
                  style="SurfaceMuted.TLabel").pack(anchor="w")
        self.search = ttk.Entry(rail, textvariable=self.query)
        self.search.pack(fill="x", pady=(5, 10))
        versions = ttk.Frame(rail, style="Surface.TFrame")
        versions.pack(fill="both", expand=True)
        self.release_tree = tree = ttk.Treeview(versions, show="tree", selectmode="browse", takefocus=True)
        tree.column("#0", width=135, stretch=True)
        scrollbar = ttk.Scrollbar(versions, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True)
        tree.tag_configure("installed", foreground=theme.MISSING_TEXT)
        detail = ttk.Frame(body)
        detail.pack(side="left", fill="both", expand=True)
        self.release_title = ttk.Label(detail, style="Heading.TLabel")
        self.release_title.pack(anchor="w")
        self.caption = ttk.Label(detail, style="Muted.TLabel")
        self.caption.pack(anchor="w", pady=(3, 12))
        ttk.Separator(detail).pack(fill="x", pady=(0, 12))
        reading = ttk.Frame(detail)
        reading.pack(fill="both", expand=True)
        self.article = article = tk.Text(reading, wrap="word", undo=False, takefocus=True,
                                        font=("Segoe UI", 11), bg=theme.BG, fg=theme.TEXT,
                                        selectbackground="#65383E", selectforeground=theme.TEXT,
                                        highlightthickness=1, highlightbackground=theme.BG,
                                        highlightcolor="#DB9B91", bd=0, padx=4, pady=6,
                                        spacing1=4, spacing3=8, width=1, height=1)
        scroll = ttk.Scrollbar(reading, orient="vertical", command=article.yview)
        article.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        article.pack(fill="both", expand=True)
        article.tag_configure("heading", font=("Segoe UI Semibold", 14), spacing1=15, spacing3=9)
        article.tag_configure("bullet", lmargin1=2, lmargin2=20, spacing3=12)
        article.tag_configure("bold", font=("Segoe UI Semibold", 11))
        article.bind("<Control-a>", self.select_all)
        article.bind("<Control-A>", self.select_all)
        self.query.trace_add("write", self.refresh)
        tree.bind("<<TreeviewSelect>>", self.choose)
        self.search.bind("<Escape>", lambda _: self.query.set(""))
        self.refresh()

    def select_all(self, _):
        self.article.tag_add("sel", "1.0", "end-1c")
        return "break"

    def refresh(self, *_):
        tree = self.release_tree
        matches = search_notes(self.notes, self.query.get())
        previous = self.selected_version
        tree.delete(*tree.get_children())
        for note in matches:
            installed = note.version == self.version
            tree.insert("", "end", iid=note.version, text="v" + note.version + ("  ·  " + self.tr("текущая", "current") if installed else ""),
                        tags=("installed",) if installed else ())
        if matches:
            selected = previous if previous in tree.get_children() else matches[0].version
            tree.selection_set(selected)
            tree.focus(selected)
            tree.see(selected)
            self.render(next(n for n in matches if n.version == selected))
        else:
            self.render(None)

    def choose(self, _):
        selected = self.release_tree.selection()
        if selected and selected[0] != self.selected_version:
            note = next((n for n in self.notes if n.version == selected[0]), None)
            if note:
                self.render(note)

    def render(self, note):
        tr = self.tr
        article = self.article
        article.configure(state="normal")
        article.delete("1.0", "end")
        self.selected_version = note.version if note else None
        if note is None:
            self.release_title.configure(text=tr("Нет изменений", "No results"))
            self.caption.configure(text="")
            article.insert("end", tr("Измени поисковый запрос или открой GitHub Releases.",
                                     "Try a different search or open GitHub Releases."))
        else:
            self.release_title.configure(text="v" + note.version)
            caption = tr("Установленная версия", "Installed version") if note.version == self.version else tr("Предыдущая версия", "Previous version")
            if note.language != self.language:
                caption += "  ·  " + tr("Оригинал на английском", "Original notes in Russian")
            self.caption.configure(text=caption)
            for line in note.body.splitlines():
                line = line.strip()
                if not line:
                    continue
                tag = "heading" if line.startswith("### ") else "bullet" if line.startswith(("- ", "* ")) else ""
                value = ("•  " + line[2:]) if tag == "bullet" else line.lstrip("# ").strip() if tag == "heading" else line
                value = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", value).replace("`", "")
                for i, part in enumerate(value.split("**")):
                    article.insert("end", part, tuple(t for t in (tag, "bold" if i % 2 else "") if t))
                article.insert("end", "\n", (tag,) if tag else ())
        article.configure(state="disabled")
        article.yview_moveto(0)
