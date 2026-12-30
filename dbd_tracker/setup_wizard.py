"""First-run setup, keeping the user's existing local configuration intact."""
import tkinter as tk
from tkinter import ttk
from dbd_tracker import desktop_theme as theme
from dbd_tracker.capture_rates import RATES,normalize_rates

PROFILES={
    "balanced":{k:spec.default for k,spec in RATES.items()},
    "light":{"phase":.8,"maps":.8,"timers":3.,"streamers":.5,"timeline":1.},
}
def setup_values(cfg,nick,language,profile,map_tracking,timeline):
    if not nick.strip():raise ValueError("nickname")
    if profile not in ("keep",*PROFILES):raise ValueError("profile")
    return {**cfg,"my_nickname":nick.strip(),"language":"ru" if language=="ru" else "en",
            "map_tracking_enabled":bool(map_tracking),"timeline_enabled":bool(timeline),
            "capture_fps":normalize_rates(cfg.get("capture_fps")) if profile=="keep" else dict(PROFILES[profile])}

def open_setup(parent,cfg,validate,save):
    win=tk.Toplevel(parent);win.configure(bg=theme.BG);win.resizable(False,False)
    if parent.winfo_viewable():win.transient(parent)
    theme.dark_titlebar(win)
    outer=ttk.Frame(win,padding=22);outer.pack(fill="both",expand=True)
    header=ttk.Label(outer,text="DBD Tracker",style="Heading.TLabel");header.pack(anchor="w")
    progress=tk.StringVar(master=win);ttk.Label(outer,textvariable=progress,style="Muted.TLabel").pack(anchor="w",pady=(3,12))
    body=ttk.Frame(outer,width=480,height=270);body.pack(fill="both",expand=True);body.pack_propagate(False)
    error=tk.StringVar(master=win);tk.Label(outer,textvariable=error,fg=theme.MISSING_TEXT,bg=theme.BG,wraplength=460,justify="left").pack(anchor="w")
    foot=ttk.Frame(outer);foot.pack(fill="x",pady=(10,0))
    lang=tk.StringVar(master=win,value=cfg.get("language","en"))
    nick=tk.StringVar(master=win,value=cfg.get("my_nickname",""))
    profile=tk.StringVar(master=win,value="keep" if cfg.get("my_nickname") else "balanced")
    maps=tk.BooleanVar(master=win,value=cfg.get("map_tracking_enabled",True))
    timeline=tk.BooleanVar(master=win,value=cfg.get("timeline_enabled",False))
    demo=tk.BooleanVar(master=win,value=not bool(cfg.get("my_nickname")))
    page=0;answer=[]
    L=lambda a,b:a if lang.get()=="ru" else b
    back=ttk.Button(foot);back.pack(side="left")
    cancel=ttk.Button(foot,command=win.destroy);cancel.pack(side="left",padx=8)
    next_button=ttk.Button(foot,style="Accent.TButton");next_button.pack(side="right")
    def show():
        for child in body.winfo_children():child.destroy()
        error.set("");win.title(L("DBD Tracker · Первичная настройка","DBD Tracker · Setup"))
        progress.set(L("Шаг ","Step ")+str(page+1)+"/3")
        back.configure(text=L("Назад","Back"),state="normal" if page else "disabled")
        cancel.configure(text=L("Отмена","Cancel"))
        next_button.configure(text=L("Начать","Finish") if page==2 else L("Далее","Next"))
        if page==0:
            ttk.Label(body,text=L("Язык и игровой ник","Language and nickname"),style="Section.TLabel").pack(anchor="w")
            ttk.Label(body,text="Language / Язык",style="Muted.TLabel").pack(anchor="w",pady=(12,4))
            for code,label in (("en","English"),("ru","Русский")):
                ttk.Radiobutton(body,text=label,value=code,variable=lang,command=show).pack(anchor="w")
            ttk.Label(body,text=L("Ник, который виден в итоговой таблице игры","Your nickname as shown on the game's scoreboard"),style="Muted.TLabel",wraplength=450).pack(anchor="w",pady=(12,4))
            entry=ttk.Entry(body,textvariable=nick,width=48);entry.pack(fill="x");entry.focus_set()
        elif page==1:
            ttk.Label(body,text=L("Производительность","Performance"),style="Section.TLabel").pack(anchor="w",pady=(0,8))
            if cfg.get("my_nickname"):ttk.Radiobutton(body,text=L("Сохранить текущую частоту","Keep my capture rates"),value="keep",variable=profile).pack(anchor="w")
            ttk.Radiobutton(body,text=L("Сбалансированный режим","Balanced"),value="balanced",variable=profile).pack(anchor="w",pady=2)
            ttk.Radiobutton(body,text=L("Меньше нагрузки на процессор","Lower CPU load"),value="light",variable=profile).pack(anchor="w",pady=2)
            ttk.Separator(body).pack(fill="x",pady=9)
            ttk.Checkbutton(body,text=L("Автоматически распознавать карту","Automatically recognize the map"),variable=maps).pack(anchor="w",pady=2)
            ttk.Checkbutton(body,text=L("Записывать хронологию (выше нагрузка)","Record timeline (higher CPU load)"),variable=timeline).pack(anchor="w",pady=2)
            ttk.Label(body,text=L("F9 работает при любом режиме. Эти настройки можно изменить позже.","F9 works in every mode. You can change these settings later."),style="Muted.TLabel",wraplength=460).pack(anchor="w",pady=8)
        else:
            ttk.Label(body,text=L("Как записать матч","How to record a match"),style="Section.TLabel").pack(anchor="w")
            for label in (L("1. Открой итоговую таблицу Dead by Daylight.","1. Open the Dead by Daylight match scoreboard."),L("2. Матч запишется автоматически; F9 остаётся для ручного захвата.","2. The match is recorded automatically; F9 remains available."),L("3. Если данные сомнительны, проверь их перед сохранением.","3. Review uncertain results before saving.")):
                ttk.Label(body,text=label,wraplength=460).pack(anchor="w",pady=(8,0))
            ttk.Label(body,text=L("История хранится локально. Google Sheets не требуется.","History is stored locally. Google Sheets is not required."),style="Muted.TLabel",wraplength=460).pack(anchor="w",pady=(12,6))
            ttk.Checkbutton(body,text=L("Открыть тестовый матч без изменения истории","Open a demo match without saving history"),variable=demo).pack(anchor="w")
        win.update_idletasks()
    def advance(*_):
        nonlocal page
        if page==0 and not nick.get().strip():
            error.set(L("Укажи свой игровой ник.","Enter your in-game nickname."));return
        if page<2:page+=1;show();return
        try:
            result=validate(setup_values(cfg,nick.get(),lang.get(),profile.get(),maps.get(),timeline.get()))
            save(result)
        except (OSError,ValueError) as exc:error.set(str(exc));return
        answer.append((result,demo.get()));win.destroy()
    def previous():
        nonlocal page
        if page:page-=1;show()
    back.configure(command=previous);next_button.configure(command=advance)
    win.bind("<Return>",advance);win.bind("<Escape>",lambda _:win.destroy())
    show()
    if not win.winfo_viewable():win.wait_visibility()
    win.grab_set();parent.wait_window(win)
    return answer[0] if answer else (None,False)
