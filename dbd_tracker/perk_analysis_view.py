"""Desktop perk and build analytics, backed by local encounter observations."""
import tkinter as tk
from tkinter import ttk
from dbd_tracker import desktop_theme as theme
from dbd_tracker.ui_controls import search_field
from dbd_tracker.localization import translate
from dbd_tracker.perk_analysis import build_analysis, sort_usage
from dbd_tracker.perk_icon_view import PerkRows

PAGE = 100
MIN_OUTCOMES = 10


def open_perk_analysis(parent, fetch, language, display_perk, search_perks, *, embedded=False, artwork=None, import_icons=None):
    L = lambda s: ({"Пары":"Pairs","Тройки":"Triples","Пара":"Pair","Тройка":"Triple","Разница, п.п.":"Difference, pp"}.get(s,translate(language,s)) if language=="en" else s)
    win=theme.page_window(parent,L("DBD Tracker · Перки и билды"),(1240, 750),(790, 520),embedded)
    shell = ttk.Frame(win,padding=20);shell.pack(fill="both",expand=True)
    state = {"observations": (), "analysis": None, "tab": "perks", "page": 0,
             "sort": "confirmed", "desc": True, "visible": [], "after": None}

    def close():
        if state["after"] is not None:
            win.after_cancel(state["after"]);state["after"] = None
        win.destroy()
    def on_destroy(event):
        if event.widget is win and state["after"] is not None:
            win.after_cancel(state["after"]);state["after"] = None
    if not embedded:win.protocol("WM_DELETE_WINDOW",close)
    win.bind("<Destroy>",on_destroy)

    title=ttk.Frame(shell);title.pack(fill="x")
    ttk.Label(title,text=L("Перки и билды"),style="Heading.TLabel").pack(side="left")
    if import_icons is not None:
        from dbd_tracker.journal_view import HoverTip
        import_button=ttk.Button(title,text="Импорт изображений" if language=="ru" else "Import artwork",style="Toolbar.TButton",command=import_icons)
        import_button.pack(side="right")
        tip=HoverTip(import_button)
        tip.text=("Локальный ZIP или папка PNG. Без набора показаны сокращения названий."
                  if language=="ru" else "Local ZIP or PNG folder. Without artwork, tiles show name initials.")
    filters = ttk.Frame(shell);filters.pack(fill="x",pady=(12,10))
    roles = {"survivor":"Выживший","killer":"Убийца"}
    sources = {"self":"Мои","others":"Другие игроки","ally":"Союзники","opponent":"Противники",
               "unknown":"Не определено","all":"Все участники"}
    periods = {None:"За всё время",7:"Последние 7 дней",30:"Последние 30 дней",90:"Последние 90 дней"}
    selectors = {}
    for col, (name, label, options, default) in enumerate((
        ("role","Роль игрока",roles,"survivor"),
        ("source","Участники",sources,"self"),
        ("period","Период",periods,None))):
        box=ttk.Frame(filters);box.grid(row=0,column=col,sticky="ew",padx=(0,12 if col<2 else 0))
        filters.columnconfigure(col,weight=1)
        ttk.Label(box,text=L(label),style="Column.TLabel").pack(anchor="w",pady=(0,3))
        var=tk.StringVar(master=win,value=L(options[default]))
        combo=ttk.Combobox(box,textvariable=var,values=[L(v) for v in options.values()],state="readonly",width=18)
        combo.pack(fill="x")
        combo.bind("<<ComboboxSelected>>",lambda _:recalculate(True))
        selectors[name]=(var,options)

    def selected(name):
        var,options=selectors[name]
        return next(k for k,v in options.items() if L(v)==var.get())

    metrics = ttk.Frame(shell);metrics.pack(fill="x",pady=(2,12))
    metric_vars = {}
    metric_labels = {}
    for c,(key,label) in enumerate((("total","Наблюдений"),("complete","Полностью прочитано"),
                                    ("partial","Неполные билды"),("missing","Без записи перков"),("baseline","Общий результат"))):
        box=ttk.Frame(metrics,style="Card.TFrame",padding=(12,10))
        box.grid(row=0,column=c,sticky="nsew",padx=(0,6 if c<4 else 0))
        metrics.columnconfigure(c,weight=1,uniform="metrics")
        metric_vars[key]=tk.StringVar(master=win,value="—")
        metric_labels[key]=ttk.Label(box,text=L(label),style="SurfaceMuted.TLabel",wraplength=145)
        metric_labels[key].pack(anchor="w")
        ttk.Label(box,textvariable=metric_vars[key],style="Surface.TLabel",font=("Segoe UI",16,"bold")).pack(anchor="w")
    hints=tk.StringVar(master=win)
    hint_label=ttk.Label(shell,textvariable=hints,style="Muted.TLabel",wraplength=1050,justify="left")
    hint_label.pack(anchor="w",pady=(0,10))

    toolbar = ttk.Frame(shell);toolbar.pack(fill="x",pady=(0,8))
    tabs={}
    for key,label in (("perks","Перки"),("pairs","Пары"),("triples","Тройки"),("builds","Билды")):
        b=ttk.Button(toolbar,text=L(label),command=lambda key=key:switch(key))
        b.pack(side="left",padx=(0,6));tabs[key]=b
    query=tk.StringVar(master=win)
    ttk.Label(toolbar,text=L("Поиск"),style="Muted.TLabel").pack(side="left",padx=(12,6))
    search_box,search=search_field(toolbar,query,L("Очистить"),30);search_box.pack(side="left",fill="x",expand=True)
    cols=("name","confirmed","complete","pick","known","result","delta")
    treebox=ttk.Frame(shell);treebox.pack(fill="both",expand=True)
    tree=ttk.Treeview(treebox,columns=cols,show="headings",selectmode="browse")
    pictures=PerkRows(tree,artwork,"",1)
    headings={"name":"Перк","confirmed":"Выборов","complete":"В полных","pick":"Частота выбора","known":"Исходов известно","result":"Побеги, %","delta":"Разница, п.п."}
    widths={"name":390,"confirmed":85,"complete":95,"pick":125,"known":130,"result":125,"delta":105}
    for k in cols:
        tree.column(k,width=widths[k],minwidth=80,anchor="w" if k=="name" else "center",stretch=k=="name")
        tree.heading(k,command=lambda k=k:sort_by(k))
    for i,bg in enumerate((theme.SURFACE,theme.BG)):
        tree.tag_configure(f"normal{i}",background=bg)
        tree.tag_configure(f"small{i}",background=bg,foreground=theme.UNCERTAIN_TEXT)
        tree.tag_configure(f"missing{i}",background=bg,foreground=theme.MUTED)
    vs=ttk.Scrollbar(treebox,orient="vertical",command=tree.yview)
    hs=ttk.Scrollbar(treebox,orient="horizontal",command=tree.xview)
    tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
    treebox.columnconfigure(0,weight=1);treebox.rowconfigure(0,weight=1)
    tree.grid(row=0,column=0,sticky="nsew");vs.grid(row=0,column=1,sticky="ns");hs.grid(row=1,column=0,sticky="ew")

    nav=ttk.Frame(shell);nav.pack(fill="x",pady=(6,0))
    page_text=tk.StringVar(master=win);ttk.Label(nav,textvariable=page_text,style="Muted.TLabel").pack(side="left")
    def turn(delta):
        state["page"]+=delta;render()
    nxt=ttk.Button(nav,text=L("Далее ›"),style="Toolbar.TButton",command=lambda:turn(1));nxt.pack(side="right")
    prev=ttk.Button(nav,text=L("‹ Назад"),style="Toolbar.TButton",command=lambda:turn(-1));prev.pack(side="right",padx=8)
    detail=ttk.Frame(shell,style="Card.TFrame",padding=(14,12));detail.pack(fill="x",pady=(8,8))
    detail_name=tk.StringVar(master=win)
    detail_name_label=ttk.Label(detail,textvariable=detail_name,style="Surface.TLabel",font=("Segoe UI",11,"bold"),wraplength=1050,justify="left")
    detail_name_label.pack(anchor="w")
    detail_stat=tk.StringVar(master=win)
    detail_stat_label=ttk.Label(detail,textvariable=detail_stat,style="SurfaceMuted.TLabel",wraplength=1050,justify="left")
    detail_stat_label.pack(anchor="w",pady=(5,0))
    foot=ttk.Frame(shell);foot.pack(fill="x")
    if not embedded:ttk.Button(foot,text=L("Закрыть"),command=close).pack(side="right")
    foot_note=ttk.Label(foot,text=L("Жёлтый: от 1 до 9 известных исходов. Разница в п. п. рассчитана по полным билдам при ≥10 исходах в каждой группе. Корреляция не доказывает эффективность."),style="Muted.TLabel",wraplength=900)
    foot_note.pack(side="left",fill="x",expand=True)

    def adapt_wrap(event):
        width=max(300,event.width-60)
        for label in (hint_label,detail_name_label,detail_stat_label):
            if int(label.cget("wraplength"))!=width:label.configure(wraplength=width)
        footer_width=max(240,width-100)
        if int(foot_note.cget("wraplength"))!=footer_width:foot_note.configure(wraplength=footer_width)
    shell.bind("<Configure>",adapt_wrap)

    def pct(value):
        return "—" if value is None else f"{value*100:.1f}%".replace(".","," if language=="ru" else ".")
    def name_of(row):
        return " · ".join(display_perk(p) if p else L("Нет перка") for p in row.perks)
    def chosen():
        sel=tree.selection()
        return state["visible"][int(sel[0])] if sel and int(sel[0])<len(state["visible"]) else None
    def show_detail(*_):
        r=chosen()
        if r is None:
            detail_name.set(L("Выбери перк или билд, чтобы увидеть подробности."))
            detail_stat.set("")
            return
        detail_name.set(name_of(r))
        text=L("Подтверждено: {count} · В полных билдах: {picked}/{total} · Исходов: {known}/{count}").format(
            count=r.confirmed,picked=r.complete_picks,total=r.complete_total,known=r.known)+f"  |  {L(headings['result'])}: {pct(r.result_rate)}"
        if state["tab"] in ("pairs","triples"):
            text+="\n"+(f"С сочетанием: {pct(r.complete_result_rate)} (n={r.complete_known}) · Без: {pct(r.comparison_rate)} (n={r.comparison_known})" if language=="ru" else f"With combo: {pct(r.complete_result_rate)} (n={r.complete_known}) · Without: {pct(r.comparison_rate)} (n={r.comparison_known})")
        detail_stat.set(text)
    tree.bind("<<TreeviewSelect>>",show_detail)

    def render(reset=False):
        a=state["analysis"]
        if a is None:return
        old=chosen()
        if reset:state["page"]=0
        rows=getattr(a,state["tab"])
        q=query.get().strip()
        if q:
            # Both game languages and old names resolve to the same canonical perk.
            names=set(p for r in rows for p in r.perks if p)
            found=set(search_perks(sorted(names),q,selected("role")))
            rows=[r for r in rows if any(p in found for p in r.perks)]
        rows=sort_usage(rows,state["sort"],state["desc"])
        pages=max(1,(len(rows)+PAGE-1)//PAGE)
        state["page"]=min(max(0,state["page"]),pages-1)
        start=state["page"]*PAGE
        tree.delete(*tree.get_children());pictures.clear()
        pictures.enable({"perks":1,"pairs":2,"triples":3,"builds":4}[state["tab"]])
        state["visible"]=rows[start:start+PAGE]
        chosen_id=None
        for i,r in enumerate(state["visible"]):
            group="missing" if r.known==0 else "small" if r.known<MIN_OUTCOMES else "normal"
            tree.insert("","end",iid=str(i),image=pictures.image(selected("role"),r.perks),values=(name_of(r),r.confirmed,r.complete_picks,pct(r.pick_rate),r.known,pct(r.result_rate),("—" if r.difference is None else f"{r.difference*100:+.1f}")),tags=(f"{group}{i%2}",))
            if old and old.perks==r.perks:chosen_id=str(i)
        if state["visible"]:
            tree.selection_set(chosen_id or "0");tree.see(chosen_id or "0")
        page_text.set((L("Нет данных для выбранных фильтров.")+"  |  " if not rows else L("Найдено: {count}").format(count=len(rows))+"  |  ")+
                      L("Страница {page} из {pages}").format(page=state["page"]+1,pages=pages))
        prev.configure(state="normal" if state["page"] else "disabled")
        nxt.configure(state="normal" if state["page"]+1<pages else "disabled")
        headings["name"]={"perks":"Перк","pairs":"Пара","triples":"Тройка","builds":"Билд"}[state["tab"]]
        headings["result"]="Побеги, %" if selected("role")=="survivor" else "Убийства, %"
        tree.configure(displaycolumns=tuple(k for k in cols if (k!="complete" or state["tab"]!="builds") and (k!="delta" or state["tab"] in ("pairs","triples"))))
        for k in cols:
            tree.heading(k,text=L(headings[k])+((" ▼" if state["desc"] else " ▲") if state["sort"]==k else ""))
        show_detail()

    def sort_by(key):
        state["desc"]=not state["desc"] if key==state["sort"] else key!="name"
        state["sort"]=key;render(True)
    def switch(key):
        state["tab"]=key
        state["sort"]="confirmed";state["desc"]=True
        for name,b in tabs.items():b.configure(style="TabActive.TButton" if name==key else "Tab.TButton")
        render(True)
    def recalculate(reset=False):
        a=build_analysis(state["observations"],selected("role"),selected("source"),selected("period"))
        state["analysis"]=a
        win._perk_analysis=a
        metric_labels["baseline"].configure(text=L("Побеги, %" if selected("role")=="survivor" else "Убийства, %"))
        for key,value in (("total",a.total),("complete",a.complete),("partial",a.recorded-a.complete),("missing",a.total-a.recorded),("baseline",pct(a.baseline))):
            metric_vars[key].set(str(value))
        hints.set(L("Матчей: {matches} · Исходов известно: {known}/{total}. Частота выбора рассчитана только по полностью прочитанным билдам; выборы включают частичные.").format(matches=a.matches,known=a.known,total=a.total))
        render(reset)
    def search_changed(*_):
        if state["after"] is not None:win.after_cancel(state["after"])
        def apply():
            state["after"]=None;render(True)
        state["after"]=win.after(130,apply)
    query.trace_add("write",search_changed)
    def refresh():
        state["observations"]=fetch();recalculate()
    win.refresh_perks=refresh
    win.show_perk_tab=switch
    try:
        switch("perks");refresh()
    except Exception:
        close();raise
    search.focus_set()
    return win
