"""Map statistics in the existing desktop workspace."""
import tkinter as tk
from tkinter import ttk
from dbd_tracker import desktop_theme as theme
from dbd_tracker.ui_controls import search_field
from dbd_tracker.map_stats import analyze_maps,map_label
from dbd_tracker.statistics_view import percent,decimal

def open_maps(parent,fetch,language,character_label,open_match):
    ru=language=="ru";L=lambda a,b:a if ru else b
    win=theme.page_window(parent,L("Статистика карт","Map statistics"),(1150,730),(760,470),True)
    shell=ttk.Frame(win,padding=20);shell.pack(fill="both",expand=True)
    ttk.Label(shell,text=L("Статистика карт","Map statistics"),style="Heading.TLabel").pack(anchor="w")
    filters=ttk.Frame(shell);filters.pack(fill="x",pady=(12,8))
    roles={L("Все роли","All roles"):"all",L("Выживший","Survivor"):"survivor",L("Убийца","Killer"):"killer"}
    periods={L("За всё время","All time"):None, L("7 дней","7 days"):7,L("30 дней","30 days"):30,L("90 дней","90 days"):90}
    role=tk.StringVar(master=win,value=next(iter(roles)));period=tk.StringVar(master=win,value=next(iter(periods)))
    character=tk.StringVar(master=win,value=L("Все персонажи","All characters"));query=tk.StringVar(master=win)
    choices={}
    for i,(label,var,values) in enumerate(((L("Роль","Role"),role,roles),(L("Период","Period"),period,periods),(L("Персонаж","Character"),character,()))):
        cell=ttk.Frame(filters);cell.grid(row=0,column=i,sticky="ew",padx=(0,8));filters.columnconfigure(i,weight=1)
        ttk.Label(cell,text=label,style="Muted.TLabel").pack(anchor="w")
        combo=ttk.Combobox(cell,textvariable=var,values=list(values),state="readonly",width=18);combo.pack(fill="x");combo.bind("<<ComboboxSelected>>",lambda _:render())
        if i==2:char_combo=combo
    cell=ttk.Frame(filters);cell.grid(row=0,column=3,sticky="ew");filters.columnconfigure(3,weight=1)
    ttk.Label(cell,text=L("Поиск карты","Find map"),style="Muted.TLabel").pack(anchor="w")
    search_box,_=search_field(cell,query,L("Очистить","Clear"),20);search_box.pack(fill="x")
    coverage=tk.StringVar(master=win)
    ttk.Label(shell,textvariable=coverage,style="Muted.TLabel",wraplength=1000).pack(anchor="w",pady=(4,8))
    def table(parent,columns):
        frame=ttk.Frame(parent);frame.pack(fill="both",expand=True)
        tree=ttk.Treeview(frame,columns=[c[0] for c in columns],show="headings",selectmode="browse")
        for key,label,width in columns:
            tree.heading(key,text=label);tree.column(key,width=width,minwidth=65,stretch=key in ("map","date"),anchor="w" if key in ("map","role","date") else "center")
        scroll=ttk.Scrollbar(frame,orient="vertical",command=tree.yview);horizontal=ttk.Scrollbar(frame,orient="horizontal",command=tree.xview)
        tree.configure(yscrollcommand=scroll.set,xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom",fill="x");scroll.pack(side="right",fill="y");tree.pack(side="left",fill="both",expand=True)
        tree.tag_configure("small",foreground=theme.UNCERTAIN_TEXT)
        tree.tag_configure("missing",foreground=theme.MUTED)
        return tree
    rows_tree=table(shell,[("map",L("Карта","Map"),220),("role",L("Роль","Role"),85),("matches",L("Матчи","Matches"),75),("known",L("Исходы","Outcomes"),80),("rate",L("Побеги / убийства, %","Escape / kill rate"),140),("kills",L("Убийств / матч","Kills / match"),110),("score",L("Средние очки","Avg. points"),105)])
    detail=ttk.Label(shell,text=L("Матчи выбранной карты","Matches on selected map"),style="Section.TLabel");detail.pack(anchor="w",pady=(12,4))
    match_frame=ttk.Frame(shell);match_frame.pack(fill="x")
    match_tree=ttk.Treeview(match_frame,columns=("id","date","result"),show="headings",height=4,selectmode="browse")
    for key,label,width in (("id","№",65),("date",L("Дата","Date"),200),("result",L("Результат","Result"),160)):
        match_tree.heading(key,text=label);match_tree.column(key,width=width,anchor="w")
    bar=ttk.Scrollbar(match_frame,orient="vertical",command=match_tree.yview);match_tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right",fill="y");match_tree.pack(fill="x",expand=True)
    state={"matches":[],"rows":[],"sort":"matches","desc":True}
    headings={key:rows_tree.heading(key,"text") for key in ("map","role","matches","known","rate","kills","score")}
    def render(*_):
        sel=rows_tree.selection()
        previous=state["rows"][int(sel[0])] if sel and int(sel[0])<len(state["rows"]) else None
        rows,total,known=analyze_maps(state["matches"],roles[role.get()],periods[period.get()],choices.get(character.get(),""))
        coverage.set((f"Карта известна: {known}/{total} матчей. Жёлтый: менее 10 известных исходов." if ru else f"Map known: {known}/{total} matches. Yellow: fewer than 10 known outcomes.") )
        q=query.get().casefold().strip()
        if q:rows=[r for r in rows if any(q in map_label(r.map_id,l).casefold() for l in ("ru","en"))]
        if not rows:coverage.set(coverage.get()+L(" · Нет результатов по фильтрам"," · No matching results"))
        getters={"map":lambda r:map_label(r.map_id,language).casefold(),"role":lambda r:r.role,"matches":lambda r:r.stats.matches,"known":lambda r:r.stats.known,"rate":lambda r:r.rate,"kills":lambda r:r.secondary,"score":lambda r:r.stats.avg_score}
        getter=getters[state["sort"]]
        rows=sorted([r for r in rows if getter(r) is not None],key=getter,reverse=state["desc"])+[r for r in rows if getter(r) is None]
        state["rows"]=rows;rows_tree.delete(*rows_tree.get_children());match_tree.delete(*match_tree.get_children())
        for i,r in enumerate(rows):
            a=r.stats
            rows_tree.insert("","end",iid=str(i),values=(map_label(r.map_id,language),L("Выживший","Survivor") if r.role=="survivor" else L("Убийца","Killer"),a.matches,a.known,percent(r.rate,language),decimal(r.secondary,language),round(a.avg_score) if a.avg_score is not None else "—"),tags=("missing" if not a.known else "small" if a.known<10 else "",))
        if rows:
            chosen=next((str(i) for i,r in enumerate(rows) if previous and (r.map_id,r.role)==(previous.map_id,previous.role)),"0")
            rows_tree.selection_set(chosen);rows_tree.see(chosen);show_matches()
        for key,label in headings.items():
            rows_tree.heading(key,text=label+((" ▼" if state["desc"] else " ▲") if state["sort"]==key else ""))
    def sort_by(k):
        state["desc"]=not state["desc"] if state["sort"]==k else k not in ("map","role");state["sort"]=k;render()
    for key in ("map","role","matches","known","rate","kills","score"):rows_tree.heading(key,command=lambda k=key:sort_by(k))
    def show_matches(*_):
        match_tree.delete(*match_tree.get_children());sel=rows_tree.selection()
        if not sel:return
        for m in state["rows"][int(sel[0])].matches:
            outcome=(L("Побег","Escaped") if m.my_outcome=="escaped" else L("Пожертвован","Sacrificed") if m.my_outcome=="sacrificed" else L("Погиб","Died") if m.my_outcome=="dead" else L("Не определён","Unknown")) if m.role=="survivor" else f"{m.dead}K" if m.complete else L("Неполный итог","Partial outcome")
            try:
                from datetime import datetime
                date=datetime.fromisoformat(m.date).astimezone().strftime("%d.%m.%Y %H:%M")
            except (ValueError,TypeError):date=m.date
            match_tree.insert("","end",iid=str(m.id),values=(m.id,date,outcome))
    def invoke(*_):
        selected=match_tree.selection()
        if selected:open_match(int(selected[0]),win)
    rows_tree.bind("<<TreeviewSelect>>",show_matches);match_tree.bind("<Double-1>",invoke);match_tree.bind("<Return>",invoke)
    query.trace_add("write",render)
    def refresh():
        state["matches"]=fetch()
        choices.clear();choices[L("Все персонажи","All characters")]=""
        for c in sorted({m.character for m in state["matches"] if m.character},key=character_label):
            choices[character_label(c)]=c
        char_combo.configure(values=list(choices))
        if character.get() not in choices:character.set(next(iter(choices)))
        render()
    win.refresh_maps=refresh
    refresh();return win
