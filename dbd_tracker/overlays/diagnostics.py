"""A lightweight diagnostic page for presentation, independent from OCR."""
import tkinter as tk
from tkinter import ttk


def open_diagnostics(parent, manager, language):
    ru = language == "ru"
    tr = lambda a, b: a if ru else b
    page = ttk.Frame(parent, padding=(18, 12))
    ttk.Label(page, text=tr("Состояние оверлеев", "Overlay diagnostics"), style="Heading.TLabel").pack(anchor="w")
    columns = ("name", "state", "reason", "active", "ms", "fps", "errors", "recoveries")
    tree = ttk.Treeview(page, columns=columns, show="headings", height=5)
    labels = (tr("Модуль", "Overlay"), tr("Состояние", "State"), tr("Причина", "Reason"),
              tr("Элементы", "Items"), "ms", "FPS", tr("Ошибки", "Errors"), tr("Сбросы", "Recoveries"))
    for name, label in zip(columns, labels):
        tree.heading(name, text=label)
        tree.column(name, width=145 if name in ("name", "reason") else 82, stretch=name == "reason")
    tree.pack(fill="x", pady=12)
    status = tk.StringVar(master=page)
    ttk.Label(page, textvariable=status).pack(anchor="w")
    job = None
    names = {"maps": tr("Карта", "Map"), "timers": tr("Таймеры", "Timers"), "streamers": "Twitch"}
    state_labels = {"disabled":tr("Выключен","Disabled"), "waiting":tr("Ожидание","Waiting"),
                    "hidden":tr("Скрыт","Hidden"), "visible":tr("Видим","Visible"),
                    "preview":tr("Просмотр","Preview"), "error":tr("Ошибка","Error"),
                    "recovering":tr("Восстановление","Recovering")}
    def update():
        nonlocal job
        for name, item in manager.diagnostics().items():
            values = (names.get(name, name), state_labels.get(item["state"], item["state"]), item["reason"],
                      item["active"], round(item["render_ms"], 1), round(item["fps"], 1), item["errors"], item["recoveries"])
            if tree.exists(name):tree.item(name, values=values)
            else:tree.insert("", "end", iid=name, values=values)
        portrait=manager.engine.portrait_stats()
        status.set(tr("Геометрия игры: ", "Game geometry: ") + str(manager.geometry or tr("нет фокуса", "not focused"))+"\nHUD: "+str(portrait))
        job = page.after(500, update)
    def dispose(event):
        if event.widget is page and job is not None:
            try:page.after_cancel(job)
            except tk.TclError:pass
    page.bind("<Destroy>", dispose, add="+")
    update()
    return page
