"""Streamer module settings and live, ephemeral lobby diagnostics."""
import tkinter as tk
from tkinter import ttk, messagebox
import webbrowser
from dbd_tracker.twitch_api import CLIENT
from dbd_tracker import desktop_theme as theme
from dbd_tracker.journal_view import JournalPanel


def open_streamers(parent,controller,language):
    tr=lambda ru,en:ru if language=="ru" else en
    page=ttk.Frame(parent,padding=(20,16))
    header=ttk.Frame(page);header.pack(fill="x",pady=(0,12))
    ttk.Label(header,text=tr("Стримеры Twitch","Twitch streamers"),style="Heading.TLabel").pack(anchor="w")
    ttk.Label(header,text=tr("Отметки над игроками в обоих типах лобби.",
        "Badges next to players in both lobby types."),style="Muted.TLabel").pack(anchor="w",pady=(3,0))
    body=ttk.Frame(page);body.pack(fill="both",expand=True)
    journal=JournalPanel(body,language)
    journal.configure(width=340);journal.pack(side="right",fill="y",padx=(16,0));journal.pack_propagate(False)
    left=ttk.Frame(body);left.pack(side="left",fill="both",expand=True)
    scrollbar=ttk.Scrollbar(left);scrollbar.pack(side="right",fill="y")
    canvas=tk.Canvas(left,bg=theme.BG,highlightthickness=0,yscrollcommand=scrollbar.set)
    canvas.pack(side="left",fill="both",expand=True)
    scrollbar.configure(command=canvas.yview)
    settings_panel=ttk.Frame(canvas)
    win=canvas.create_window((0,0),window=settings_panel,anchor="nw")
    settings_panel.bind("<Configure>",lambda _:canvas.configure(scrollregion=canvas.bbox("all")))
    wraps=[]
    def resize(event):
        canvas.itemconfigure(win,width=event.width)
        for label in wraps:label.configure(wraplength=max(180,event.width-8))
    canvas.bind("<Configure>",resize)
    def wheel(event):
        canvas.yview_scroll(-1 if event.delta>0 else 1,"units")
    canvas.bind("<MouseWheel>",wheel)

    settings=controller.settings
    enabled=tk.BooleanVar(master=page,value=settings.enabled)
    offline=tk.BooleanVar(master=page,value=settings.show_offline)
    background=tk.BooleanVar(master=page,value=settings.background_capture)
    client_id=tk.StringVar(master=page,value=settings.client_id)
    lang=tk.StringVar(master=page,value=settings.language)
    tolerance=tk.StringVar(master=page,value=str(settings.nickname_tolerance))
    providers={"decapi":tr("DecAPI · без авторизации","DecAPI · no sign-in"),
               "heatsync":tr("Heatsync + DecAPI · эксперимент","Heatsync + DecAPI · experimental"),
               "official":tr("Официальный Twitch API","Official Twitch API")}
    provider=tk.StringVar(master=page,value=providers[settings.provider])
    def mode():
        return next((key for key,value in providers.items() if value==provider.get()),"decapi")
    def save():
        value=client_id.get().strip()
        if mode()=="official" and value and not CLIENT.fullmatch(value):
            messagebox.showerror("Twitch",tr("Некорректный Client ID.","Invalid Client ID."),parent=page)
            return False
        cfg=controller.settings
        before=(cfg.enabled,cfg.show_offline,cfg.client_id,cfg.language,cfg.provider,cfg.background_capture,cfg.nickname_tolerance)
        cfg.enabled=enabled.get();cfg.show_offline=offline.get();cfg.background_capture=background.get()
        if not value or CLIENT.fullmatch(value):cfg.client_id=value
        cfg.language=lang.get();cfg.provider=mode();cfg.nickname_tolerance=int(tolerance.get())
        after=(cfg.enabled,cfg.show_offline,cfg.client_id,cfg.language,cfg.provider,cfg.background_capture,cfg.nickname_tolerance)
        if any(before[i]!=after[i] for i in (0,2,3,4)):
            controller.changed()
        elif before!=after:
            cfg.save(controller.path);controller.notify()
        return True
    ttk.Label(settings_panel,text=tr("Настройки","Settings"),style="Section.TLabel").pack(anchor="w")
    ttk.Checkbutton(settings_panel,text=tr("Включить определение стримеров","Enable streamer detection"),variable=enabled,command=save).pack(anchor="w",pady=(4,2))
    ttk.Checkbutton(settings_panel,text=tr("Показывать TV для каналов вне эфира","Show TV for offline channels"),variable=offline,command=save).pack(anchor="w",pady=(2,12))
    ttk.Checkbutton(settings_panel,text=tr("Фоновый захват окна (эксперимент)","Background window capture (experimental)"),variable=background,command=save).pack(anchor="w",pady=(0,2))
    warning=ttk.Label(settings_panel,text=tr("Windows может показывать жёлтую рамку. При выключении захват работает в активном окне DBD.","Windows may display a yellow border. When disabled, capture runs in the active DBD window."),style="Muted.TLabel",wraplength=320)
    warning.pack(anchor="w",pady=(0,10));wraps.append(warning)
    row=ttk.Frame(settings_panel);row.pack(fill="x",pady=(0,10))
    ttk.Label(row,text=tr("Язык игры","Game language")).pack(side="left",padx=(0,12))
    selector=ttk.Combobox(row,textvariable=lang,state="readonly",values=("en","ru"),width=8);selector.pack(side="left")
    selector.bind("<<ComboboxSelected>>",lambda _:save())
    row=ttk.Frame(settings_panel);row.pack(fill="x",pady=(0,4))
    ttk.Label(row,text=tr("Допустимые различия в нике","Max nickname edit distance")).pack(side="left",padx=(0,12))
    chooser=ttk.Combobox(row,textvariable=tolerance,state="readonly",values=("0","1","2","3"),width=4);chooser.pack(side="left")
    chooser.bind("<<ComboboxSelected>>",lambda _:save())
    hint=ttk.Label(settings_panel,text=tr("Только для подтверждённого ника. Короткие ники проверяются строже.","Confirmed names only. Short names are checked more strictly."),style="Muted.TLabel",wraplength=320)
    hint.pack(anchor="w",pady=(0,8));wraps.append(hint)
    ttk.Label(settings_panel,text=tr("Источник данных","Data source"),style="Section.TLabel").pack(anchor="w",pady=(10,4))
    select=ttk.Combobox(settings_panel,textvariable=provider,state="readonly",values=tuple(providers.values()),width=18)
    select.pack(fill="x")
    description=tk.StringVar(master=page)
    label=ttk.Label(settings_panel,textvariable=description,style="Muted.TLabel",wraplength=320,justify="left")
    label.pack(anchor="w",fill="x",pady=(6,10));wraps.append(label)
    official=ttk.Frame(settings_panel)
    ttk.Label(official,text="Twitch Client ID",style="Section.TLabel").pack(anchor="w",pady=(0,4))
    ttk.Entry(official,textvariable=client_id).pack(fill="x")
    row=ttk.Frame(official);row.pack(fill="x",pady=(5,0))
    ttk.Button(row,text=tr("Сохранить","Save"),command=save).pack(side="left")
    ttk.Button(row,text=tr("Консоль Twitch","Twitch console"),command=lambda:webbrowser.open("https://dev.twitch.tv/console/apps")).pack(side="left",padx=6)
    label=ttk.Label(official,text=tr("Public, Redirect URL: http://localhost:3000. Секрет не нужен.",
                             "Public, redirect URL: http://localhost:3000. No secret."),style="Muted.TLabel",wraplength=320)
    label.pack(anchor="w",pady=(6,8));wraps.append(label)
    row=ttk.Frame(official);row.pack(fill="x")
    ttk.Button(row,text=tr("Подключить Twitch","Connect Twitch"),command=lambda:save() and controller.connect(webbrowser.open)).pack(side="left")
    ttk.Button(row,text=tr("Отключить","Disconnect"),command=controller.disconnect).pack(side="left",padx=6)
    actions=ttk.Frame(settings_panel);actions.pack(fill="x",pady=(4,0))
    ttk.Button(actions,text=tr("Проверить подключение","Test connection"),command=lambda:save() and controller.probe()).pack(side="left")
    status=tk.StringVar(master=page)
    status_label=ttk.Label(settings_panel,textvariable=status,style="Muted.TLabel",wraplength=320)
    status_label.pack(anchor="w",fill="x",pady=(8,10));wraps.append(status_label)
    statuses={
        "disabled":tr("Выключено","Disabled"),
        "background_paused":tr("Фоновый захват выключен · вернись в DBD","Background capture off · return to DBD"),
        "background_unavailable":tr("Фоновый захват недоступен · вернись в DBD","Background capture unavailable · return to DBD"),
        "frame_wait":tr("Нет свежего кадра DBD · повторяем захват","No fresh DBD frame · retrying capture"),
        "waiting":tr("Ожидание окна DBD","Waiting for DBD window"),
        "main_menu":tr("Ожидание лобби","Waiting for lobby"),
        "scanning":tr("Проверяем лобби","Scanning lobby"),
        "phase_wait":tr("Вне лобби","Outside lobby"),
        "lobby":tr("Лобби обнаружено","Lobby detected"),
        "confirming_lobby":tr("Ники прочитаны · подтверждаем лобби","Names read · confirming lobby"),
        "lobby_role":tr("Лобби не подтверждено · проверь области ников","Lobby not confirmed · inspect name regions"),
        "calibration_required":tr("Настрой области лобби для текущего разрешения","Calibrate lobby regions for the current resolution"),
        "survivor_identity":tr("Свой ник не найден в областях лобби","Own nickname not found in lobby regions"),
        "authorizing":tr("Подтверди подключение в браузере","Complete authorization in your browser"),
        "connected":tr("Twitch подключён","Twitch connected"),
        "connect":tr("Подключи Twitch","Connect Twitch"),
        "client_id":tr("Нужен Client ID приложения Twitch","Twitch Client ID required"),
        "network_error":tr("Сервис недоступен. Повторим позже.","Service unavailable. Retrying later."),
        "ocr_error":tr("Ошибка распознавания. Повторяем; подробности в runtime.log.","OCR failed. Retrying; see runtime.log for details."),
        "testing":tr("Проверяем публичный тестовый канал…","Checking a public test channel…"),
        "public_decapi":tr("DecAPI работает","DecAPI working"),
        "public_heatsync":tr("Heatsync работает · данные каналов из DecAPI","Heatsync working · channel data via DecAPI"),
        "public_partial":tr("Частичный ответ или временный лимит.","Partial response or temporary limit."),
    }
    def render():
        from dbd_tracker.streamer_journal import lobby_status_text
        reason=controller.journal.reason if controller.status=="phase_wait" and controller.journal.reason in ("waiting","scanning","main_menu","frame_wait","background_paused","background_unavailable") else controller.status
        state=statuses.get(reason,reason)
        if controller.journal.active and controller.journal.role:
            role=lobby_status_text(controller.journal.role,tr)
            state=role if controller.status=="lobby" else role+" · "+state
        status.set(state)
        journal.render(controller.journal)
    def render_mode():
        if mode()=="official":
            official.pack(before=actions,fill="x",pady=(2,4))
            description.set(tr("Требуется Client ID и вход в Twitch.","Client ID and Twitch sign-in required."))
        else:
            official.pack_forget()
            description.set(tr("Без авторизации. TV~ означает кэшированный эфир (до 5 минут).",
                               "No sign-in. TV~ means a cached stream (up to 5 minutes)."))
    def changed_mode(_):
        enabled.set(False);save();render_mode()
    select.bind("<<ComboboxSelected>>",changed_mode)
    controller.listeners.append(render)
    page.bind("<Destroy>",lambda e: controller.listeners.remove(render) if e.widget is page and render in controller.listeners else None)
    label=ttk.Label(settings_panel,text=tr("Видимые ники отправляются выбранному внешнему API только при включении. Совпадение канала не подтверждает личность.",
         "When enabled, visible names go to the selected external API. A matching channel does not verify identity."),
         style="Muted.TLabel",wraplength=320,justify="left")
    label.pack(anchor="w",fill="x",pady=(6,0));wraps.append(label)
    render_mode();render()
    return page
