"""Settings for the optional Twitch lookup module."""
import tkinter as tk
from tkinter import ttk, messagebox
import webbrowser
from twitch_api import CLIENT

def open_streamers(parent,controller,language):
    tr=lambda ru,en:ru if language=="ru" else en
    page=ttk.Frame(parent,padding=(20,18))
    ttk.Label(page,text=tr("Стримеры Twitch","Twitch streamers"),style="Heading.TLabel").pack(anchor="w")
    ttk.Label(page,text=tr("Отметки рядом с никами над выжившими в лобби убийцы.",
        "Badges next to floating survivor names in a killer lobby."),style="Muted.TLabel").pack(anchor="w",pady=(4,18))
    enabled=tk.BooleanVar(value=controller.settings.enabled)
    offline=tk.BooleanVar(value=controller.settings.show_offline)
    client_id=tk.StringVar(value=controller.settings.client_id)
    lang=tk.StringVar(value=controller.settings.language)
    def save():
        value=client_id.get().strip()
        if value and not CLIENT.fullmatch(value):
            messagebox.showerror("Twitch",tr("Некорректный Client ID.","Invalid Client ID."),parent=page)
            return False
        cfg=controller.settings
        cfg.enabled=enabled.get();cfg.show_offline=offline.get();cfg.client_id=value;cfg.language=lang.get()
        controller.changed()
        return True
    ttk.Checkbutton(page,text=tr("Включить определение стримеров","Enable streamer detection"),variable=enabled,command=save).pack(anchor="w")
    ttk.Checkbutton(page,text=tr("Показывать найденные каналы вне эфира","Show matching offline channels"),variable=offline,command=save).pack(anchor="w",pady=(8,16))
    row=ttk.Frame(page);row.pack(fill="x",pady=(0,12))
    ttk.Label(row,text=tr("Язык игры","Game language")).pack(side="left",padx=(0,12))
    selector=ttk.Combobox(row,textvariable=lang,state="readonly",values=("en","ru"),width=8);selector.pack(side="left")
    selector.bind("<<ComboboxSelected>>",lambda _:save())
    ttk.Label(page,text="Twitch Client ID",style="Section.TLabel").pack(anchor="w",pady=(12,4))
    row=ttk.Frame(page);row.pack(fill="x")
    entry=ttk.Entry(row,textvariable=client_id,width=36);entry.pack(side="left",fill="x",expand=True)
    ttk.Button(row,text=tr("Сохранить","Save"),command=save).pack(side="left",padx=8)
    ttk.Button(row,text=tr("Консоль Twitch","Twitch console"),command=lambda:webbrowser.open("https://dev.twitch.tv/console/apps")).pack(side="left")
    ttk.Label(page,text=tr("Public-приложение, Redirect URL: http://localhost:3000. Секрет не нужен.",
                            "Public application, redirect URL: http://localhost:3000. No client secret."),style="Muted.TLabel",wraplength=700).pack(anchor="w",pady=(6,14))
    row=ttk.Frame(page);row.pack(fill="x")
    ttk.Button(row,text=tr("Подключить Twitch","Connect Twitch"),command=lambda:save() and controller.connect(webbrowser.open)).pack(side="left")
    ttk.Button(row,text=tr("Отключить","Disconnect"),command=controller.disconnect).pack(side="left",padx=8)
    status=tk.StringVar()
    ttk.Label(page,textvariable=status,style="Muted.TLabel",wraplength=800).pack(anchor="w",pady=(16,8))
    statuses={
        "disabled":tr("Выключено","Disabled"),
        "waiting":tr("Ожидание лобби убийцы","Waiting for killer lobby"),
        "authorizing":tr("Подтверди подключение в браузере","Complete authorization in your browser"),
        "connected":tr("Twitch подключён","Twitch connected"),
        "connect":tr("Подключи Twitch","Connect Twitch"),
        "client_id":tr("Нужен Client ID приложения Twitch","Twitch Client ID required"),
        "network_error":tr("Twitch недоступен. Повторим позже.","Twitch unavailable. Retrying later."),
        "ocr_error":tr("Ошибка OCR. Для русского необходима локальная модель.","OCR error. Russian requires a local model."),
    }
    def render():
        status.set(statuses.get(controller.status,controller.status)+
                   (tr(" · Распознано открытых ников: "," · Visible names: ")+str(len(controller.presence.visible)) if controller.lobby else ""))
    controller.listeners.append(render)
    page.bind("<Destroy>",lambda e: controller.listeners.remove(render) if e.widget is page and render in controller.listeners else None)
    ttk.Label(page,text=tr("Публичный статус канала, не подтверждение личности. При совпадениях нескольких каналов отображается знак вопроса. Ники и варианты отправляются в официальный API Twitch только в лобби. Видеопотоки не открываются.",
         "Public channel status, not identity verification. Multiple matches show a question mark. Names and variants are sent to the official Twitch API only in lobbies. No stream playback."),
         style="Muted.TLabel",wraplength=740,justify="left").pack(anchor="w",pady=(16,0))
    render()
    return page
