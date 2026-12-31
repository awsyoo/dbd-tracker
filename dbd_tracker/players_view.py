"""Local player directory and encounter drill-down."""
from datetime import datetime
from tkinter import ttk, simpledialog, messagebox
import webbrowser
import sqlite3
import tkinter as tk
from dbd_tracker.localization import translate
from dbd_tracker import desktop_theme as theme
from dbd_tracker.ui_controls import search_field
from dbd_tracker.player_directory import build_players, filter_players, encounter_outcome
from dbd_tracker.player_profile_view import loadouts_tab,graph_tab
from dbd_tracker.perk_icon_view import PerkSlot
from dbd_tracker.perk_icons import NOT_RECORDED
from dbd_tracker.portrait_view import PortraitRows

RELATIONS = {"ally": "Друг", "opponent": "Враг", "both": "Друг / враг", "unknown": "Не определено"}
ROLES = {"survivor": "Выживший", "killer": "Убийца"}
OUTCOMES = {"dead": "Погиб", "sacrificed": "Пожертвован", "escaped": "Побег", "left": "Выход", "unknown": "Не определён", "partial": "Частичный итог"}
COLORS = {"ally": theme.OK, "opponent": theme.KILLER, "both": theme.UNCERTAIN_TEXT, "unknown": theme.MUTED}
PAGE = 100


def open_players(parent, fetch, language, character, date, perks, open_match, *, embedded=False,
                 decode=None, perk_name=None, twitch=lambda _:[],
                 set_identity=None, open_history=None, open_timeline=None, open_graph=None, artwork=None, portraits=None):
    L = lambda s: translate(language, s)
    T = lambda ru,en: ru if language=="ru" else en
    open_history=open_history or (lambda mid:open_match(mid,win))
    if decode is None:
        import json
        decode=lambda value,role:tuple(json.loads(value))
    perk_name=perk_name or (lambda name:name)
    win=theme.page_window(parent,L("DBD Tracker · Игроки"),(1120, 720),(750, 460),embedded)
    shell = ttk.Frame(win, padding=20)
    shell.pack(fill="both", expand=True)
    state = {"players": [], "matches": {}, "key": None, "page": 0, "sort": "matches", "desc": True,
             "visible": [], "profile_page": 0, "after": None, "tab": "matches"}
    listing = ttk.Frame(shell)
    profile = ttk.Frame(shell)
    listing.pack(fill="both", expand=True)

    def close():
        if state["after"] is not None:
            win.after_cancel(state["after"])
            state["after"] = None
        win.destroy()
    if not embedded:win.protocol("WM_DELETE_WINDOW",close)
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
    totals = tk.StringVar(master=win)
    ttk.Label(title, textvariable=totals, style="Muted.TLabel").pack(side="right")
    ttk.Label(listing,text=T("Ники не являются ID аккаунта. При обнаружении совпадений в одном матче встречи разделяются; метки личности можно задать вручную.","Nicknames are not account IDs. Collisions within a match split encounters; you can assign identity labels manually."),style="Muted.TLabel",wraplength=850).pack(anchor="w",pady=(6,12))
    toolbar = ttk.Frame(listing); toolbar.pack(fill="x",pady=(0,9))
    query = tk.StringVar(master=win)
    ttk.Label(toolbar,text=L("Поиск")).pack(side="left",padx=(0,8))
    search_box,search=search_field(toolbar,query,L("Очистить"),26)
    search_box.pack(side="left",fill="x",expand=True)
    options = {"": "Все игроки", "ally": "Союзники", "opponent": "Противники", "both": "Друг / враг", "unknown": "Не определено"}
    selection = tk.StringVar(master=win,value=L(options[""]))
    combo = ttk.Combobox(toolbar,values=[L(x) for x in options.values()],textvariable=selection,state="readonly",width=20)
    combo.pack(side="left",padx=10)
    repeats = tk.BooleanVar(master=win)
    ttk.Checkbutton(toolbar,text=L("Только повторные"),variable=repeats,command=lambda:render(True)).pack(side="left")
    cols = ("nick","matches","relation","first","last")
    headings = ("Ник","Матчей","Отношение","Первая встреча","Последняя встреча")
    tree = table(listing,cols,headings,(240,90,150,170,170))
    nav = ttk.Frame(listing); nav.pack(fill="x",pady=(8,0))
    page_text = tk.StringVar(master=win)
    ttk.Label(nav,textvariable=page_text,style="Muted.TLabel").pack(side="left")
    def turn(delta):
        state["page"] += delta; render()
    nxt = ttk.Button(nav,text=L("Далее ›"),command=lambda:turn(1)); nxt.pack(side="right")
    prev = ttk.Button(nav,text=L("‹ Назад"),command=lambda:turn(-1)); prev.pack(side="right",padx=8)
    footer = ttk.Frame(listing); footer.pack(fill="x",pady=(12,0))
    if not embedded:ttk.Button(footer,text=L("Закрыть"),command=close).pack(side="left")
    open_button = ttk.Button(footer,text=L("Открыть профиль"),style="Accent.TButton",command=lambda:show_profile())
    open_button.pack(side="right")
    graph_button=ttk.Button(footer,text=T("Граф знакомств","Encounter graph"),command=lambda:open_graph(current_player().key if current_player() else None) if open_graph else show_profile("graph"))
    graph_button.pack(side="right",padx=8)
    notice = tk.StringVar(master=win)
    ttk.Label(footer,textvariable=notice,style="Muted.TLabel").pack(side="left",padx=12)

    # Reserve space for the controls before assigning the remaining height to the table.
    for widget in (tree.master, nav, footer): widget.pack_forget()
    footer.pack(side="bottom",fill="x",pady=(12,0))
    nav.pack(side="bottom",fill="x",pady=(8,0))
    tree.master.pack(fill="both",expand=True)

    def current_player():
        selected = tree.selection()
        return state["visible"][int(selected[0])] if selected and int(selected[0]) < len(state["visible"]) else None

    def enable(*_):
        open_button.configure(state="normal" if current_player() else "disabled")
        graph_button.configure(state="normal" if open_graph or current_player() else "disabled")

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
            tree.insert("","end",iid=str(i),values=(p.label,p.matches,L(RELATIONS[p.relation]),date(p.first) or "—",date(p.last) or "—"),tags=(f"{p.relation}{i%2}",))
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
    profile_name = tk.StringVar(master=win)
    ttk.Label(top,textvariable=profile_name,style="Heading.TLabel",wraplength=620).pack(side="left",fill="x",expand=True)
    summary = tk.StringVar(master=win)
    ttk.Label(profile,textvariable=summary,wraplength=900).pack(anchor="w",pady=(12,5))
    dates = tk.StringVar(master=win)
    ttk.Label(profile,textvariable=dates,style="Muted.TLabel",wraplength=900).pack(anchor="w",pady=(0,6))
    ambiguity = tk.StringVar(master=win)
    ttk.Label(profile,textvariable=ambiguity,style="Muted.TLabel",wraplength=850).pack(anchor="w",pady=(0,5))
    twitch_bar=ttk.Frame(profile);twitch_bar.pack(fill="x",pady=(0,8))
    twitch_text=tk.StringVar(master=win)
    ttk.Label(twitch_bar,textvariable=twitch_text,style="Muted.TLabel",wraplength=700).pack(side="left",fill="x",expand=True)
    twitch_menu=tk.Menu(twitch_bar,tearoff=False)
    twitch_btn=ttk.Menubutton(twitch_bar,text=T("Открыть Twitch","Open Twitch"),menu=twitch_menu);twitch_btn.pack(side="right")
    tabs=ttk.Frame(profile);tabs.pack(fill="x",pady=(0,8))
    tab_labels={"matches":T("Матчи","Matches"),"loadouts":T("Персонажи и перки","Characters & perks"),
                "graph":T("Граф знакомств","Encounter graph")}
    tab_buttons={}
    for key,label in tab_labels.items():
        b=ttk.Button(tabs,text=label,style="Tab.TButton",command=lambda k=key:switch_tab(k))
        b.pack(side="left",padx=(0,4));tab_buttons[key]=b
    panels={k:ttk.Frame(profile) for k in tab_labels}
    history_panel=panels["matches"]
    history_panel.pack(fill="both",expand=True)
    hist = table(history_panel,("date","id","character","role","relation","score","outcome"),("Дата","Матч","Персонаж","Роль игрока","Отношение","Очки","Исход"),(145,65,190,100,115,85,130))
    hist.configure(height=5)
    history_portraits=PortraitRows(hist,portraits)
    profile_nav = ttk.Frame(history_panel); profile_nav.pack(fill="x",pady=(6,0))
    profile_page = tk.StringVar(master=win)
    ttk.Label(profile_nav,textvariable=profile_page,style="Muted.TLabel").pack(side="left")
    def profile_turn(delta):
        state["profile_page"]+=delta; render_profile()
    pn=ttk.Button(profile_nav,text=L("Далее ›"),command=lambda:profile_turn(1));pn.pack(side="right")
    pp=ttk.Button(profile_nav,text=L("‹ Назад"),command=lambda:profile_turn(-1));pp.pack(side="right",padx=8)
    detail = tk.StringVar(master=win)
    detail_label=ttk.Label(history_panel,textvariable=detail,wraplength=900,justify="left")
    detail_label.pack(anchor="w",pady=(10,6))
    perk_frame = ttk.Frame(history_panel); perk_frame.pack(fill="x")
    perk_vars = [tk.StringVar(master=win) for _ in range(4)]
    perk_icons=[]
    for i,var in enumerate(perk_vars):
        perk_frame.columnconfigure(i,weight=1,uniform="perks")
        tile=ttk.Frame(perk_frame,style="Surface.TFrame",padding=(6,6))
        tile.grid(row=0,column=i,sticky="nsew",padx=(0,5))
        icon=PerkSlot(tile,artwork,size=38,style="Surface.TLabel");icon.pack(side="left",padx=(0,6))
        perk_icons.append(icon)
        ttk.Label(tile,textvariable=var,style="Surface.TLabel",wraplength=115,justify="left").pack(side="left",fill="both",expand=True)
    action = ttk.Frame(history_panel); action.pack(fill="x",pady=(12,0))
    if not embedded:ttk.Button(action,text=L("Закрыть"),command=close).pack(side="left")
    match_button = ttk.Button(action,text=L("Открыть матч"),style="Accent.TButton",command=lambda:edit_selected())
    match_button.pack(side="right")
    history_button=ttk.Button(action,text=T("В историю матчей","Go to match history"),command=lambda:visit_history())
    history_button.pack(side="right",padx=6)
    timeline_button=ttk.Button(action,text=T("Хронология матча","Match timeline"),command=lambda:visit_timeline())
    if open_timeline:timeline_button.pack(side="right",padx=4)
    identity_button=ttk.Button(action,text=T("Уточнить личность","Set identity"),command=lambda:edit_identity())
    if set_identity:identity_button.pack(side="left",padx=(0,6))
    for widget in (hist.master, profile_nav, detail_label, perk_frame, action): widget.pack_forget()
    action.pack(side="bottom",fill="x",pady=(12,0))
    perk_frame.pack(side="bottom",fill="x")
    detail_label.pack(side="bottom",anchor="w",pady=(10,6))
    profile_nav.pack(side="bottom",fill="x",pady=(6,0))
    hist.master.pack(fill="both",expand=True)
    state["profile_visible"] = []

    def selected_encounter():
        sel=hist.selection()
        return state["profile_visible"][int(sel[0])] if sel and int(sel[0])<len(state["profile_visible"]) else None

    def show_detail(*_):
        e=selected_encounter()
        for b in (match_button,history_button,timeline_button,identity_button):
            b.configure(state="normal" if e else "disabled")
        detail.set(L("Выбери встречу, чтобы увидеть перки.") if not e else
                   f"{L('Моя роль')}: {L(ROLES.get(e.my_role,'Не определена'))}  ·  {L('Мой персонаж')}: {character(e.my_character)}  |  {L('Перки игрока')}")
        values=decode(e.perks_json,e.role) if e else ()
        for i,(var,value,icon) in enumerate(zip(perk_vars,perks(e) if e else ("—",)*4,perk_icons)):
            var.set(value)
            icon.show(e.role if e else "",values[i] if i<len(values) else NOT_RECORDED)

    def edit_selected():
        e=selected_encounter()
        if e: open_match(e.match_id,win)
    def visit_history():
        e=selected_encounter()
        if e:open_history(e.match_id)
    def visit_timeline():
        e=selected_encounter()
        if e and open_timeline:open_timeline(e.match_id)
    def edit_identity():
        e=selected_encounter()
        if not e or not set_identity:return
        label=simpledialog.askstring(T("Локальная метка личности","Local identity label"),
             T("Укажи одинаковую метку только для встреч, где ты уверен, что это тот же игрок. Пустая строка удаляет метку.",
               "Use the same label only for encounters you know involve the same player. An empty value clears the label."),
             initialvalue=e.identity,parent=win)
        if label is None:return
        try:
            set_identity(e.match_id,e.slot,e.nick,label)
            refresh()
            open_encounter(e.match_id,e.slot)
        except (ValueError, OSError, sqlite3.Error) as exc:
            messagebox.showerror("DBD Tracker",str(exc),parent=win)
    hist.bind("<<TreeviewSelect>>",show_detail)
    hist.bind("<Double-1>",lambda e:edit_selected() if hist.identify_row(e.y) else None)
    hist.bind("<Return>",lambda _:edit_selected())

    def render_profile():
        p=next((p for p in state["players"] if p.key==state["key"]),None)
        if p is None:
            back_to_list();return
        old=selected_encounter()
        profile_name.set(p.label)
        summary.set(L("Матчей: {total} · Друг: {ally} · Враг: {enemy}").format(total=p.matches,ally=p.ally_matches,enemy=p.opponent_matches))
        dates.set(f"{L('Первая встреча')}: {date(p.first) or '—'}  |  {L('Последняя встреча')}: {date(p.last) or '—'}")
        if p.identity:
            ambiguity.set(T("Личность уточнена вручную. Это не подтверждённый ID аккаунта.","Manually labeled identity, not a verified account ID."))
        elif p.ambiguous:
            ambiguity.set(T("Ник неоднозначен: встреча не объединена с другими без подтверждения.","Ambiguous nickname: encounter kept separate without confirmation."))
        else:
            ambiguity.set(T("Предварительная карточка по видимому нику; личность не подтверждена.","Provisional profile by visible nickname; identity not verified."))
        twitch_menu.delete(0,"end")
        links=[] if p.ambiguous else twitch(p.nick)
        if links:
            twitch_text.set(T("Twitch (возможное совпадение): ","Twitch (possible match): ")+", ".join(login for login,_ in links[:3]))
            for login,checked in links:
                checked_date=datetime.fromtimestamp(checked).strftime("%d.%m.%Y %H:%M")
                twitch_menu.add_command(label=f"{login} · {checked_date}",command=lambda n=login:webbrowser.open("https://www.twitch.tv/"+n))
        else:
            twitch_text.set(T("Twitch: неоднозначная личность","Twitch: ambiguous identity") if p.ambiguous else T("Twitch: канал не записан","Twitch: no channel recorded"))
        twitch_btn.configure(state="normal" if links else "disabled")
        pages=max(1,(len(p.encounters)+PAGE-1)//PAGE)
        state["profile_page"]=min(max(state["profile_page"],0),pages-1)
        start=state["profile_page"]*PAGE
        hist.delete(*hist.get_children());history_portraits.clear()
        state["profile_visible"]=p.encounters[start:start+PAGE]
        chosen=None
        for i,e in enumerate(state["profile_visible"]):
            outcome=encounter_outcome(e,state["matches"].get(e.match_id))
            hist.insert("","end",iid=str(i),image=history_portraits.image(e.role,e.character),values=(date(e.date),e.match_id,character(e.character),L(ROLES.get(e.role,"Не определена")),L(RELATIONS.get(e.relation,"Не определено")),f"{e.score:,}".replace(","," ") if e.score>=0 else "—",L(OUTCOMES.get(outcome,outcome))),tags=(f"{e.relation if e.relation in COLORS else 'unknown'}{i%2}",))
            if old and (old.match_id,old.slot)==(e.match_id,e.slot): chosen=str(i)
        if state["profile_visible"]: hist.selection_set(chosen or "0");hist.see(chosen or "0")
        profile_page.set(L("Страница {page} из {pages}").format(page=state["profile_page"]+1,pages=pages))
        pp.configure(state="normal" if state["profile_page"] else "disabled")
        pn.configure(state="normal" if state["profile_page"]+1<pages else "disabled")
        show_detail()
        switch_tab(state["tab"])

    def switch_tab(key):
        state["tab"]=key
        for k,panel in panels.items():
            panel.pack_forget()
            tab_buttons[k].configure(style="TabActive.TButton" if k==key else "Tab.TButton")
        panels[key].pack(fill="both",expand=True)
        p=next((p for p in state["players"] if p.key==state["key"]),None)
        if not p:return
        if key=="loadouts":loadouts_tab(panels[key],p,state["matches"],decode,character,perk_name,language,artwork=artwork,portraits=portraits)
        elif key=="graph":graph_tab(panels[key],p,state["players"],language,show_key,open_history,open_graph)

    def show_key(key,tab="matches"):
        p=next((p for p in state["players"] if p.key==key),None)
        if not p:return
        state["key"]=p.key;state["profile_page"]=0;state["tab"]=tab
        hist.delete(*hist.get_children());state["profile_visible"]=[]
        listing.pack_forget();profile.pack(fill="both",expand=True);render_profile()

    def open_encounter(mid,slot):
        p=next((p for p in state["players"] if any(e.match_id==mid and e.slot==slot for e in p.encounters)),None)
        if not p:return False
        show_key(p.key)
        index=next(i for i,e in enumerate(p.encounters) if e.match_id==mid and e.slot==slot)
        state["profile_page"]=index//PAGE;render_profile()
        hist.selection_set(str(index%PAGE));hist.see(str(index%PAGE));show_detail()
        return True

    def show_profile(tab="matches"):
        p=current_player()
        if p:show_key(p.key,tab)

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
    win.open_encounter=open_encounter
    win.open_player=show_key
    try: refresh()
    except Exception:
        close()
        raise
    search.focus_set()
    return win
