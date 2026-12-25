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
        "Badges next to floating survivor names in a killer lobby."),style="Muted.TLabel").pack(anchor="w",pady=(4,16))
    settings=controller.settings
    enabled=tk.BooleanVar(value=settings.enabled)
    offline=tk.BooleanVar(value=settings.show_offline)
    client_id=tk.StringVar(value=settings.client_id)
    lang=tk.StringVar(value=settings.language)
    providers={"decapi":tr("DecAPI · без авторизации","DecAPI · no sign-in"),
               "heatsync":tr("Heatsync + DecAPI · эксперимент","Heatsync + DecAPI · experimental"),
               "official":tr("Официальный Twitch API","Official Twitch API")}
    provider=tk.StringVar(value=providers[settings.provider])
    def mode():
        return next((key for key,value in providers.items() if value==provider.get()),"decapi")
    def save():
        value=client_id.get().strip()
        if mode()=="official" and value and not CLIENT.fullmatch(value):
            messagebox.showerror("Twitch",tr("Некорректный Client ID.","Invalid Client ID."),parent=page)
            return False
        cfg=controller.settings
        cfg.enabled=enabled.get();cfg.show_offline=offline.get()
        if not value or CLIENT.fullmatch(value):cfg.client_id=value
        cfg.language=lang.get();cfg.provider=mode()
        controller.changed()
        return True
    ttk.Checkbutton(page,text=tr("Включить определение стримеров","Enable streamer detection"),variable=enabled,command=save).pack(anchor="w")
    ttk.Checkbutton(page,text=tr("Показывать найденные каналы вне эфира","Show matching offline channels"),variable=offline,command=save).pack(anchor="w",pady=(8,12))
    row=ttk.Frame(page);row.pack(fill="x",pady=(0,10))
    ttk.Label(row,text=tr("Язык игры","Game language")).pack(side="left",padx=(0,12))
    selector=ttk.Combobox(row,textvariable=lang,state="readonly",values=("en","ru"),width=8);selector.pack(side="left")
    selector.bind("<<ComboboxSelected>>",lambda _:save())
    ttk.Label(page,text=tr("Источник данных","Data source"),style="Section.TLabel").pack(anchor="w",pady=(10,4))
    select=ttk.Combobox(page,textvariable=provider,state="readonly",values=tuple(providers.values()),width=42)
    select.pack(anchor="w")
    description=tk.StringVar()
    ttk.Label(page,textvariable=description,style="Muted.TLabel",wraplength=690,justify="left").pack(anchor="w",pady=(6,10))
    # Official credentials and browser authorization are hidden in the public modes.
    official=ttk.Frame(page)
    ttk.Label(official,text="Twitch Client ID",style="Section.TLabel").pack(anchor="w",pady=(0,4))
    row=ttk.Frame(official);row.pack(fill="x")
    ttk.Entry(row,textvariable=client_id,width=36).pack(side="left",fill="x",expand=True)
    ttk.Button(row,text=tr("Сохранить","Save"),command=save).pack(side="left",padx=8)
    ttk.Button(row,text=tr("Консоль Twitch","Twitch console"),command=lambda:webbrowser.open("https://dev.twitch.tv/console/apps")).pack(side="left")
    ttk.Label(official,text=tr("Public-приложение, Redirect URL: http://localhost:3000. Секрет не нужен.",
                             "Public application, redirect URL: http://localhost:3000. No client secret."),style="Muted.TLabel",wraplength=690).pack(anchor="w",pady=(6,10))
    row=ttk.Frame(official);row.pack(fill="x")
    ttk.Button(row,text=tr("Подключить Twitch","Connect Twitch"),command=lambda:save() and controller.connect(webbrowser.open)).pack(side="left")
    ttk.Button(row,text=tr("Отключить","Disconnect"),command=controller.disconnect).pack(side="left",padx=8)
    actions=ttk.Frame(page);actions.pack(fill="x",pady=(10,0))
    ttk.Button(actions,text=tr("Проверить подключение","Test connection"),command=lambda:save() and controller.probe()).pack(side="left")
    status=tk.StringVar()
    ttk.Label(page,textvariable=status,style="Muted.TLabel",wraplength=800).pack(anchor="w",pady=(12,8))
    statuses={
        "disabled":tr("Выключено","Disabled"),
        "waiting":tr("Ожидание лобби убийцы","Waiting for killer lobby"),
        "authorizing":tr("Подтверди подключение в браузере","Complete authorization in your browser"),
        "connected":tr("Twitch подключён","Twitch connected"),
        "connect":tr("Подключи Twitch","Connect Twitch"),
        "client_id":tr("Нужен Client ID приложения Twitch","Twitch Client ID required"),
        "network_error":tr("Сервис недоступен. Повторим позже.","Service unavailable. Retrying later."),
        "ocr_error":tr("Ошибка OCR. Для русского необходима локальная модель.","OCR error. Russian requires a local model."),
        "testing":tr("Проверяем публичный тестовый канал…","Checking a public test channel…"),
        "public_decapi":tr("DecAPI работает · статус может запаздывать до 5 мин","DecAPI working · status may lag up to 5 min"),
        "public_heatsync":tr("Heatsync работает · данные каналов из DecAPI","Heatsync working · channel data via DecAPI"),
        "public_partial":tr("Частичный ответ или временный лимит. Неизвестное не считается офлайн.",
                            "Partial response or temporary limit. Unknown is not offline."),
    }
    def render():
        status.set(statuses.get(controller.status,controller.status)+
                   (tr(" · Распознано открытых ников: "," · Visible names: ")+str(len(controller.presence.visible)) if controller.lobby else ""))
    def render_mode():
        selected=mode()
        if selected=="official":
            official.pack(before=actions,fill="x",pady=(2,4))
            description.set(tr("Точное получение статуса через Twitch. Требуется Client ID и вход.",
                               "Direct Twitch status. Client ID and sign-in required."))
        else:
            official.pack_forget()
            description.set(tr("Авторизация не нужна. DecAPI хранит статус до 5 минут; LIVE ~ означает кэшированный эфир. Вариант Heatsync при ошибке использует DecAPI.",
                               "No sign-in required. DecAPI caches status up to 5 minutes; LIVE ~ means a cached stream. Heatsync mode falls back to DecAPI."))
    def changed_mode(_):
        # Never silently switch the external destination while the module is on.
        enabled.set(False)
        save();render_mode()
    select.bind("<<ComboboxSelected>>",changed_mode)
    controller.listeners.append(render)
    page.bind("<Destroy>",lambda e: controller.listeners.remove(render) if e.widget is page and render in controller.listeners else None)
    ttk.Label(page,text=tr("Только при включении видимые ники и их варианты отправляются выбранному внешнему сервису (Twitch, DecAPI или Heatsync + DecAPI). Совпадение канала не подтверждает личность. Видеопотоки не открываются.",
         "Only when enabled, visible nicknames and variants are sent to the selected external service (Twitch, DecAPI, or Heatsync + DecAPI). A matching channel does not verify identity. No stream playback."),
         style="Muted.TLabel",wraplength=690,justify="left").pack(anchor="w",pady=(12,0))
    render_mode();render()
    return page
