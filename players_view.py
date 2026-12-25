"""Local player directory and encounter drill-down."""
from tkinter import ttk
import tkinter as tk
from localization import translate
import desktop_theme as theme
from player_directory import build_players, filter_players, encounter_outcome

RELATIONS = {"ally": "Друг", "opponent": "Враг", "both": "Друг / враг", "unknown": "Не определено"}
ROLES = {"survivor": "Выживший", "killer": "Убийца"}
OUTCOMES = {"dead": "Погиб", "escaped": "Побег", "left": "Выход", "unknown": "Не определён", "partial": "Частичный итог"}
COLORS = {"ally": theme.OK, "opponent": theme.KILLER, "both": theme.UNCERTAIN_TEXT, "unknown": theme.MUTED}
PAGE = 100


def open_players(parent, fetch, language, character, date, perks, open_match):
    L = lambda s: translate(language, s)
    win = tk.Toplevel(parent)
    win.title(L("DBD Tracker · Игроки"))
    win.configure(bg=theme.BG)
    win.geometry(f"{min(1120,win.winfo_screenwidth()-40)}x{min(720,win.winfo_screenheight()-90)}")
    win.minsize(min(750,win.winfo_screenwidth()-60),min(460,win.winfo_screenheight()-100))
    theme.dark_titlebar(win)
    shell = ttk.Frame(win, padding=20)
    shell.pack(fill="both", expand=True)
    state = {"players": [], "matches": {}, "key": None, "page": 0, "sort": "matches", "desc": True,
             "visible": [], "profile_page": 0, "after": None}
    listing = ttk.Frame(shell)
    profile = ttk.Frame(shell)
    listing.pack(fill="both", expand=True)

    def close():
        if state["after"] is not None:
            win.after_cancel(state["after"])
            state["after"] = None
        win.destroy()
    win.protocol("WM_DELETE_WINDOW",close)
    def on_destroy(event):
        if event.widget is win and state["after"] is not None:
            win.after_cancel(state["after"])
            state["after"] = None
    win.bind("<Destroy>",on_destroy)

    def table(parent, columns, headings, widths):
        area = ttk.Frame(parent)
        area.pack(fill="both", expand=True)
        tree = ttk.Treeview(area, columns=columns, show="headings", selectmode="browse")
        for k, h, w in zip(columns, headings, widths):
            tree.heading(k, text=L(h))
            tree.column(k, width=w, minwidth=70, anchor="w" if k in ("nick", "character", "date", "first", "last", "relation") else "center")
        for key, color in COLORS.items():
            for parity, bg in enumerate((theme.SURFACE, theme.BG)):
                tree.tag_configure(f"{key}{parity}", foreground=color, background=bg)
        v = ttk.Scrollbar(area, orient="vertical", command=tree.yview)
        h = ttk.Scrollbar(area, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=v.set, xscrollcommand=h.set)
        area.columnconfigure(0, weight=1); area.rowconfigure(0, weight=1)
        tree.grid(row=0,column=0,sticky="nsew"); v.grid(row=0,column=1,sticky="ns"); h.grid(row=1,column=0,sticky="ew")
        return tree

    title = ttk.Frame(listing); title.pack(fill="x")
    ttk.Label(title, text=L("Игроки"), style="Heading.TLabel").pack(side="left")
    totals = tk.StringVar()
    ttk.Label(title, textvariable=totals, style="Muted.TLabel").pack(side="right")
    ttk.Label(listing,text=L("Учёт по видимому нику, а не ID аккаунта. Совпадающие ники могут принадлежать разным людям."),style="Muted.TLabel",wraplength=850).pack(anchor="w",pady=(6,12))
    toolbar = ttk.Frame(listing); toolbar.pack(fill="x",pady=(0,9))
    query = tk.StringVar()
    ttk.Label(toolbar,text=L("Поиск")).pack(side="left",padx=(0,8))
    search = ttk.Entry(toolbar,textvariable=query,width=26)
    search.pack(side="left",fill="x",expand=True)
    options = {"": "Все игроки", "ally": "Союзники", "opponent": "Противники", "both": "Друг / враг", "unknown": "Не определено"}
    selection = tk.StringVar(value=L(options[""]))
    combo = ttk.Combobox(toolbar,values=[L(x) for x in options.values()],textvariable=selection,state="readonly",width=20)
    combo.pack(side="left",padx=10)
    repeats = tk.BooleanVar()
    ttk.Checkbutton(toolbar,text=L("Только повторные"),variable=repeats,command=lambda:render(True)).pack(side="left")
    cols = ("nick","matches","relation","first","last")
    headings = ("Ник","Матчей","Отношение","Первая встреча","Последняя встреча")
    tree = table(listing,cols,headings,(240,90,150,170,170))
    nav = ttk.Frame(listing); nav.pack(fill="x",pady=(8,0))
    page_text = tk.StringVar()
    ttk.Label(nav,textvariable=page_text,style="Muted.TLabel").pack(side="left")
    def turn(delta):
        state["page"] += delta; render()
    nxt = ttk.Button(nav,text=L("Далее ›"),command=lambda:turn(1)); nxt.pack(side="right")
    prev = ttk.Button(nav,text=L("‹ Назад"),command=lambda:turn(-1)); prev.pack(side="right",padx=8)
    footer = ttk.Frame(listing); footer.pack(fill="x",pady=(12,0))
    ttk.Button(footer,text=L("Закрыть"),command=close).pack(side="left")
    open_button = ttk.Button(footer,text=L("Открыть профиль"),style="Accent.TButton",command=lambda:show_profile())
    open_button.pack(side="right")
    notice = tk.StringVar()
    ttk.Label(footer,textvariable=notice,style="Muted.TLabel").pack(side="left",padx=12)

    def current_player():
        selected = tree.selection()
        return state["visible"][int(selected[0])] if selected and int(selected[0]) < len(state["visible"]) else None

    def enable(*_):
        open_button.configure(state="normal" if current_player() else "disabled")

    def render(reset=False):
        p = current_player()
        key = p.key if p else None
        if reset: state["page"] = 0
        relation = next((k for k,v in options.items() if L(v)==selection.get()),"")
        found = filter_players(state["players"],query.get(),relation,repeats.get(),state["sort"],state["desc"])
        pages = max(1,(len(found)+PAGE-1)//PAGE)
        state["page"] = min(max(state["page"],0),pages-1)
        offset = state["page"]*PAGE
        tree.delete(*tree.get_children())
        state["visible"] = found[offset:offset+PAGE]
        for i,p in enumerate(state["visible"]):
            tree.insert("","end",iid=str(i),values=(p.nick,p.matches,L(RELATIONS[p.relation]),date(p.first) or "—",date(p.last) or "—"),tags=(f"{p.relation}{i%2}",))
            if p.key == key: tree.selection_set(str(i)); tree.see(str(i))
        totals.set(L("Игроков: {count} · Повторно: {repeat}").format(count=len(state["players"]),repeat=sum(p.matches>1 for p in state["players"])))
        notice.set(L("Игроки не найдены.") if not found else L("Найдено: {count}").format(count=len(found)))
        page_text.set(L("Страница {page} из {pages}").format(page=state["page"]+1,pages=pages))
        prev.configure(state="normal" if state["page"] else "disabled")
        nxt.configure(state="normal" if state["page"]+1<pages else "disabled")
        for k,h in zip(cols,headings):
            tree.heading(k,text=L(h)+((" ▼" if state["desc"] else " ▲") if k==state["sort"] else ""))
        enable()

    def sort_by(key):
        state["desc"] = not state["desc"] if state["sort"]==key else key!="nick"
        state["sort"] = key
        render(True)
    for k in cols: tree.heading(k,command=lambda k=k:sort_by(k))

    def search_changed(*_):
        if state["after"] is not None: win.after_cancel(state["after"])
        def apply():
            state["after"] = None
            render(True)
        state["after"] = win.after(140,apply)
    query.trace_add("write",search_changed)
    combo.bind("<<ComboboxSelected>>",lambda _:render(True))
    tree.bind("<<TreeviewSelect>>",enable)
    tree.bind("<Double-1>",lambda e:show_profile() if tree.identify_row(e.y) else None)
    tree.bind("<Return>",lambda _:show_profile())

    # Profile replaces the directory in the same window. The viewport remains bounded.
    top = ttk.Frame(profile); top.pack(fill="x")
    ttk.Button(top,text=L("Назад к игрокам"),command=lambda:back_to_list()).pack(side="left",padx=(0,12))
    profile_name = tk.StringVar()
    ttk.Label(top,textvariable=profile_name,style="Heading.TLabel").pack(side="left",fill="x",expand=True)
    summary = tk.StringVar()
    ttk.Label(profile,textvariable=summary,wraplength=900).pack(anchor="w",pady=(12,5))
    dates = tk.StringVar()
    ttk.Label(profile,textvariable=dates,style="Muted.TLabel",wraplength=900).pack(anchor="w",pady=(0,6))
    ambiguity = tk.StringVar()
    ttk.Label(profile,textvariable=ambiguity,style="Muted.TLabel",wraplength=900).pack(anchor="w",pady=(0,8))
    hist = table(profile,("date","id","character","role","relation","score","outcome"),("Дата","Матч","Персонаж","Роль игрока","Отношение","Очки","Исход"),(145,65,190,100,115,85,130))
    profile_nav = ttk.Frame(profile); profile_nav.pack(fill="x",pady=(6,0))
    profile_page = tk.StringVar()
    ttk.Label(profile_nav,textvariable=profile_page,style="Muted.TLabel").pack(side="left")
    def profile_turn(delta):
        state["profile_page"]+=delta; render_profile()
    pn=ttk.Button(profile_nav,text=L("Далее ›"),command=lambda:profile_turn(1));pn.pack(side="right")
    pp=ttk.Button(profile_nav,text=L("‹ Назад"),command=lambda:profile_turn(-1));pp.pack(side="right",padx=8)
    detail = tk.StringVar()
    ttk.Label(profile,textvariable=detail,wraplength=900,justify="left").pack(anchor="w",pady=(10,6))
    perk_frame = ttk.Frame(profile); perk_frame.pack(fill="x")
    perk_vars = [tk.StringVar() for _ in range(4)]
    for i,var in enumerate(perk_vars):
        perk_frame.columnconfigure(i,weight=1,uniform="perks")
        ttk.Label(perk_frame,textvariable=var,style="Surface.TLabel",wraplength=170,padding=8).grid(row=0,column=i,sticky="nsew",padx=(0,5))
    action = ttk.Frame(profile); action.pack(fill="x",pady=(12,0))
    ttk.Button(action,text=L("Закрыть"),command=close).pack(side="left")
    match_button = ttk.Button(action,text=L("Открыть матч"),style="Accent.TButton",command=lambda:edit_selected())
    match_button.pack(side="right")
    state["profile_visible"] = []

    def selected_encounter():
        sel=hist.selection()
        return state["profile_visible"][int(sel[0])] if sel and int(sel[0])<len(state["profile_visible"]) else None

    def show_detail(*_):
        e=selected_encounter()
        match_button.configure(state="normal" if e else "disabled")
        detail.set(L("Выбери встречу, чтобы увидеть перки.") if not e else
                   f"{L('Моя роль')}: {L(ROLES.get(e.my_role,'Не определена'))}  ·  {L('Мой персонаж')}: {character(e.my_character)}  |  {L('Перки игрока')}")
        for var,value in zip(perk_vars,perks(e) if e else ("—",)*4): var.set(value)

    def edit_selected():
        e=selected_encounter()
        if e: open_match(e.match_id,win)
    hist.bind("<<TreeviewSelect>>",show_detail)
    hist.bind("<Double-1>",lambda e:edit_selected() if hist.identify_row(e.y) else None)
    hist.bind("<Return>",lambda _:edit_selected())

    def render_profile():
        p=next((p for p in state["players"] if p.key==state["key"]),None)
        if p is None:
            back_to_list();return
        old=selected_encounter()
        profile_name.set(p.nick)
        summary.set(L("Матчей: {total} · Друг: {ally} · Враг: {enemy}").format(total=p.matches,ally=p.ally_matches,enemy=p.opponent_matches))
        dates.set(f"{L('Первая встреча')}: {date(p.first) or '—'}  |  {L('Последняя встреча')}: {date(p.last) or '—'}")
        ambiguity.set(L("В одном матче есть одинаковые ники. Такие строки считаются одной встречей.") if p.ambiguous else "")
        pages=max(1,(len(p.encounters)+PAGE-1)//PAGE)
        state["profile_page"]=min(max(state["profile_page"],0),pages-1)
        start=state["profile_page"]*PAGE
        hist.delete(*hist.get_children())
        state["profile_visible"]=p.encounters[start:start+PAGE]
        chosen=None
        for i,e in enumerate(state["profile_visible"]):
            outcome=encounter_outcome(e,state["matches"].get(e.match_id))
            hist.insert("","end",iid=str(i),values=(date(e.date),e.match_id,character(e.character),L(ROLES.get(e.role,"Не определена")),L(RELATIONS.get(e.relation,"Не определено")),f"{e.score:,}".replace(","," ") if e.score>=0 else "—",L(OUTCOMES.get(outcome,outcome))),tags=(f"{e.relation if e.relation in COLORS else 'unknown'}{i%2}",))
            if old and (old.match_id,old.slot)==(e.match_id,e.slot): chosen=str(i)
        if state["profile_visible"]: hist.selection_set(chosen or "0");hist.see(chosen or "0")
        profile_page.set(L("Страница {page} из {pages}").format(page=state["profile_page"]+1,pages=pages))
        pp.configure(state="normal" if state["profile_page"] else "disabled")
        pn.configure(state="normal" if state["profile_page"]+1<pages else "disabled")
        show_detail()

    def show_profile():
        p=current_player()
        if p:
            state["key"]=p.key;state["profile_page"]=0
            hist.delete(*hist.get_children());state["profile_visible"]=[]
            listing.pack_forget();profile.pack(fill="both",expand=True);render_profile()

    def back_to_list():
        state["key"]=None
        profile.pack_forget();listing.pack(fill="both",expand=True);render()

    def refresh():
        entries, matches = fetch()
        state["players"]=build_players(entries)
        state["matches"]=matches
        render()
        if state["key"] is not None: render_profile()

    win.refresh_players=refresh
    try: refresh()
    except Exception:
        close()
        raise
    search.focus_set()
    return win
