"""Character directory, local match history and character-specific builds."""
import tkinter as tk
from tkinter import ttk
from dbd_tracker import desktop_theme as theme
from dbd_tracker.ui_controls import search_field
from dbd_tracker.localization import translate
from dbd_tracker.character_stats import build_character_stats, sort_characters
from dbd_tracker.perk_icon_view import PerkRows,PerkSlot
from dbd_tracker.portrait_view import PortraitRows,PortraitLabel

PAGE = 100
ROLES = {"survivor":"Выживший","killer":"Убийца"}
RELATIONS = {"self":"Я","ally":"Друг","opponent":"Враг","unknown":"Не определено"}
OUTCOMES = {"escaped":"Побег","dead":"Погиб","sacrificed":"Пожертвован","left":"Выход","unknown":"Не определён"}


def open_characters(parent, fetch, catalog, language, display_character, search_character,
                    display_perk, date, open_match, *, embedded=False, artwork=None, portraits=None, import_artwork=None):
    L=lambda s:translate(language,s)
    win=theme.page_window(parent,L("DBD Tracker · Персонажи"),(1200, 750),(790, 500),embedded)
    shell=ttk.Frame(win,padding=20);shell.pack(fill="both",expand=True)
    listing=ttk.Frame(shell);listing.pack(fill="both",expand=True)
    profile=ttk.Frame(shell)
    state={"observations":(),"summary":None,"visible":[],"key":None,"sort":"picks","desc":True,
           "after":None,"profile_tab":"history","profile_rows":[],"profile_page":0,"profile_data":None,"builds":None}

    def close():
        if state["after"] is not None:win.after_cancel(state["after"]);state["after"]=None
        win.destroy()
    def on_destroy(event):
        if event.widget is win and state["after"] is not None:
            win.after_cancel(state["after"]);state["after"]=None
    if not embedded:win.protocol("WM_DELETE_WINDOW",close)
    win.bind("<Destroy>",on_destroy)

    def name(key):
        return display_character(key) if key else L("Не определён")
    def pct(v):
        if v is None:return "—"
        return f"{v*100:.1f}%".replace(".","," if language=="ru" else ".")
    def number(v):
        if v is None:return "—"
        return f"{v:,.0f}".replace(","," ")
    def build_name(perks):
        return " · ".join(display_perk(p) if p else L("Нет перка") for p in perks)

    def make_table(parent,cols,headings,widths):
        frame=ttk.Frame(parent);frame.pack(fill="both",expand=True)
        tree=ttk.Treeview(frame,columns=cols,show="headings",selectmode="browse")
        for c,h,w in zip(cols,headings,widths):
            tree.heading(c,text=L(h));tree.column(c,width=w,minwidth=65,anchor="w" if c in ("name","date","relation") else "center",stretch=c=="name")
        for i,bg in enumerate((theme.SURFACE,theme.BG)):
            for style,fg in (("normal",theme.TEXT),("small",theme.UNCERTAIN_TEXT),("missing",theme.MUTED),
                             ("ally",theme.OK),("opponent",theme.KILLER),("self",theme.TEXT),("unknown",theme.MUTED)):
                tree.tag_configure(f"{style}{i}",background=bg,foreground=fg)
        vs=ttk.Scrollbar(frame,orient="vertical",command=tree.yview)
        hs=ttk.Scrollbar(frame,orient="horizontal",command=tree.xview)
        tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
        frame.columnconfigure(0,weight=1);frame.rowconfigure(0,weight=1)
        tree.grid(row=0,column=0,sticky="nsew");vs.grid(row=0,column=1,sticky="ns");hs.grid(row=1,column=0,sticky="ew")
        return tree

    listing_head=ttk.Frame(listing);listing_head.pack(fill="x")
    ttk.Label(listing_head,text=L("Персонажи"),style="Heading.TLabel").pack(side="left")
    if import_artwork:ttk.Button(listing_head,text="Импорт изображений" if language=="ru" else "Import artwork",style="Toolbar.TButton",command=import_artwork).pack(side="right")
    filters=ttk.Frame(listing);filters.pack(fill="x",pady=(12,10))
    sources={"self":"Мои","others":"Другие игроки","ally":"Союзники","opponent":"Противники","unknown":"Не определено","all":"Все участники"}
    periods={None:"За всё время",7:"Последние 7 дней",30:"Последние 30 дней",90:"Последние 90 дней"}
    selectors={}
    for col,(key,label,options,default) in enumerate((("role","Роль игрока",ROLES,"survivor"),
                         ("source","Участники",sources,"self"),("period","Период",periods,None))):
        box=ttk.Frame(filters);box.grid(row=0,column=col,sticky="ew",padx=(0,12 if col<2 else 0))
        filters.columnconfigure(col,weight=1)
        ttk.Label(box,text=L(label),style="Column.TLabel").pack(anchor="w",pady=(0,3))
        var=tk.StringVar(master=win,value=L(options[default]))
        combo=ttk.Combobox(box,textvariable=var,values=[L(v) for v in options.values()],state="readonly",width=18)
        combo.pack(fill="x");combo.bind("<<ComboboxSelected>>",lambda _:recalculate())
        selectors[key]=(var,options)
    def selected(key):
        var,opts=selectors[key];return next(k for k,v in opts.items() if L(v)==var.get())

    summary=tk.StringVar(master=win)
    ttk.Label(listing,textvariable=summary,style="Muted.TLabel",wraplength=1000).pack(anchor="w",pady=(0,10))
    bar=ttk.Frame(listing);bar.pack(fill="x",pady=(0,8))
    query=tk.StringVar(master=win);unused=tk.BooleanVar(master=win)
    ttk.Label(bar,text=L("Поиск"),style="Muted.TLabel").pack(side="left",padx=(0,8))
    search_box,search=search_field(bar,query,L("Очистить"),24);search_box.pack(side="left",fill="x",expand=True)
    ttk.Checkbutton(bar,text=L("Показать без матчей"),variable=unused,command=lambda:render()).pack(side="left",padx=10)
    cols=("name","matches","picks","share","known","rate","score","last")
    headings=("Персонаж","Матчей","Выборов","Частота выбора","Исходов известно","Побеги, %","Средние очки","Последняя встреча")
    tree=make_table(listing,cols,headings,(220,80,80,115,125,105,125,150))
    character_pictures=PortraitRows(tree,portraits)
    notice=tk.StringVar(master=win)
    ttk.Label(listing,textvariable=notice,style="Muted.TLabel",wraplength=1000).pack(anchor="w",pady=(8,0))
    foot=ttk.Frame(listing);foot.pack(fill="x",pady=(10,0))
    if not embedded:ttk.Button(foot,text=L("Закрыть"),command=close).pack(side="left")
    open_button=ttk.Button(foot,text=L("Открыть профиль"),style="Accent.TButton",command=lambda:show_profile())
    open_button.pack(side="right")

    def current():
        sel=tree.selection()
        return state["visible"][int(sel[0])] if sel and int(sel[0])<len(state["visible"]) else None

    def enable(*_):
        open_button.configure(state="normal" if current() else "disabled")
    tree.bind("<<TreeviewSelect>>",enable)
    tree.bind("<Double-1>",lambda e:show_profile() if tree.identify_row(e.y) else None)
    tree.bind("<Return>",lambda _:show_profile())

    def render():
        a=state["summary"]
        if a is None:return
        old=current();q=query.get().strip()
        rows=[r for r in a.rows if (r.picks or unused.get()) and
              (not q or search_character(r.name,q) or (not r.name and q.casefold() in name("").casefold()))]
        rows=sort_characters(rows,state["sort"],state["desc"],name)
        tree.delete(*tree.get_children());character_pictures.clear();state["visible"]=rows
        chosen=None
        for i,r in enumerate(rows):
            group="missing" if r.known==0 else "small" if r.known<10 else "normal"
            tree.insert("","end",iid=str(i),image=character_pictures.image(selected("role"),r.name),values=(name(r.name),r.matches,r.picks,pct(r.share),r.known,pct(r.result_rate),
                        number(r.average_score),date(r.last) or "—"),tags=(f"{group}{i%2}",))
            if old and old.name==r.name:chosen=str(i)
        if chosen is not None:tree.selection_set(chosen);tree.see(chosen)
        summary.set(L("Матчей: {matches} · Выборов: {picks} · Персонажей: {used}/{total} · Не определено: {unknown}").format(
            matches=a.matches,picks=a.total,used=a.known_characters,total=a.catalog_size,unknown=a.unknown))
        notice.set(L("Нет данных для выбранных фильтров.") if not rows else
                   L("Частота по всем выборам, включая неизвестных персонажей. Жёлтый: 1–9 известных исходов."))
        for k,h in zip(cols,headings):
            if k=="rate":h="Побеги, %" if selected("role")=="survivor" else "Убийства, %"
            tree.heading(k,text=L(h)+((" ▼" if state["desc"] else " ▲") if k==state["sort"] else ""))
        enable()

    def sort_by(key):
        state["desc"]=not state["desc"] if key==state["sort"] else key!="name"
        state["sort"]=key;render()
    for c in cols:tree.heading(c,command=lambda c=c:sort_by(c))
    def search_changed(*_):
        if state["after"] is not None:win.after_cancel(state["after"])
        def apply():
            state["after"]=None;render()
        state["after"]=win.after(120,apply)
    query.trace_add("write",search_changed)

    # Character profile uses the same filtered snapshot and retains the directory state.
    top=ttk.Frame(profile);top.pack(fill="x")
    ttk.Button(top,text=L("Назад к персонажам"),command=lambda:back()).pack(side="left",padx=(0,12))
    hero=PortraitLabel(top,portraits,width=48,height=52);hero.pack(side="left",padx=(0,10))
    title=tk.StringVar(master=win);ttk.Label(top,textvariable=title,style="Heading.TLabel").pack(side="left",fill="x",expand=True)
    pstats=tk.StringVar(master=win);pstats_label=ttk.Label(profile,textvariable=pstats,wraplength=1030,justify="left")
    pstats_label.pack(anchor="w",pady=(12,8))
    pnote=tk.StringVar(master=win);pnote_label=ttk.Label(profile,textvariable=pnote,style="Muted.TLabel",wraplength=1030)
    pnote_label.pack(anchor="w",pady=(0,8))
    tabs=ttk.Frame(profile);tabs.pack(fill="x",pady=(0,8))
    tab_buttons={}
    for k,h in (("history","История матчей"),("builds","Популярные билды")):
        b=ttk.Button(tabs,text=L(h),command=lambda k=k:switch(k));b.pack(side="left",padx=(0,8));tab_buttons[k]=b

    table_shell=ttk.Frame(profile);table_shell.pack(fill="both",expand=True)
    hist_frame=ttk.Frame(table_shell);build_frame=ttk.Frame(table_shell)
    hist=make_table(hist_frame,("date","id","relation","score","outcome"),("Дата","Матч","Отношение","Очки","Исход"),(180,90,130,125,150))
    builds=make_table(build_frame,("name","picks","share","known","rate"),("Билд","Выборов","Частота выбора","Исходов известно","Побеги, %"),(475,95,120,130,120))
    pictures=PerkRows(builds,artwork,"",4)
    nav=ttk.Frame(profile);nav.pack(fill="x",pady=(6,0))
    page=tk.StringVar(master=win);ttk.Label(nav,textvariable=page,style="Muted.TLabel").pack(side="left")
    def turn(delta):
        state["profile_page"]+=delta;render_profile_table()
    nxt=ttk.Button(nav,text=L("Далее ›"),style="Toolbar.TButton",command=lambda:turn(1));nxt.pack(side="right")
    prev=ttk.Button(nav,text=L("‹ Назад"),style="Toolbar.TButton",command=lambda:turn(-1));prev.pack(side="right",padx=8)
    detail=tk.StringVar(master=win)
    detail_label=ttk.Label(profile,textvariable=detail,style="Surface.TLabel",wraplength=1030,justify="left",padding=10)
    detail_label.pack(fill="x",pady=(8,8))
    icon_strip=ttk.Frame(profile)
    icon_strip.pack(anchor="w",pady=(0,6))
    icons=[PerkSlot(icon_strip,artwork,size=38) for _ in range(4)]
    from dbd_tracker.journal_view import HoverTip
    tips=[HoverTip(icon) for icon in icons]
    pf=ttk.Frame(profile);pf.pack(fill="x")
    if not embedded:ttk.Button(pf,text=L("Закрыть"),command=close).pack(side="left")
    match_button=ttk.Button(pf,text=L("Открыть матч"),style="Accent.TButton",command=lambda:edit())
    match_button.pack(side="right")
    def wrap(event):
        w=max(300,event.width-65)
        for label in (pstats_label,pnote_label,detail_label):
            if int(label.cget("wraplength"))!=w:label.configure(wraplength=w)
    profile.bind("<Configure>",wrap)

    def current_detail():
        t=hist if state["profile_tab"]=="history" else builds
        sel=t.selection()
        return state["profile_rows"][int(sel[0])] if sel and int(sel[0])<len(state["profile_rows"]) else None
    def show_detail(*_):
        r=current_detail()
        history=state["profile_tab"]=="history"
        match_button.configure(state="normal" if history and r else "disabled")
        for icon in icons:icon.pack_forget()
        if r is None:
            detail.set(L("Нет данных для выбранных фильтров."));return
        for value,icon,tip in zip(r.perks,icons,tips):
            icon.show(selected("role"),value);icon.pack(side="left",padx=(0,5))
            tip.text=L("Не распознан") if value is None else display_perk(value) if value else L("Нет перка")
        if history:
            text=" · ".join(L("Не распознан") if p is None else display_perk(p) if p else L("Нет перка") for p in r.perks) if r.perks else L("Без записи перков")
            detail.set(f"{L('Перки игрока')}: {text}")
        else:
            detail.set(build_name(r.perks)+f"  |  {r.confirmed}/{r.complete_total} · {L('Исходов известно')}: {r.known}")
    hist.bind("<<TreeviewSelect>>",lambda _:show_detail() if state["profile_tab"]=="history" else None)
    builds.bind("<<TreeviewSelect>>",lambda _:show_detail() if state["profile_tab"]=="builds" else None)
    def edit():
        r=current_detail()
        if state["profile_tab"]=="history" and r:open_match(r.match_id,win)
    hist.bind("<Double-1>",lambda e:edit() if hist.identify_row(e.y) else None)
    hist.bind("<Return>",lambda _:edit())

    def render_profile_table():
        p=state["profile_data"]
        if p is None:return
        history=state["profile_tab"]=="history"
        hist_frame.pack_forget();build_frame.pack_forget()
        (hist_frame if history else build_frame).pack(fill="both",expand=True)
        rows=p.entries if history else state["builds"].builds
        pages=max(1,(len(rows)+PAGE-1)//PAGE);state["profile_page"]=min(max(0,state["profile_page"]),pages-1)
        start=state["profile_page"]*PAGE
        t=hist if history else builds
        t.delete(*t.get_children())
        if not history:pictures.clear()
        state["profile_rows"]=rows[start:start+PAGE]
        for i,r in enumerate(state["profile_rows"]):
            if history:
                outcome=L(OUTCOMES.get(r.outcome,"Не определён")) if r.role=="survivor" else f"{round(r.result*4)}K" if r.result is not None else L("Частичный итог" if r.outcome=="partial" else "Не определён")
                values=(date(r.date),r.match_id,L(RELATIONS.get(r.relation,"Не определено")),number(r.score if r.score>=0 else None),outcome)
                group=r.relation if r.relation in RELATIONS else "unknown"
            else:
                values=(build_name(r.perks),r.confirmed,pct(r.pick_rate),r.known,pct(r.result_rate))
                group="missing" if r.known==0 else "small" if r.known<10 else "normal"
            t.insert("","end",iid=str(i),image="" if history else pictures.image(selected("role"),r.perks),values=values,tags=(f"{group}{i%2}",))
        if state["profile_rows"]:t.selection_set("0");t.see("0")
        page.set(L("Страница {page} из {pages}").format(page=state["profile_page"]+1,pages=pages))
        prev.configure(state="normal" if state["profile_page"] else "disabled")
        nxt.configure(state="normal" if state["profile_page"]+1<pages else "disabled")
        builds.heading("rate",text=L("Побеги, %" if selected("role")=="survivor" else "Убийства, %"))
        show_detail()

    def switch(key):
        state["profile_tab"]=key;state["profile_page"]=0
        for k,b in tab_buttons.items():b.configure(style="TabActive.TButton" if k==key else "Tab.TButton")
        render_profile_table()
    def render_profile():
        a=state["summary"]
        p=next((r for r in a.rows if r.name==state["key"]),None)
        if p is None:back();return
        state["profile_data"]=p;state["builds"]=p.builds(selected("role"))
        title.set(name(p.name));hero.show(selected("role"),p.name)
        outcome_label=L("Побеги, %" if selected("role")=="survivor" else "Убийства, %")
        pstats.set(L("Матчей: {matches} · Выборов: {picks} · Исходов: {known}/{picks} · Средние очки: {score}").format(
            matches=p.matches,picks=p.picks,known=p.known,score=number(p.average_score))+
            f"  |  {outcome_label}: {pct(p.result_rate)}")
        extra=(L("Побеги: {escaped} · Смерти: {dead} · Выходы: {left}").format(escaped=sum(e.outcome=="escaped" for e in p.entries),
               dead=sum(e.outcome in ("dead","sacrificed") for e in p.entries),left=sum(e.outcome=="left" for e in p.entries)) if selected("role")=="survivor"
               else L("Среднее убийств: {average}").format(average=f"{p.result_rate*4:.2f}".replace(".","," if language=="ru" else ".") if p.result_rate is not None else "—"))
        pnote.set(extra+"  |  "+L("Полностью прочитано билдов: {complete}/{total}").format(complete=state["builds"].complete,total=p.picks))
        render_profile_table()

    def show_profile():
        p=current()
        if p is None:return
        state["key"]=p.name;state["profile_page"]=0;state["profile_tab"]="history"
        listing.pack_forget();profile.pack(fill="both",expand=True)
        for k,b in tab_buttons.items():b.configure(style="TabActive.TButton" if k=="history" else "Tab.TButton")
        render_profile()
    def back():
        state["key"]=None;state["profile_data"]=None
        profile.pack_forget();listing.pack(fill="both",expand=True);render()
    def recalculate():
        state["summary"]=build_character_stats(state["observations"],catalog,selected("role"),selected("source"),selected("period"))
        win._character_summary=state["summary"]
        render()
        if state["key"] is not None:render_profile()
    def refresh():
        state["observations"]=fetch();recalculate()
    win.refresh_characters=refresh
    try:refresh()
    except Exception:
        close();raise
    search.focus_set()
    return win
