"""Session and opponent analytics, within the existing dark desktop workspace."""
from datetime import datetime
import tkinter as tk
from tkinter import ttk
from dbd_tracker import desktop_theme as theme
from dbd_tracker.ui_controls import search_field
from dbd_tracker.statistics_view import number,percent,decimal
from dbd_tracker.session_stats import build_sessions,GAPS,DEFAULT_GAP
from dbd_tracker.killer_matchups import analyze_matchups
from dbd_tracker.portrait_view import PortraitRows

def _table(parent,cols,height=None,expand=True):
    frame=ttk.Frame(parent);frame.pack(fill="both" if expand else "x",expand=expand)
    tree=ttk.Treeview(frame,columns=[c[0] for c in cols],show="headings",selectmode="browse",**({"height":height} if height else {}))
    for key,label,width in cols:
        tree.heading(key,text=label);tree.column(key,width=width,minwidth=56,anchor="w" if key in ("name","date","start","end","character") else "center",stretch=key in ("name","date","character","start","end"))
    bar=ttk.Scrollbar(frame,orient="vertical",command=tree.yview)
    hbar=ttk.Scrollbar(frame,orient="horizontal",command=tree.xview)
    tree.configure(yscrollcommand=bar.set,xscrollcommand=hbar.set);hbar.pack(side="bottom",fill="x");bar.pack(side="right",fill="y");tree.pack(side="left",fill="both",expand=True)
    tree.tag_configure("small",foreground=theme.UNCERTAIN_TEXT)
    tree.tag_configure("unknown",foreground=theme.MUTED)
    return tree

def _replace(tree,items,images=None):
    old=tree.get_children()
    if old:tree.delete(*old)
    if images:images.clear()
    for iid,values,tags,*portrait in items:tree.insert("","end",iid=str(iid),values=values,tags=tags,image=images.image(*portrait[0]) if images and portrait else "")

def _selector(parent,label,values,default,callback,width=19):
    cell=ttk.Frame(parent);cell.pack(side="left",padx=(0,12))
    ttk.Label(cell,text=label,style="Muted.TLabel").pack(anchor="w")
    var=tk.StringVar(master=parent,value=default)
    box=ttk.Combobox(cell,textvariable=var,values=values,state="readonly",width=width);box.pack(fill="x")
    box.bind("<<ComboboxSelected>>",callback)
    return var,box

def _periods(L):return {L("За всё время","All time"):None,L("7 дней","7 days"):7,L("30 дней","30 days"):30,L("90 дней","90 days"):90}

def _local(value):
    try:return datetime.fromisoformat(value).astimezone().strftime("%d.%m.%Y %H:%M")
    except (TypeError,ValueError,OverflowError):return str(value)

def _outcome(m,L):
    if m.role=="killer":
        return f"{m.dead}K" if m.complete else L("Частичный итог","Partial outcome") if m.known else L("Неизвестно","Unknown")
    return {"escaped":L("Побег","Escaped"),"dead":L("Погиб","Died"),"sacrificed":L("Пожертвован","Sacrificed"),"left":L("Выход","Disconnected")}.get(m.my_outcome,L("Неизвестно","Unknown"))

def _match_table(parent,L,display,open_match,portraits=None):
    ttk.Label(parent,text=L("Матчи выбранной записи","Matches in selected entry"),style="Section.TLabel").pack(anchor="w",pady=(12,4))
    tree=_table(parent,[("id","№",55),("date",L("Дата","Date"),165),("role",L("Роль","Role"),90),("character",L("Мой персонаж","My character"),180),("result",L("Итог","Result"),130),("score",L("Очки","Points"),90)],height=5,expand=False)
    pictures=PortraitRows(tree,portraits)
    def show(matches):
        roles={"survivor":L("Выживший","Survivor"),"killer":L("Убийца","Killer")}
        _replace(tree,[(m.id,(m.id,_local(m.date),roles.get(m.role,L("Неизвестно","Unknown")),display(m.character),_outcome(m,L),number(m.score if m.score>=0 else None)),(),(m.role,m.character)) for m in matches],pictures)
    def invoke(*_):
        if tree.selection():open_match(int(tree.selection()[0]),parent)
    tree.bind("<Double-1>",invoke);tree.bind("<Return>",invoke)
    return show

def _page(parent,title,back,L):
    win=ttk.Frame(parent);shell=ttk.Frame(win,padding=20);shell.pack(fill="both",expand=True)
    head=ttk.Frame(shell);head.pack(fill="x")
    ttk.Label(head,text=title,style="Heading.TLabel").pack(side="left")
    ttk.Button(head,text=L("К статистике","Back to statistics"),command=back,style="Toolbar.TButton").pack(side="right")
    filters=ttk.Frame(shell);filters.pack(fill="x",pady=(12,8))
    coverage=tk.StringVar(master=win);ttk.Label(shell,textvariable=coverage,style="Muted.TLabel",wraplength=900).pack(anchor="w",pady=(0,8))
    return win,shell,filters,coverage

def open_sessions(parent,fetch,language,display,open_match,back,*,portraits=None):
    L=lambda a,b:a if language=="ru" else b
    win,shell,filters,coverage=_page(parent,L("Игровые сессии","Play sessions"),back,L)
    periods=_periods(L);gaps={f"{x} "+L("мин","min"):x for x in GAPS}
    period,_=_selector(filters,L("Период окончания","End period"),list(periods),next(iter(periods)),lambda _:render())
    gap,_=_selector(filters,L("Перерыв между матчами","Break between matches"),list(gaps),f"{DEFAULT_GAP} "+L("мин","min"),lambda _:render(),22)
    tree=_table(shell,[("start",L("Первый матч","First match"),145),("end",L("Последний матч","Last match"),145),("total",L("Матчи","Matches"),70),("surv",L("Выж.","Surv."),65),("escaped",L("Побеги, %","Escape %"),90),("killer",L("Уб.","Kill."),65),("kills",L("Убийства, %","Kill %"),90)])
    detail=tk.StringVar(master=win)
    ttk.Label(shell,textvariable=detail,style="Surface.TLabel",wraplength=900,justify="left",padding=(8,6)).pack(fill="x",pady=(8,0))
    show_matches=_match_table(shell,L,display,open_match,portraits)
    ttk.Label(shell,text=L("Сессия строится по времени сохранения итогов. Это не точное игровое время. Серии считаются отдельно по ролям; неизвестные исходы их прерывают.","Sessions use scoreboard save timestamps, not actual play time. Streaks are role-specific; unknown outcomes break them."),style="Muted.TLabel",wraplength=900).pack(anchor="w",pady=(8,0))
    state={"matches":[],"rows":{}}
    def selected(*_):
        sel=tree.selection();s=state["rows"].get(sel[0]) if sel else None
        if not s:detail.set("");show_matches([]);return
        a,b=s.summary.survivor,s.summary.killer;x,y=s.survivor_streak,s.killer_streak
        if language=="ru":
            detail.set(f"Выживший: {a.wins} побегов / {a.deaths} смертей · выходов: {a.disconnects} · исходы: {a.known}/{a.matches} · средние очки: {number(round(a.avg_score) if a.avg_score is not None else None)}\n"
                       f"Лучшие серии: побеги {x.best_positive}, смерти {x.best_negative} · текущие: {x.current_positive}/{x.current_negative}\n"
                       f"Убийца: 3+ убийств {sum(b.distribution[3:])}/{b.known} полных матчей · среднее: {decimal(b.kills_per_match,language)} · очки: {number(round(b.avg_score) if b.avg_score is not None else None)}\n"
                       f"Лучшие серии: 3+K {y.best_positive}, 0–2K {y.best_negative} · текущие: {y.current_positive}/{y.current_negative} · 0/1/2/3/4K: {' / '.join(map(str,b.distribution))}")
        else:
            detail.set(f"Survivor: {a.wins} escapes / {a.deaths} deaths · disconnects: {a.disconnects} · outcomes: {a.known}/{a.matches} · avg. points: {number(round(a.avg_score) if a.avg_score is not None else None)}\n"
                       f"Best streaks: escapes {x.best_positive}, deaths {x.best_negative} · current: {x.current_positive}/{x.current_negative}\n"
                       f"Killer: 3+ kills {sum(b.distribution[3:])}/{b.known} complete matches · average: {decimal(b.kills_per_match,language)} · points: {number(round(b.avg_score) if b.avg_score is not None else None)}\n"
                       f"Best streaks: 3+K {y.best_positive}, 0–2K {y.best_negative} · current: {y.current_positive}/{y.current_negative} · 0/1/2/3/4K: {' / '.join(map(str,b.distribution))}")
        show_matches(s.matches)
    def render():
        previous=tree.selection()
        report=build_sessions(state["matches"],gaps[gap.get()],periods[period.get()])
        coverage.set(L(f"Сессий: {len(report.sessions)} · Матчей: {report.total_matches} · Без корректной даты: {report.undated}",f"Sessions: {len(report.sessions)} · Matches: {report.total_matches} · Invalid dates: {report.undated}"))
        state["rows"]={str(s.id):s for s in report.sessions}
        _replace(tree,[(s.id,(s.start.strftime("%d.%m.%Y %H:%M"),s.end.strftime("%d.%m.%Y %H:%M"),s.summary.total,s.summary.survivor.matches,percent(s.summary.survivor.escape_rate,language),s.summary.killer.matches,percent(s.summary.killer.kill_rate,language)),()) for s in report.sessions])
        if report.sessions:tree.selection_set(previous[0] if previous and previous[0] in state["rows"] else str(report.sessions[0].id))
        selected()
    tree.bind("<<TreeviewSelect>>",selected)
    def refresh():state["matches"]=fetch();render()
    win.refresh_analytics=refresh;refresh();return win

def open_matchups(parent,fetch,language,display,open_match,back,*,portraits=None):
    L=lambda a,b:a if language=="ru" else b
    win,shell,filters,coverage=_page(parent,L("Против убийц","Against killers"),back,L)
    periods=_periods(L);period,_=_selector(filters,L("Период","Period"),list(periods),next(iter(periods)),lambda _:render())
    all_chars=L("Все персонажи","All characters");choices={all_chars:""}
    own,combo=_selector(filters,L("Мой выживший","My survivor"),list(choices),all_chars,lambda _:render(),23)
    cell=ttk.Frame(filters);cell.pack(side="left",fill="x",expand=True)
    ttk.Label(cell,text=L("Поиск убийцы","Find killer"),style="Muted.TLabel").pack(anchor="w")
    query=tk.StringVar(master=win);search_box,_=search_field(cell,query,L("Очистить","Clear"),20);search_box.pack(fill="x")
    tree=_table(shell,[("name",L("Убийца","Killer"),175),("matches",L("Матчи","Matches"),70),("share",L("Встречаемость","Encounter rate"),95),("known",L("Исходы","Outcomes"),70),("escaped",L("Побеги","Escapes"),65),("rate",L("Побеги, %","Escape %"),90),("team",L("Побеги команды","Team escape %"),115),("score",L("Мои очки","My points"),85)])
    pictures=PortraitRows(tree,portraits)
    detail=tk.StringVar(master=win)
    ttk.Label(shell,textvariable=detail,style="Surface.TLabel",wraplength=900,padding=(8,6)).pack(fill="x",pady=(8,0))
    show_matches=_match_table(shell,L,display,open_match,portraits)
    ttk.Label(shell,text=L("Жёлтый: менее 10 известных личных исходов. Командный процент учитывает только полные результаты без отключений. Анонимные убийцы учитываются по персонажу.","Yellow: fewer than 10 known personal outcomes. Team rate uses only complete results without disconnects. Anonymous killers count by character."),style="Muted.TLabel",wraplength=900).pack(anchor="w",pady=(8,0))
    state={"matches":[],"seats":[],"rows":{},"sort":"matches","desc":True}
    headings={k:tree.heading(k,"text") for k in ("name","matches","share","known","escaped","rate","team","score")}
    def name(row):return display(row.character) if row.character else L("Не определён","Unknown")
    def selected(*_):
        sel=tree.selection();r=state["rows"].get(sel[0]) if sel else None
        if not r:detail.set("");show_matches([]);return
        a,b=r.personal,r.team
        detail.set(L(f"{name(r)} · Побеги: {a.wins} · Смерти: {a.deaths} · Выходы: {a.disconnects} · Полных командных исходов: {b.known}/{a.matches}",f"{name(r)} · Escapes: {a.wins} · Deaths: {a.deaths} · Disconnects: {a.disconnects} · Complete team results: {b.known}/{a.matches}"))
        show_matches(r.matches)
    def render():
        previous=tree.selection()
        report=analyze_matchups(state["matches"],state["seats"],periods[period.get()],choices.get(own.get(),""))
        coverage.set(L(f"Матчей за выжившего: {report.total} · Убийца известен: {report.identified}/{report.total}",f"Survivor matches: {report.total} · Killer identified: {report.identified}/{report.total}"))
        q=query.get().strip().casefold()
        rows=[r for r in report.rows if not q or q in name(r).casefold() or q in r.character.casefold()]
        getters={"name":lambda r:name(r).casefold(),"matches":lambda r:r.personal.matches,"share":lambda r:r.share,"known":lambda r:r.personal.known,"escaped":lambda r:r.personal.wins,"rate":lambda r:r.personal.escape_rate,"team":lambda r:r.team_escape_rate,"score":lambda r:r.personal.avg_score}
        get=getters[state["sort"]]
        rows=sorted([r for r in rows if get(r) is not None],key=get,reverse=state["desc"])+[r for r in rows if get(r) is None]
        state["rows"]={r.character or "__unknown__":r for r in rows}
        _replace(tree,[(r.character or "__unknown__",(name(r),r.personal.matches,percent(r.share,language),f"{r.personal.known}/{r.personal.matches}",r.personal.wins,percent(r.personal.escape_rate,language),percent(r.team_escape_rate,language),number(round(r.personal.avg_score) if r.personal.avg_score is not None else None)),("unknown",) if not r.personal.known else ("small",) if r.personal.known<10 else (),( "killer",r.character)) for r in rows],pictures)
        if rows:
            tree.selection_set(previous[0] if previous and previous[0] in state["rows"] else rows[0].character or "__unknown__")
            tree.see(tree.selection()[0])
        else:coverage.set(coverage.get()+L(" · Нет результатов по фильтрам"," · No matching results"))
        for key,label in headings.items():tree.heading(key,text=label+((" ▼" if state["desc"] else " ▲") if state["sort"]==key else ""))
        selected()
    def sort(key):
        state["desc"]=not state["desc"] if state["sort"]==key else key!="name";state["sort"]=key;render()
    for key in ("name","matches","share","known","escaped","rate","team","score"):tree.heading(key,command=lambda k=key:sort(k))
    tree.bind("<<TreeviewSelect>>",selected);query.trace_add("write",lambda *_:render())
    def refresh():
        state["matches"],state["seats"]=fetch()
        choices.clear();choices[all_chars]=""
        for c in sorted({m.character for m in state["matches"] if m.character},key=display):choices[display(c)]=c
        combo.configure(values=list(choices))
        if own.get() not in choices:own.set(all_chars)
        render()
    win.refresh_analytics=refresh;refresh();return win
