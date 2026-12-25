"""Compact interactive timeline, using the existing desktop theme."""
import tkinter as tk
from tkinter import ttk
import desktop_theme as theme
from timeline_catalog import GROUPS,event_group,event_label

LABELS={
 "hook_stage":("Стадия крюка","Hook stage"),"hatch_open":("Люк открыт","Hatch open"),"hatch_closed":("Люк закрыт","Hatch closed"),
 "repair_start":("Начал ремонт","Repair started"),"repair_end":("Закончил ремонт","Repair ended"),
 "self_heal_start":("Начал самолечение","Self-healing started"),"self_heal_end":("Закончил самолечение","Self-healing ended"),
 "heal_other_start":("Начал лечить другого","Healing teammate started"),"heal_other_end":("Закончил лечить другого","Healing teammate ended"),
 "deep_wound":("Глубокая рана","Deep wound"),"deep_wound_end":("Глубокая рана исчезла","Deep wound ended"),
 "chase_start":("Начало погони","Chase started"),"chase_end":("Конец погони","Chase ended"),"chase_interval":("Погоня","Chase"),
 "exit_ready":("Выходы доступны","Exit gates powered"),"gate_open":("Начало коллапса","Endgame collapse started"),
 "bot_present":("Обнаружена плашка BOT","BOT badge detected"),
 "injured":("Ранение","Injured"),"injured_interval":("Ранен","Injured"),"healed":("Исцеление","Healed"),
 "escaped":("Побег","Escaped"),"sacrificed":("Жертвоприношение","Sacrificed"),"generators_complete":("Все генераторы починены","All generators completed"),
 "start":("Начало наблюдения","Observation started"),"end":("Итоговый экран","End screen"),
 "interrupted":("Конец наблюдения","Observation ended"),"gap":("Потеря HUD","HUD unavailable"),
 "resume":("Возобновление","Resumed"),"hooked":("Крюк","Hooked"),"unhook":("Снятие с крюка","Unhooked"),
 "downed":("Падение","Downed"),"carried":("Переноска","Carried"),"dead":("Смерть","Death"),
 "free":("Обычный портрет","Portrait visible"),"recovered":("Поднятие с земли","Recovered"),
 "released":("Освобождение","Released"),"generator":("Генератор","Generator"),"score":("Очки","Score"),
 "hooked_interval":("На крюке","On hook"),"downed_interval":("На земле","Dying"),
 "carried_interval":("Переноска","Carried"),
}
COLORS={"hook_stage":"#A886DB","hatch_open":theme.OK,"hatch_closed":theme.KILLER,"repair_start":theme.OK,"self_heal_start":theme.OK,"heal_other_start":theme.OK,"deep_wound":"#D9A34B","deep_wound_end":theme.OK,"chase_start":"#D9A34B","chase_end":theme.OK,"chase_interval":"#D9A34B","exit_ready":theme.OK,"gate_open":theme.KILLER,"injured":theme.UNCERTAIN_TEXT,"injured_interval":theme.UNCERTAIN_TEXT,"healed":theme.OK,"escaped":theme.OK,"sacrificed":theme.KILLER,"generators_complete":theme.OK,"hooked":"#A886DB","hooked_interval":"#A886DB","unhook":theme.OK,
        "generator":theme.OK,"downed":theme.KILLER,"downed_interval":theme.KILLER,
        "dead":"#E16A70","carried":"#D9A34B","carried_interval":"#D9A34B","score":"#E3BC78",
        "gap":"#E3BC78","recovered":theme.OK,"released":theme.OK}

def clock(ms):
    seconds=max(0,int(ms))//1000
    return f"{seconds//60:02}:{seconds%60:02}.{max(0,int(ms))%1000//100}"

def open_timeline(parent,match_id,data,language):
    ru=language=="ru"
    L=lambda a,b:a if ru else b
    win=tk.Toplevel(parent);win.title(L("Хронология матча","Match timeline")+f" #{match_id}")
    win.configure(bg=theme.BG);theme.dark_titlebar(win)
    win.geometry(f"{min(1160,win.winfo_screenwidth()-60)}x{min(760,win.winfo_screenheight()-100)}")
    panel=ttk.Frame(win,padding=18);panel.pack(fill="both",expand=True)
    ttk.Label(panel,text=L("Хронология","Timeline")+f" · #{match_id}",style="Heading.TLabel").pack(anchor="w")
    if not data:
        ttk.Label(panel,text=L("Для этого матча хронология не записана.","No timeline was recorded for this match."),style="Muted.TLabel").pack(anchor="w",pady=12)
        return win
    duration=max(data["duration_ms"],1000)
    text=L("Неполная запись","Partial recording") if data["partial"] else L("Наблюдение","Observation")
    events=data["events"]
    from timeline import metrics
    summary=metrics(data)
    ttk.Label(panel,text=f"{text}  ·  {clock(duration)}  ·  {len(events)} "+L("событий","events")+f"  ·  {summary['generators_observed']} "+L("генераторов зафиксировано","generators observed"),style="Muted.TLabel").pack(anchor="w",pady=(4,12))
    controls=ttk.Frame(panel);controls.pack(fill="x")
    query=tk.StringVar(master=win);lane=tk.StringVar(master=win);category=tk.StringVar(master=win);group_filter=tk.StringVar(master=win)
    lanes=[L("Все дорожки","All lanes"),L("Матч","Match")]
    for slot in range(4):
        player=data["participants"].get(str(slot),{})
        lanes.append(player.get("nickname") or L(f"Выживший {slot+1}",f"Survivor {slot+1}"))
    lanes.append(L("Мои очки","My score"))
    cats={"":L("Все события","All events"),"match":L("Жизненный цикл","Lifecycle"),"global":L("Глобальные","Global"),"state":L("Состояния","States"),"score":L("Очки","Score")}
    lane.set(lanes[0]);category.set(cats[""])
    groups={"":L("Все группы","All groups"),**{k:v[not ru] for k,v in GROUPS.items()}}
    group_filter.set(groups[""])
    ttk.Entry(controls,textvariable=query,width=25).pack(side="left")
    ttk.Combobox(controls,textvariable=lane,values=lanes,state="readonly",width=20).pack(side="left",padx=7)
    ttk.Combobox(controls,textvariable=category,values=list(cats.values()),state="readonly",width=20).pack(side="left")
    ttk.Combobox(controls,textvariable=group_filter,values=list(groups.values()),state="readonly",width=25).pack(side="left",padx=7)
    info=tk.StringVar(master=win,value=L("Колесо: масштаб · перетаскивание: перемещение","Wheel: zoom · drag: pan"))
    canvas=tk.Canvas(panel,height=255,bg=theme.SURFACE,highlightthickness=1,highlightbackground=theme.BORDER)
    canvas.pack(fill="x",pady=(10,4))
    ttk.Label(panel,textvariable=info,style="Muted.TLabel").pack(anchor="w",pady=(0,8))
    table=ttk.Frame(panel);table.pack(fill="both",expand=True)
    tree=ttk.Treeview(table,columns=("time","lane","group","event","duration"),show="headings",selectmode="browse")
    for key,label,width in [("time",L("Время","Time"),90),("lane",L("Дорожка","Lane"),150),("group",L("Группа","Group"),175),("event",L("Событие","Event"),290),("duration",L("Длительность","Duration"),110)]:
        tree.heading(key,text=label);tree.column(key,width=width,stretch=key=="event")
    bar=ttk.Scrollbar(table,orient="vertical",command=tree.yview);tree.configure(yscrollcommand=bar.set)
    tree.pack(side="left",fill="both",expand=True);bar.pack(side="right",fill="y")
    state={"left":0.,"span":float(duration),"selected":None,"drag":None,"visible":[],"marks":[]}
    left=145
    def lane_index(e):
        return e["participant_id"]+1 if e["participant_id"] is not None else 5 if e["category"]=="score" else 0
    def label(e):
        s=event_label(e,ru) or e["raw_text"] or LABELS.get(e["type"],(e["type"],e["type"]))[not ru]
        if e["type"]=="hook_stage":s+=f" {e['payload'].get('stage','?')}"
        if e["type"]=="generator":s+=f" ×{e['payload']['count']} ({e['payload']['remaining']})"
        if e["payload"].get("initial"):s+=" · "+L("наблюдалось","observed")
        return s
    def detail(e):
        return f"{clock(e['timestamp_ms'])} · {lanes[lane_index(e)+1]} · {label(e)}"+(f" · {clock(e['duration_ms'])}" if e["duration_ms"] is not None else "")+(" · "+L("неполный интервал","incomplete interval") if e["payload"].get("complete") is False else "")
    def filtered():
        q=query.get().strip().casefold()
        return [e for e in events if (lane.get()==lanes[0] or lanes[lane_index(e)+1]==lane.get()) and
                (category.get()==cats[""] or cats.get(e["category"])==category.get()) and
                (group_filter.get()==groups[""] or groups[event_group(e)]==group_filter.get()) and
                (not q or q in (label(e)+" "+(e["raw_text"] or "")).casefold())]
    def draw(*_):
        canvas.delete("all");state["marks"]=[]
        w=max(150,canvas.winfo_width()-left-14);span=state["span"];offset=state["left"]
        def pos(t):return left+(t-offset)*w/span
        for i in range(6):
            y=37+i*35
            canvas.create_text(9,y,text=lanes[i+1][:22],anchor="w",fill=theme.TEXT,font=("Segoe UI",9))
            canvas.create_line(left,y,left+w,y,fill=theme.BORDER)
        for i in range(6):
            x=left+i*w/5
            canvas.create_text(x,10,text=clock(offset+span*i/5),fill=theme.MUTED,font=("Segoe UI",8))
        buckets={}
        for e in state["visible"]:
            t=e["timestamp_ms"];end=t+(e["duration_ms"] or 0)
            if t>offset+span or end<offset:continue
            x=max(left,pos(t));y=37+lane_index(e)*35;color=COLORS.get(e["type"],theme.MUTED)
            if e["duration_ms"] is not None:
                x2=min(left+w,pos(end))
                if x2<x:continue
                canvas.create_rectangle(x,y-7,max(x+2,x2),y+7,fill=color,outline=theme.TEXT if e["id"]==state["selected"] else color,stipple="gray50" if e["payload"].get("complete") is False else "")
                state["marks"].append((x,max(x+2,x2),y,[e]))
            else:buckets.setdefault((lane_index(e),round(x/12)),[]).append(e)
        for (i,_),group in buckets.items():
            x=max(left,pos(group[0]["timestamp_ms"]));y=37+i*35
            selected=any(e["id"]==state["selected"] for e in group)
            color=COLORS.get(group[0]["type"],theme.MUTED)
            canvas.create_oval(x-5,y-5,x+5,y+5,fill=color,outline=theme.TEXT if selected else color,width=2)
            if len(group)>1:canvas.create_text(x,y-12,text=str(len(group)),fill=theme.TEXT,font=("Segoe UI",8))
            state["marks"].append((x-8,x+8,y,group))
    def refresh(*_):
        state["visible"]=filtered();tree.delete(*tree.get_children())
        for e in state["visible"]:
            tree.insert("","end",iid=str(e["id"]),values=(clock(e["timestamp_ms"]),lanes[lane_index(e)+1],groups[event_group(e)],label(e),
                clock(e["duration_ms"]) if e["duration_ms"] is not None else ""))
        draw()
    def reset():
        state.update(left=0.,span=float(duration));draw()
    ttk.Button(controls,text=L("Весь матч","Fit match"),command=reset).pack(side="right")
    def clamp(offset,span):
        return max(0,min(offset,max(0,duration-span)))
    def zoom(event):
        w=max(1,canvas.winfo_width()-left-14);fraction=max(0,min(1,(event.x-left)/w))
        old=state["span"];new=max(min(5000,duration),min(duration,old*(.75 if event.delta>0 else 1/.75)))
        state["left"]=clamp(state["left"]+(old-new)*fraction,new);state["span"]=new;draw()
    def hit(event):
        return next((group for x1,x2,y,group in reversed(state["marks"]) if x1<=event.x<=x2 and abs(event.y-y)<12),[])
    def motion(event):
        group=hit(event)
        canvas.delete("cursor")
        if event.x>=left:
            canvas.create_line(event.x,20,event.x,250,fill=theme.MUTED,dash=(2,4),tags="cursor")
        if group:info.set(detail(group[0])+ (f" +{len(group)-1}" if len(group)>1 else ""))
        else:
            w=max(1,canvas.winfo_width()-left-14)
            info.set(clock(state["left"]+max(0,event.x-left)*state["span"]/w))
    def press(event):state["drag"]=(event.x,state["left"])
    def drag(event):
        if state["drag"]:
            x,offset=state["drag"];w=max(1,canvas.winfo_width()-left-14)
            state["left"]=clamp(offset-(event.x-x)*state["span"]/w,state["span"]);draw()
    def release(event):
        if state["drag"] and abs(event.x-state["drag"][0])<4:
            group=hit(event)
            if group:
                ids=[e["id"] for e in group]
                chosen=ids[(ids.index(state["selected"])+1)%len(ids)] if state["selected"] in ids else ids[0]
                tree.selection_set(str(chosen));tree.see(str(chosen))
        state["drag"]=None
    def select(_):
        sel=tree.selection()
        if not sel:return
        e=next((e for e in state["visible"] if str(e["id"])==sel[0]),None)
        if not e:return
        state["selected"]=e["id"];t=e["timestamp_ms"]
        if not state["left"]<=t<=state["left"]+state["span"]:
            state["left"]=clamp(t-state["span"]/2,state["span"])
        info.set(detail(e));draw()
    for var in (query,lane,category,group_filter):var.trace_add("write",refresh)
    canvas.bind("<Configure>",draw);canvas.bind("<MouseWheel>",zoom);canvas.bind("<Motion>",motion)
    canvas.bind("<Leave>",lambda _:canvas.delete("cursor"));canvas.bind("<ButtonPress-1>",press)
    canvas.bind("<B1-Motion>",drag);canvas.bind("<ButtonRelease-1>",release)
    tree.bind("<<TreeviewSelect>>",select);refresh()
    return win
