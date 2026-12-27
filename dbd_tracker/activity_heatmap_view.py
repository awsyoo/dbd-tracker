"""Native interactive weekday/hour heatmap, using saved matches only."""
from collections import Counter
import tkinter as tk
from tkinter import ttk
from datetime import date
import sqlite3

from dbd_tracker.activity_heatmap import (METRICS, PERCENT_METRICS, KILLER_METRICS, MIN_SAMPLE,
                              MetricValue, prepare_matches, build_heatmap, scale_max, color_for)
from dbd_tracker.encounter_graph import period_bounds
from dbd_tracker import desktop_theme as theme

NAMES = {
    "matches": ("Количество матчей", "Matches"),
    "win_rate": ("Процент побед", "Win rate"),
    "score": ("Средние очки", "Average score"),
    "escape_rate": ("Процент побегов", "Escape rate"),
    "kills_per_match": ("Среднее убийств", "Average kills"),
    "kill_rate": ("Процент убийств", "Kill rate"),
    "four_k_rate": ("Матчи 4K, %", "4K rate"),
}
WEEK = (("Пн", "Mon"), ("Вт", "Tue"), ("Ср", "Wed"), ("Чт", "Thu"),
        ("Пт", "Fri"), ("Сб", "Sat"), ("Вс", "Sun"))
FULL_WEEK = (("Понедельник", "Monday"), ("Вторник", "Tuesday"), ("Среда", "Wednesday"),
             ("Четверг", "Thursday"), ("Пятница", "Friday"), ("Суббота", "Saturday"),
             ("Воскресенье", "Sunday"))


def format_value(metric, value, ru=False, compact=False):
    if value is None:return "—"
    if metric in PERCENT_METRICS:
        text=f"{value:.0%}" if compact else f"{value:.1%}"
    elif metric=="kills_per_match":
        text=f"{value:.1f}" if compact else f"{value:.2f}"
    elif compact and value>=1000:
        text=f"{value/1000:.1f}k" if value<10000 else f"{value/1000:.0f}k"
    else:text=f"{value:,.0f}".replace(","," ")
    return text.replace(".",",") if ru else text


def open_heatmap(parent, fetch, language, canonical, display, back):
    ru=language=="ru"
    L=lambda a,b:a if ru else b
    label=lambda k:NAMES[k][0 if ru else 1]
    win=ttk.Frame(parent,padding=(16,12))
    head=ttk.Frame(win);head.pack(fill="x")
    ttk.Button(head,text=L("‹ Статистика","‹ Statistics"),command=back,style="Toolbar.TButton").pack(side="left",padx=(0,12))
    ttk.Label(head,text=L("Тепловая карта","Activity heatmap"),style="Heading.TLabel").pack(side="left")
    summary=tk.StringVar(master=win)
    ttk.Label(head,textvariable=summary,style="Muted.TLabel").pack(side="right")
    ttk.Label(win,text=L("День и час сохранения итогового экрана · локальное время",
                         "Scoreboard save day and hour · local time"),style="Muted.TLabel").pack(anchor="w",pady=(4,10))
    filters=ttk.Frame(win);filters.pack(fill="x")
    periods={"all":L("Всё время","All time"),"7":L("7 дней","7 days"),"30":L("30 дней","30 days"),
             "90":L("90 дней","90 days"),"custom":L("Свой период","Custom range")}
    roles={"":L("Все роли","All roles"),"survivor":L("Выживший","Survivor"),"killer":L("Убийца","Killer")}
    period=tk.StringVar(master=win,value=periods["all"])
    role=tk.StringVar(master=win,value=roles[""])
    all_chars=L("Все персонажи","All characters")
    char=tk.StringVar(master=win,value=all_chars)
    metric=tk.StringVar(master=win,value=label("matches"))
    def combo(parent,title,var,values,width,expand=False):
        ttk.Label(parent,text=title,style="Muted.TLabel").pack(side="left",padx=(0,5))
        box=ttk.Combobox(parent,textvariable=var,values=values,state="readonly",width=width)
        box.pack(side="left",padx=(0,10),fill="x" if expand else "none",expand=expand)
        return box
    period_box=combo(filters,L("Период","Period"),period,list(periods.values()),13)
    role_box=combo(filters,L("Роль","Role"),role,list(roles.values()),12)
    char_box=combo(filters,L("Персонаж","Character"),char,[all_chars],16,True)
    dates=ttk.Frame(win)
    start=tk.StringVar(master=win);end=tk.StringVar(master=win)
    ttk.Label(dates,text=L("С (дд.мм.гггг)","From (dd.mm.yyyy)")).pack(side="left")
    ttk.Entry(dates,textvariable=start,width=12).pack(side="left",padx=6)
    ttk.Label(dates,text=L("По","To")).pack(side="left")
    ttk.Entry(dates,textvariable=end,width=12).pack(side="left",padx=6)
    ttk.Button(dates,text=L("Применить","Apply"),command=lambda:render()).pack(side="left")
    metric_row=ttk.Frame(win);metric_row.pack(fill="x",pady=(9,4))
    metric_box=combo(metric_row,L("Показатель","Metric"),metric,[label(k) for k in METRICS],25)
    notice=tk.StringVar(master=win)
    ttk.Label(metric_row,textvariable=notice,style="Muted.TLabel",wraplength=375).pack(side="left",fill="x",expand=True)

    # Fixed in-window detail, not a popup that could land on a second monitor.
    detail=ttk.Frame(win,style="Surface.TFrame",padding=(10,7));detail.pack(side="bottom",fill="x",pady=(6,0))
    detail_title=tk.StringVar(master=win);detail_text=tk.StringVar(master=win);warning=tk.StringVar(master=win)
    ttk.Label(detail,textvariable=detail_title,style="Surface.TLabel",font=("Segoe UI",11,"bold")).pack(anchor="w")
    detail_label=ttk.Label(detail,textvariable=detail_text,style="SurfaceMuted.TLabel",justify="left",wraplength=720)
    detail_label.pack(anchor="w",fill="x",pady=(3,0))
    tk.Label(detail,textvariable=warning,bg=theme.SURFACE,fg=theme.UNCERTAIN_TEXT,anchor="w",justify="left",wraplength=720).pack(anchor="w",fill="x",pady=(3,0))
    detail.bind("<Configure>",lambda e:detail_label.configure(wraplength=max(220,e.width-22)))
    legend=ttk.Frame(win);legend.pack(side="bottom",fill="x")
    legend_text=tk.StringVar(master=win)
    ttk.Label(legend,textvariable=legend_text,style="Muted.TLabel",wraplength=750).pack(anchor="w")
    canvas=tk.Canvas(win,bg=theme.SURFACE,highlightthickness=1,highlightbackground=theme.BORDER,height=228,takefocus=True)
    canvas.pack(fill="both",expand=True,pady=(5,4))
    state=dict(rows=(),data=None,character_labels={},metric="matches",selected=None,grid=None,selection_item=None)
    def role_key():return next(k for k,v in roles.items() if v==role.get())
    def metric_key():return next(k for k in METRICS if label(k)==metric.get())
    def update_choices():
        r=role_key()
        keys={m.character for m in state["rows"] if m.character and (not r or m.match.role==r)}
        # Localized labels, disambiguated if two canonical names share one label.
        display_names={k:display(k) for k in keys}
        counts=Counter(display_names.values())
        options={all_chars:""}
        for k in sorted(keys,key=lambda c:(display_names[c].casefold(),c)):
            name=display_names[k]
            if counts[name]>1 or name==all_chars:name+=f" ({k})"
            options[name]=k
        old=state["character_labels"].get(char.get(),"")
        state["character_labels"]=options
        char_box.configure(values=list(options))
        char.set(next((n for n,k in options.items() if k==old),all_chars))
        valid=[k for k in METRICS if not (r=="survivor" and k in KILLER_METRICS or r=="killer" and k=="escape_rate")]
        metric_box.configure(values=[label(k) for k in valid])
        if metric_key() not in valid:metric.set(label("matches"))

    def refresh():
        try:
            state["rows"]=prepare_matches(fetch(),canonical)
            update_choices();render()
        except (sqlite3.Error,OSError,ValueError) as exc:notice.set(L("Ошибка истории: ","History error: ")+str(exc))

    def render():
        try:
            key=next(k for k,v in periods.items() if v==period.get())
            a,b=period_bounds(key,today=date.today(),start=start.get(),end=end.get())
        except (ValueError,StopIteration):
            notice.set(L("Проверь даты периода.","Check the date range."));return
        state["data"]=build_heatmap(state["rows"],start=a,end=b,role=role_key(),character=state["character_labels"].get(char.get(),""))
        state["metric"]=metric_key();state["selected"]=None
        total=state["data"].total
        summary.set(L("Матчей: ","Matches: ")+str(total.total))
        omitted=state["data"].undated
        notice.set((L("Без корректной даты: ","Invalid/future dates: ")+str(omitted)) if omitted else "")
        draw();show_detail()
    def change_metric(_=None):
        state["metric"]=metric_key();draw();show_detail()
    def change_period(_=None):
        if period.get()==periods["custom"]:dates.pack(fill="x",before=metric_row,pady=(7,0))
        else:dates.pack_forget();render()
    def change_role(_=None):
        update_choices();render()

    def short_detail(k,cell):
        stat=cell.metric(k)
        return f"{label(k)}: {format_value(k,stat.value,ru)} ({stat.sample} "+L("матч.","matches")+")"

    def show_detail():
        data=state["data"]
        if data is None:return
        selected=state["selected"]
        cell=data.total if selected is None else data.cells[selected[0]][selected[1]]
        stat=cell.metric(state["metric"])
        if selected is None:
            title=L("Выбранный период","Selected period")
        else:
            d,h=selected
            title=f"{FULL_WEEK[d][0 if ru else 1]} · {h:02d}:00–{h:02d}:59"
        detail_title.set(f"{title}   ·   {label(state['metric'])}: {format_value(state['metric'],stat.value,ru)}   ·   n={stat.sample}")
        detail_text.set(L("Матчей","Matches")+f": {cell.total}   ·   "+L("Выживший","Survivor")+f": {cell.survivor}   ·   "+L("Убийца","Killer")+f": {cell.killer}\n"+
                        "   ·   ".join(short_detail(k,cell) for k in ("win_rate","score","escape_rate","kills_per_match"))+"\n"+
                        "   ·   ".join(short_detail(k,cell) for k in ("kill_rate","four_k_rate")))
        if not cell.total:warning.set(L("Нет матчей. Наведи на ячейку с данными.","No matches. Hover a cell with data."))
        elif stat.value is None:warning.set(L("Для этого показателя нет известных результатов.","No known results for this metric."))
        elif state["metric"]!="matches" and stat.small:warning.set(L("Малая выборка (менее 5 матчей): не делай выводов о результативности.","Small sample (fewer than 5 matches): avoid performance conclusions."))
        else:warning.set(L("Победа: побег или 3–4K. Это описательная статистика, не прогноз.","Win = escape or 3–4K. Descriptive statistics, not a prediction."))

    def draw(_=None):
        canvas.delete("all");state["selection_item"]=None;state["grid"]=None
        data=state["data"];w=canvas.winfo_width();h=canvas.winfo_height()
        if data is None or w<150 or h<110:return
        x0,y0=38,24;right=w-9;bottom=h-35
        cw=(right-x0)/24;ch=(bottom-y0)/7
        state["grid"]=(x0,y0,cw,ch)
        k=state["metric"];maximum=scale_max(data,k)
        for hour in range(24):
            canvas.create_text(x0+(hour+.5)*cw,y0-12,text=f"{hour:02d}",fill=theme.MUTED,font=("Segoe UI",9))
        for day,row in enumerate(data.cells):
            canvas.create_text(x0-8,y0+(day+.5)*ch,text=WEEK[day][0 if ru else 1],anchor="e",fill=theme.MUTED,font=("Segoe UI",9))
            for hour,cell in enumerate(row):
                stat=cell.metric(k);x=x0+hour*cw;y=y0+day*ch
                missing=not cell.total or stat.value is None
                color=color_for(k,stat,maximum)
                canvas.create_rectangle(x+1,y+1,x+cw-1,y+ch-1,fill=color,outline="")
                if not missing:
                    txt=format_value(k,stat.value,ru,True)
                    if cw>=24 and ch>=16 and len(txt)*5.5<=cw-3:
                        canvas.create_text(x+cw/2,y+ch/2,text=txt,fill=theme.TEXT,font=("Segoe UI",8))
                    if k!="matches" and stat.small:
                        canvas.create_line(x+3,y+ch-4,x+cw-3,y+ch-4,fill=theme.UNCERTAIN_BORDER,dash=(2,2))
                elif cell.total and cw>16:
                    canvas.create_text(x+cw/2,y+ch/2,text="·",fill=theme.MUTED,font=("Segoe UI",10))
        # Actual scale, with a separate neutral "no data" swatch.
        y=bottom+14
        for i in range(5):
            v=maximum*i/4
            canvas.create_rectangle(x0+i*17,y,x0+i*17+15,y+10,fill=color_for(k,MetricValue(v,MIN_SAMPLE),maximum),outline="")
        canvas.create_text(x0+88,y+5,text=f"0  →  {format_value(k,maximum,ru,True)}",anchor="w",fill=theme.MUTED,font=("Segoe UI",9))
        canvas.create_rectangle(w-135,y,w-123,y+10,fill="#28282D",outline=theme.BORDER)
        canvas.create_text(w-118,y+5,text=L("Нет данных","No data"),anchor="w",fill=theme.MUTED,font=("Segoe UI",9))
        legend=L("Пунктир: менее 5 известных матчей. Наведи для подробностей.",
                 "Dashed: fewer than 5 known matches. Hover for details.") if k!="matches" else L(
                 "Насыщенность цвета соответствует числу матчей. Наведи для подробностей.",
                 "Color intensity reflects match count. Hover for details.")
        if k=="win_rate":legend+=L(" Победа: побег или 3–4K."," Win: escape or 3–4K.")
        legend_text.set(legend)
        highlight()

    def highlight():
        if state["selection_item"] is not None:canvas.delete(state["selection_item"]);state["selection_item"]=None
        if state["selected"] is not None and state["grid"]:
            day,hour=state["selected"];x,y,cw,ch=state["grid"]
            x+=hour*cw;y+=day*ch
            state["selection_item"]=canvas.create_rectangle(x+1,y+1,x+cw-1,y+ch-1,outline=theme.FOCUS,width=2)

    def select(day,hour):
        if state["selected"]!=(day,hour):
            state["selected"]=(day,hour);highlight();show_detail()
    def hover(e):
        if not state["grid"]:return
        x,y,cw,ch=state["grid"];d=int((e.y-y)//ch);hr=int((e.x-x)//cw)
        if 0<=d<7 and 0<=hr<24:select(d,hr)
    def step(dd,dh):
        d,h=state["selected"] or (0,0)
        select(max(0,min(6,d+dd)),max(0,min(23,h+dh)));return "break"
    canvas.bind("<Configure>",draw);canvas.bind("<Motion>",hover)
    canvas.bind("<Button-1>",lambda e:(canvas.focus_set(),hover(e)))
    for key,dd,dh in (("Up",-1,0),("Down",1,0),("Left",0,-1),("Right",0,1)):
        canvas.bind("<"+key+">",lambda e,d=dd,h=dh:step(d,h))
    period_box.bind("<<ComboboxSelected>>",change_period);role_box.bind("<<ComboboxSelected>>",change_role)
    char_box.bind("<<ComboboxSelected>>",lambda _:render());metric_box.bind("<<ComboboxSelected>>",change_metric)
    win.refresh_heatmap=refresh
    win.heatmap_state=state;win.heatmap_canvas=canvas;win.heatmap_metric=metric_box
    win.heatmap_role=role_box;win.heatmap_character=char_box;win.heatmap_period=period_box
    win.heatmap_select=select;win.heatmap_detail=detail_title;win.heatmap_warning=warning
    refresh()
    return win
