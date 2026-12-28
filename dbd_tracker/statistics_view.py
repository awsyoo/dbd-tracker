"""Native, read-only local statistics dashboard using the desktop palette."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
import math
from dbd_tracker.personal_stats import build_stats,filter_matches
from dbd_tracker.character_artwork import favorite_characters
from dbd_tracker.portrait_view import PortraitLabel
from datetime import datetime
from dbd_tracker.localization import translate
from dbd_tracker import desktop_theme as theme

BLUE="#99BFDA"
RED="#E78C95"
GRAY="#92969E"

def number(value):
    return "—" if value is None else f"{value:,}".replace(","," ")

def decimal(value,language):
    if value is None:return "—"
    text=f"{value:.2f}"
    return text.replace(".",",") if language=="ru" else text

def percent(value,language):
    if value is None:return "—"
    text=f"{value:.1%}"
    return text.replace(".",",") if language=="ru" else text

class TrendChart(ttk.Frame):
    """Responsive chart: stacked activity bars or two rate series, with gaps."""
    def __init__(self,parent,language,performance=False):
        super().__init__(parent)
        self.L=lambda t:translate(language,t)
        self.language=language
        self.performance=performance
        self.buckets=()
        self.selected=None
        self.points=[]
        head=ttk.Frame(self);head.pack(fill="x",pady=(0,5))
        ttk.Label(head,text=self.L("Динамика результатов" if performance else "Активность по датам"),style="Section.TLabel").pack(side="left")
        for name,color in reversed(((("Побеги, %",BLUE),("Убийства, %",RED)) if performance else (("Выживший",BLUE),("Убийца",RED),("Не определена",GRAY)))):
            tk.Label(head,text="● "+self.L(name),fg=color,bg=theme.BG,font=("Segoe UI",9)).pack(side="right",padx=(8,0))
        self.canvas=tk.Canvas(self,height=175,bg=theme.SURFACE,bd=0,highlightthickness=0,takefocus=True)
        self.canvas.pack(fill="x")
        self.detail=tk.StringVar(master=self,value="")
        ttk.Label(self,textvariable=self.detail,style="Muted.TLabel",wraplength=900).pack(anchor="w",pady=(3,0))
        self.canvas.bind("<Configure>",lambda _:self.draw())
        self.canvas.bind("<Motion>",self.hover)
        self.canvas.bind("<Button-1>",lambda event:(self.canvas.focus_set(),self.hover(event)))
        self.canvas.bind("<Left>",lambda _:self.step(-1))
        self.canvas.bind("<Right>",lambda _:self.step(1))
        self.canvas.bind("<FocusIn>",lambda _:self.draw())

    def set_data(self,buckets):
        self.buckets=tuple(buckets);self.selected=None
        self.detail.set(self.L("Наведи на график, чтобы увидеть значения за период.") if any(b.summary.total for b in self.buckets) else "")
        self.draw()

    def hover(self,event):
        if not self.points:return
        index=min(range(len(self.points)),key=lambda i:abs(self.points[i]-event.x))
        if index!=self.selected:
            self.selected=index;self.draw()

    def step(self,delta):
        if self.buckets:
            self.selected=max(0,min(len(self.buckets)-1,(self.selected if self.selected is not None else len(self.buckets)-1)+delta))
            self.draw()
        return "break"

    def draw(self):
        c=self.canvas;c.delete("all");self.points=[]
        w=c.winfo_width();h=c.winfo_height()
        if w<100 or h<60:return
        x0,x1,y0,y1=48,w-20,14,h-29
        if not self.buckets or not any(b.summary.total for b in self.buckets):
            c.create_text(w/2,h/2,text=self.L("Нет матчей за выбранный период"),fill=theme.MUTED,font=("Segoe UI",10))
            return
        raw_max=max(b.summary.total for b in self.buckets)
        if self.performance:
            scale=1
            ticks=(0,.25,.5,.75,1)
        else:
            power=10**max(0,int(math.log10(max(1,raw_max)))-1)
            step=max(1,math.ceil(raw_max/(4*power))*power)
            scale=step*4;ticks=[step*i for i in range(5)]
        for value in ticks:
            y=y1-(value/scale)*(y1-y0)
            c.create_line(x0,y,x1,y,fill=theme.LINE)
            c.create_text(x0-7,y,text=f"{value:.0%}" if self.performance else str(value),anchor="e",fill=theme.MUTED,font=("Segoe UI",9))
        n=len(self.buckets);gap=(x1-x0)/n
        self.points=[x0+(i+.5)*gap for i in range(n)]
        if self.performance:
            for color,role,rate in ((BLUE,"survivor","escape_rate"),(RED,"killer","kill_rate")):
                previous=None
                for x,b in zip(self.points,self.buckets):
                    p=getattr(getattr(b.summary,role),rate)
                    if p is None:previous=None;continue
                    y=y1-p*(y1-y0)
                    if previous:c.create_line(*previous,x,y,fill=color,width=2)
                    c.create_oval(x-3,y-3,x+3,y+3,fill=color,outline=theme.SURFACE,width=1)
                    previous=(x,y)
            if not any(b.summary.survivor.known or b.summary.killer.known for b in self.buckets):
                c.create_text((x0+x1)/2,(y0+y1)/2,text=self.L("Недостаточно известных исходов"),fill=theme.TEXT,font=("Segoe UI",10))
        else:
            width=max(2,min(gap*.62,40))
            for x,b in zip(self.points,self.buckets):
                top=y1
                for count,color in ((b.summary.survivor.matches,BLUE),(b.summary.killer.matches,RED),(b.summary.unknown,GRAY)):
                    if not count:continue
                    y=top-count/scale*(y1-y0)
                    c.create_rectangle(x-width/2,y,x+width/2,top,fill=color,outline="")
                    top=y
        # Keep axis labels readable on narrower screens; every bin is still selectable.
        stride=max(1,math.ceil(n/max(2,int((x1-x0)/95))))
        for i,(x,b) in enumerate(zip(self.points,self.buckets)):
            if i%stride==0 or i==n-1 and n>1 and (i%stride)>stride/2:
                label=b.start.strftime("%m.%y") if (self.buckets[-1].end-self.buckets[0].start).days>=365 else b.start.strftime("%d.%m") if n>1 else b.start.strftime("%d.%m.%y")
                c.create_text(x,y1+10,text=label,anchor="n",fill=theme.MUTED,font=("Segoe UI",9))
        if self.selected is not None and self.selected<n:
            b=self.buckets[self.selected];x=self.points[self.selected]
            c.create_line(x,y0,x,y1,fill=theme.TEXT,dash=(3,4))
            s=b.summary
            if self.performance:
                detail=self.L("{date}  |  Побеги: {escaped} ({known_s} исходов)  |  Убийства: {kills} ({known_k} полных матчей)").format(
                    date=b.full_label,escaped=percent(s.survivor.escape_rate,self.language),known_s=s.survivor.known,
                    kills=percent(s.killer.kill_rate,self.language),known_k=s.killer.known)
            else:
                detail=self.L("{date}  |  Матчей: {total}  |  Выживший: {survivor}  |  Убийца: {killer}").format(
                    date=b.full_label,total=s.total,survivor=s.survivor.matches,killer=s.killer.matches)
                if s.unknown:detail+="  |  "+self.L("Не определена")+": "+str(s.unknown)
            self.detail.set(detail)


def open_dashboard(parent,fetch_matches,language,*,embedded=False,open_heatmap=None,open_maps=None,open_sessions=None,open_matchups=None,portraits=None,display_character=lambda s:s):
    L=lambda t:translate(language,t)
    win=theme.page_window(parent,L("DBD Tracker · Моя статистика"),(1180, 850),(760, 500),embedded)
    mast=ttk.Frame(win,padding=(20,14,20,8));mast.pack(fill="x")
    ttk.Label(mast,text=L("Моя статистика"),style="Heading.TLabel").pack(side="left")
    periods={None:L("За всё время"),7:L("Последние 7 дней"),30:L("Последние 30 дней"),90:L("Последние 90 дней")}
    selected=tk.StringVar(master=win,value=periods[None])
    if not embedded:ttk.Button(mast,text=L("Закрыть"),command=win.destroy).pack(side="right")
    selector=ttk.Combobox(mast,textvariable=selected,values=list(periods.values()),state="readonly",width=20)
    selector.pack(side="right",padx=(8,12))
    ttk.Label(mast,text=L("Период"),style="Muted.TLabel").pack(side="right")
    if any((open_sessions,open_matchups,open_maps,open_heatmap)):
        reports=ttk.Frame(win,padding=(20,0,20,8));reports.pack(fill="x")
        for text,action in (("Игровые сессии",open_sessions),("Против убийц",open_matchups),("Карты",open_maps),("Тепловая карта",open_heatmap)):
            if action:ttk.Button(reports,text=L(text),command=action,style="Toolbar.TButton").pack(side="left",padx=(0,8))
    ttk.Separator(win).pack(fill="x",padx=20)
    body=ttk.Frame(win,padding=(20,0,12,12));body.pack(fill="both",expand=True)
    scroll=ttk.Scrollbar(body,orient="vertical")
    canvas=tk.Canvas(body,bg=theme.BG,highlightthickness=0,bd=0,yscrollcommand=scroll.set)
    scroll.configure(command=canvas.yview)
    scroll.pack(side="right",fill="y");canvas.pack(side="left",fill="both",expand=True)
    content=ttk.Frame(canvas,padding=(0,10,6,6))
    viewport=canvas.create_window((0,0),window=content,anchor="nw")
    canvas.bind("<Configure>",lambda event:canvas.itemconfigure(viewport,width=max(1,event.width)))
    content.bind("<Configure>",lambda _:canvas.configure(scrollregion=canvas.bbox("all")))
    def wheel(event):
        if isinstance(event.widget,ttk.Combobox):return
        delta=event.delta or (120 if getattr(event,"num",0)==4 else -120)
        canvas.yview_scroll(-1 if delta>0 else 1,"units")
    for event in ("<MouseWheel>","<Button-4>","<Button-5>"):win.bind(event,wheel)
    if not embedded:win.bind("<Escape>",lambda _:win.destroy())

    # Compact period counts, always visible independently of the chosen filter.
    activity=ttk.Frame(content,style="Card.TFrame",padding=(15,11));activity.pack(fill="x",pady=(0,12))
    values={};unknown_widgets=[]
    for column,title in enumerate(("", "За всё время","За 7 дней","За 30 дней")):
        activity.columnconfigure(column,weight=1,uniform="activity" if column else "")
        ttk.Label(activity,text=L(title) if title else L("Матчи"),style="SurfaceMuted.TLabel").grid(row=0,column=column,sticky="w" if column==0 else "e",padx=6,pady=(0,4))
    for row,(key,label,color) in enumerate((("total","Всего матчей",theme.TEXT),("survivor","Выживший",BLUE),("killer","Убийца",RED),("unknown","Не определена",GRAY)),1):
        row_label=tk.Label(activity,text=L(label),fg=color,bg=theme.SURFACE,font=("Segoe UI",10,"bold" if key=="total" else "normal"))
        row_label.grid(row=row,column=0,sticky="w",padx=6,pady=1)
        if key=="unknown":unknown_widgets.append(row_label)
        for col in range(1,4):
            var=tk.StringVar(master=win);values[(key,col)]=var
            value_label=tk.Label(activity,textvariable=var,fg=color,bg=theme.SURFACE,font=("Segoe UI",10,"bold" if key=="total" else "normal"))
            value_label.grid(row=row,column=col,sticky="e",padx=6,pady=1)
            if key=="unknown":unknown_widgets.append(value_label)

    panel_title=tk.StringVar(master=win)
    ttk.Label(content,textvariable=panel_title,style="Muted.TLabel").pack(anchor="w",pady=(0,6))
    roles=ttk.Frame(content);roles.pack(fill="x")
    roles.columnconfigure(0,weight=1,uniform="role");roles.columnconfigure(1,weight=1,uniform="role")
    metrics={}
    distribution=[];favorites={}
    def role_panel(role,column,accent):
        panel=ttk.Frame(roles,style="Card.TFrame",padding=(15,12))
        panel.grid(row=0,column=column,sticky="nsew",padx=(0,6) if column==0 else (6,0))
        panel.columnconfigure(0,weight=1);panel.columnconfigure(1,weight=0)
        tk.Label(panel,text=L("Выживший" if role=="survivor" else "Убийца"),bg=theme.SURFACE,fg=accent,font=("Segoe UI",13,"bold")).grid(row=0,column=0,sticky="w",columnspan=2)
        rate=tk.StringVar(master=win);metrics[(role,"rate")]=rate
        tk.Label(panel,textvariable=rate,bg=theme.SURFACE,fg=theme.TEXT,font=("Segoe UI",29,"bold")).grid(row=1,column=0,sticky="w",pady=(2,0))
        ttk.Label(panel,text=L("Процент побегов" if role=="survivor" else "Процент убийств"),style="SurfaceMuted.TLabel").grid(row=2,column=0,columnspan=2,sticky="w",pady=(0,8))
        rows=(("matches","Матчей"),("known","С известным итогом"),("wins","Побеги"),("deaths","Смерти"),("disconnects","Выходы"),("score","Средние очки"),("streak","Лучшая серия побегов")) if role=="survivor" else (
              ("matches","Матчей"),("known","С полным итогом"),("kills","Убийств (полные матчи)"),("average","Среднее убийств"),("three_four","3–4 убийства, %"),("score","Средние очки"),("streak","Лучшая серия 3+ убийств"))
        for i,(key,label) in enumerate(rows,3):
            ttk.Label(panel,text=L(label),style="SurfaceMuted.TLabel").grid(row=i,column=0,sticky="w",pady=1)
            var=tk.StringVar(master=win);metrics[(role,key)]=var
            ttk.Label(panel,textvariable=var,style="Surface.TLabel",font=("Segoe UI",10,"bold")).grid(row=i,column=1,sticky="e",padx=(10,0),pady=1)
        if role=="killer":
            strip=ttk.Frame(panel,style="Surface.TFrame");strip.grid(row=10,column=0,columnspan=2,sticky="ew",pady=(7,0))
            for i in range(5):
                strip.columnconfigure(i,weight=1,uniform="kills")
                value=tk.StringVar(master=win);distribution.append(value)
                ttk.Label(strip,text=f"{i}K",style="SurfaceMuted.TLabel").grid(row=0,column=i,pady=(0,2))
                ttk.Label(strip,textvariable=value,style="Surface.TLabel",font=("Segoe UI",10,"bold")).grid(row=1,column=i)
        else:
            ttk.Label(panel,text=L("Выходы и неизвестные исходы не входят в процент побегов."),style="SurfaceMuted.TLabel",wraplength=320).grid(row=10,column=0,columnspan=2,sticky="w",pady=(7,0))
        if portraits is not None:
            favorite=ttk.Frame(panel,style="Surface.TFrame")
            favorite.grid(row=11,column=0,columnspan=2,sticky="ew",pady=(10,0))
            icon=PortraitLabel(favorite,portraits,width=36,height=38,style="Surface.TLabel")
            icon.pack(side="left",padx=(0,8))
            texts=ttk.Frame(favorite,style="Surface.TFrame");texts.pack(side="left",fill="x",expand=True)
            ttk.Label(texts,text="Самый частый персонаж" if language=="ru" else "Most played character",style="SurfaceMuted.TLabel").pack(anchor="w")
            label=ttk.Label(texts,style="Surface.TLabel",wraplength=215);label.pack(anchor="w")
            favorites[role]=(favorite,icon,label)
    role_panel("survivor",0,BLUE);role_panel("killer",1,RED)
    ttk.Label(content,text=L("Убийства учитываются только в матчах с известными исходами всех четырёх выживших."),style="Muted.TLabel",wraplength=900).pack(anchor="w",pady=(5,10))
    ttk.Label(content,text=L("Серии: выбранный период, отдельно по ролям. Неизвестный исход прерывает серию; три подтверждённых убийства достаточны."),style="Muted.TLabel",wraplength=900).pack(anchor="w",pady=(0,10))
    chart_activity=TrendChart(content,language)
    chart_activity.pack(fill="x",pady=(2,12))
    chart_performance=TrendChart(content,language,performance=True)
    chart_performance.pack(fill="x",pady=(2,8))
    notice=tk.StringVar(master=win)
    ttk.Label(content,textvariable=notice,style="Muted.TLabel",wraplength=900).pack(anchor="w")
    def render():
        days=next((d for d,name in periods.items() if name==selected.get()),None)
        matches=list(fetch_matches());now=datetime.now().astimezone()
        stats=build_stats(matches,days,now)
        if favorites:
            chosen=favorite_characters(filter_matches(matches,days,now),portraits._canonical)
            for role,(block,icon,label) in favorites.items():
                if role not in chosen:block.grid_remove();continue
                name,count=chosen[role]
                block.grid();icon.show(role,name);label.configure(text=f"{display_character(name)} · {number(count)}")
        for col,s in enumerate(stats.activity,1):
            for key in ("total","survivor","killer","unknown"):
                value=getattr(s,key)
                values[(key,col)].set(number(value.matches if key in ("survivor","killer") else value))
        for widget in unknown_widgets:
            if any(x.unknown for x in stats.activity):widget.grid()
            else:widget.grid_remove()
        s=stats.summary
        panel_title.set(L("Выбранный период: {count} матчей").format(count=number(s.total)))
        for role,rs in (("survivor",s.survivor),("killer",s.killer)):
            fields={"matches":number(rs.matches),"known":f"{rs.known} / {rs.matches}","score":number(round(rs.avg_score)) if rs.avg_score is not None else "—"}
            if role=="survivor":
                fields.update(rate=percent(rs.escape_rate,language),wins=number(rs.wins),deaths=number(rs.deaths),disconnects=number(rs.disconnects),streak=number(stats.best_escape_streak))
            else:
                fields.update(rate=percent(rs.kill_rate,language),kills=number(rs.kills),average=decimal(rs.kills_per_match,language),three_four=percent(rs.three_four_rate,language),streak=number(stats.best_kill_streak))
            for key,value in fields.items():metrics[(role,key)].set(value)
        for value,count in zip(distribution,s.killer.distribution):value.set(number(count) if s.killer.known else "—")
        chart_activity.set_data(stats.trend);chart_performance.set_data(stats.trend)
        notice.set(L("Матчи с некорректной или будущей датой не показаны на графике: {count}.").format(count=stats.undated) if stats.undated else "")
        win._statistics=stats  # Read-only data snapshot; also available for GUI smoke tests.
    if embedded:
        # A frame does not receive its children's Toplevel bindtags.
        def bind_wheel(widget):
            for child in widget.winfo_children():
                if not isinstance(child,ttk.Combobox):
                    for event in ("<MouseWheel>","<Button-4>","<Button-5>"):child.bind(event,wheel,add="+")
                bind_wheel(child)
        bind_wheel(body)
    selector.bind("<<ComboboxSelected>>",lambda _:render())
    win.refresh_stats=render
    try:
        render();win.update_idletasks();win.lift()
    except Exception:
        win.destroy();raise
    return win
