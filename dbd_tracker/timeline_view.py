"""Compact interactive timeline, using the existing desktop theme."""
import tkinter as tk
from tkinter import ttk
from dbd_tracker import desktop_theme as theme
from dbd_tracker.ui_controls import CheckboxDropdown,search_field
from dbd_tracker.timeline_catalog import GROUPS,event_group,event_label,notification_details

LABELS={
 "repair_interval":("Ремонт генератора","Repairing generator"),"self_heal_interval":("Самолечение","Self-healing"),"heal_other_interval":("Лечение другого","Healing teammate"),
 "hook_stage":("Стадия крюка","Hook stage"),"hatch_open":("Люк открыт","Hatch open"),"hatch_closed":("Люк закрыт","Hatch closed"),
 "repair_start":("Начал ремонт","Repair started"),"repair_end":("Закончил ремонт","Repair ended"),
 "self_heal_start":("Начал самолечение / подлатывание","Self-healing / mending started"),"self_heal_end":("Закончил самолечение / подлатывание","Self-healing / mending ended"),
 "heal_other_start":("Начал лечить / подлатывать другого","Healing / mending teammate started"),"heal_other_end":("Закончил лечить / подлатывать другого","Healing / mending teammate ended"),
 "deep_wound":("Глубокая рана","Deep wound"),"deep_wound_end":("Подлатался","Mended"),
 "chase_start":("Начало погони","Chase started"),"chase_end":("Конец погони","Chase ended"),"chase_interval":("Погоня","Chase"),
 "exit_ready":("Выходы доступны","Exit gates powered"),"gate_open":("Начало коллапса","Endgame collapse started"),
 "bot_present":("Обнаружена плашка BOT","BOT badge detected"),
 "injured":("Получил ранение","Injured"),"injured_interval":("Ранен","Injured"),"healed":("Излечился","Healed"),
 "escaped":("Сбежал","Escaped"),"sacrificed":("Жертвоприношение","Sacrificed"),"generators_complete":("Все генераторы починены","All generators completed"),
 "start":("Начало наблюдения","Observation started"),"end":("Итоговый экран","End screen"),
 "interrupted":("Конец наблюдения","Observation ended"),"gap":("Потеря HUD","HUD unavailable"),
 "resume":("Возобновление","Resumed"),"hooked":("Повешение выжившего","Survivor hooked"),"unhook":("Снятие с крюка","Unhooked"),
 "downed":("Падение","Downed"),"carried":("Переноска","Carried"),"dead":("Смерть","Death"),
 "free":("Обычный портрет","Portrait visible"),"recovered":("Поднятие с земли","Recovered"),
 "released":("Освобождение","Released"),"dropped":("Опущен на землю","Dropped"),"generator":("Генератор","Generator"),"score":("Очки","Score"),
 "hooked_interval":("На крюке","On hook"),"downed_interval":("На земле","Dying"),
 "carried_interval":("Переноска","Carried"),
}
for key,ru,eng in [
    ("bless_totem","Благословение тотема","Blessing totem"),
    ("cleanse_totem","Очищение тотема","Cleansing totem"),
    ("killer_interaction","Взаимодействие со способностью убийцы","Killer power interaction"),
    ("open_exit","Открытие ворот","Opening exit gate"),
    ("invocation","Ритуал","Invocation"),
    ("open_chest","Открытие сундука","Unlocking chest"),
    ("mend_self","Подлатывание","Mending"),
]:
    LABELS[key+"_start"]=(ru+" · начало",eng+" started")
    LABELS[key+"_end"]=(ru+" · окончание",eng+" ended")
    LABELS[key+"_interval"]=(ru,eng)

COLORS={"repair_interval":theme.OK,"self_heal_interval":theme.OK,"heal_other_interval":theme.OK,"hook_stage":"#A886DB","hatch_open":theme.OK,"hatch_closed":theme.KILLER,"repair_start":theme.OK,"self_heal_start":theme.OK,"heal_other_start":theme.OK,"deep_wound":"#D9A34B","deep_wound_end":theme.OK,"chase_start":"#D9A34B","chase_end":theme.OK,"chase_interval":"#D9A34B","exit_ready":theme.OK,"gate_open":theme.KILLER,"injured":theme.UNCERTAIN_TEXT,"injured_interval":theme.UNCERTAIN_TEXT,"healed":theme.OK,"escaped":theme.OK,"sacrificed":theme.KILLER,"generators_complete":theme.OK,"hooked":"#A886DB","hooked_interval":"#A886DB","unhook":theme.OK,
        "generator":theme.OK,"downed":theme.KILLER,"downed_interval":theme.KILLER,
        "dead":"#E16A70","carried":"#D9A34B","carried_interval":"#D9A34B","score":"#E3BC78",
        "gap":"#E3BC78","recovered":theme.OK,"released":theme.OK,"dropped":theme.KILLER}

KEY_MARKERS={"injured":("✦","#F4B15D"),"hooked":("↪","#C9A4FF"),
             "generator":("⚙","#76D9BD"),"generators_complete":("⚙","#76D9BD"),
             "sacrificed":("×","#FF8994")}
COLORS.update({k:v[1] for k,v in KEY_MARKERS.items()})

def marked_label(event,label):
    marker=KEY_MARKERS.get(event["type"])
    return f"{marker[0]}  {label}" if marker else label

def clock(ms):
    seconds=max(0,int(ms))//1000
    return f"{seconds//60:02}:{seconds%60:02}.{max(0,int(ms))%1000//100}"

# Internal diagnostics are retained, but the visual timeline contains actions.
def visible_event(event):
    from dbd_tracker.timeline_catalog import ignored_event
    return event["type"] not in {"injured_interval","bot_present"} and not ignored_event(event)

def player_label(data,slot,ru):
    if slot is None:return ""
    p=data.get("participants",{}).get(str(slot),{})
    return p.get("nickname") or p.get("character") or data.get("names",{}).get(str(slot)) or (f"Выживший {slot+1}" if ru else f"Survivor {slot+1}")

def display_label(e,data,ru,details=True):
    label=event_label(e,ru) or LABELS.get(e["type"],(e["type"],e["type"]))[not ru]
    if e["type"]=="hook_stage":label+=f" {e['payload'].get('stage','?')}"
    if e["type"]=="generator":
        n=e["payload"].get("count",1);remaining=e["payload"].get("remaining","?")
        label=(f"Починено генераторов: {n} · осталось {remaining}" if ru else f"Generators completed: {n} · {remaining} left")
    if details and e.get("participant_id") is not None:label+=f" ({player_label(data,e['participant_id'],ru)})"
    return label

def normalize_chase_gap(value):
    try:return max(0,min(30,float(value))) if float(value)==float(value) else 5.
    except (ValueError,TypeError,OverflowError):return 5.

def merge_chases(events,gap_seconds=5):
    """Presentation only: preserve raw observations and measured statistics."""
    gap=normalize_chase_gap(gap_seconds)*1000
    if not gap:return list(events)
    ordered=sorted(events,key=lambda e:(e["timestamp_ms"],e["id"]))
    merged={};hidden=set();boundaries={};spans=[]
    intervals={}
    barriers={"downed","carried","hooked","dead","sacrificed","escaped"}
    for e in ordered:
        slot=e.get("participant_id");kind=e["type"];at=e["timestamp_ms"]
        if kind in barriers:boundaries.pop(slot,None);intervals.pop(slot,None)
        elif kind=="chase_interval" and e["duration_ms"] is not None:
            old=intervals.get(slot)
            if old and at-(old["timestamp_ms"]+old["duration_ms"])<gap:
                old_end=old["timestamp_ms"]+old["duration_ms"]
                hidden.add(e["id"])
                boundaries[(slot,old_end,"chase_end")]=True
                boundaries[(slot,at,"chase_start")]=True
                spans.append((slot,old_end,at))
                old={**old,"duration_ms":max(old_end,at+e["duration_ms"])-old["timestamp_ms"],
                     "payload":{**old["payload"],"complete":bool(old["payload"].get("complete") and e["payload"].get("complete")),"merged":True}}
                merged[old["id"]]=old;intervals[slot]=old
            else:intervals[slot]=e
        elif kind=="chase_start":
            # A new ongoing chase can already remove an intermediate end
            # in the live journal, before its interval has been completed.
            old=intervals.get(slot)
            if old:
                old_end=old["timestamp_ms"]+old["duration_ms"]
                if at-old_end<gap:
                    boundaries[(slot,old_end,"chase_end")]=True
                    boundaries[(slot,at,"chase_start")]=True
    return [merged.get(e["id"],e) for e in events if e["id"] not in hidden and
            not boundaries.get((e.get("participant_id"),e["timestamp_ms"],e["type"])) and not (e["type"] in ("chase_start","chase_end") and any(e.get("participant_id")==s and lo<=e["timestamp_ms"]<=hi for s,lo,hi in spans))]


def multiselect(parent,items,caption,on_change,initial=None,ru=True):
    """Shared checkbox panel; preserve the selected set used by existing filters."""
    button=CheckboxDropdown(parent,items,caption,on_change,initial,ru)
    return button,button.selected

def open_timeline(parent,match_id,data,language,embedded=False,on_back=None,back_label=None,chase_gap=5):
    ru=language=="ru";L=lambda a,b:a if ru else b
    win=theme.page_window(parent,L("Хронология матча","Match timeline")+f" #{match_id}",(1160,760),(730,480),embedded)
    panel=ttk.Frame(win,padding=18);panel.pack(fill="both",expand=True)
    header=ttk.Frame(panel);header.pack(fill="x")
    if on_back:ttk.Button(header,text=back_label or L("← История","← History"),command=on_back).pack(side="left",padx=(0,12))
    ttk.Label(header,text=L("Хронология","Timeline")+f" · #{match_id}",style="Heading.TLabel").pack(side="left")
    if not data:
        ttk.Label(panel,text=L("Для этого матча хронология не записана.","No timeline was recorded for this match."),style="Muted.TLabel").pack(anchor="w",pady=12)
        return win
    duration=max(data["duration_ms"],1000);events=[e for e in merge_chases(data["events"],chase_gap) if visible_event(e)]
    from dbd_tracker.timeline import metrics
    summary=metrics(data)
    ttk.Label(panel,text=f"{clock(duration)}  ·  {len(events)} "+L("событий","events")+f"  ·  {summary['generators_observed']} "+L("генераторов зафиксировано","generators observed")+("  ·  "+L("Неполная запись","Partial recording") if data["partial"] else ""),style="Muted.TLabel").pack(anchor="w",pady=(5,12))
    search_row=ttk.Frame(panel);search_row.pack(fill="x",pady=(0,6))
    ttk.Label(search_row,text=L("Поиск событий","Find events"),style="Muted.TLabel").pack(side="left",padx=(0,8))
    query=tk.StringVar(master=win);search,_=search_field(search_row,query,L("Очистить","Clear"),25)
    search.pack(side="left",fill="x",expand=True)
    ttk.Button(search_row,text=L("Сбросить фильтры","Reset filters"),command=lambda:reset_filters(),style="Toolbar.TButton").pack(side="right",padx=(8,0))
    controls=ttk.Frame(panel);controls.pack(fill="x")
    count=tk.StringVar(master=win)
    ttk.Label(panel,textvariable=count,style="Muted.TLabel").pack(anchor="w",pady=(5,0))

    lanes={0:L("Матч","Match"),**{i+1:player_label(data,i,ru) for i in range(4)},5:L("Мои действия","My actions")}
    groups={k:v[not ru] for k,v in GROUPS.items()}
    # Basic gameplay shown initially. Diagnostic notices and unknown OCR labels
    # are deliberately opt-in, retaining all events in the database.
    lane_button,lane_filter=multiselect(controls,lanes,L("Дорожки","Lanes"),lambda:refresh(),ru=ru);lane_button.pack(side="left",padx=6)
    group_button,group_filter=multiselect(controls,groups,L("Группы","Groups"),lambda:refresh(),set(groups)-{"technical","unknown"},ru=ru);group_button.pack(side="left")
    def event_key(e):
        return "notification:"+str(notification_details(e["payload"].get("event","")).get("semantic") or e["payload"].get("event","")) if e["type"]=="score" else e["type"]
    types={event_key(e):event_label(e,ru) or LABELS.get(e["type"],(e["type"],e["type"]))[not ru] for e in events}
    types=dict(sorted(types.items(),key=lambda item:item[1].casefold()))
    event_button,event_filter=multiselect(controls,types,L("События","Events"),lambda:refresh(),ru=ru);event_button.pack(side="left",padx=6)
    ttk.Button(controls,text=L("Весь матч","Fit match"),command=lambda:reset()).pack(side="right")
    fit_button=ttk.Button(controls,text=L("К событию","Fit selection"),command=lambda:fit_selected(),state="disabled");fit_button.pack(side="right",padx=6)
    canvas=tk.Canvas(panel,height=308,bg=theme.SURFACE,highlightthickness=1,highlightbackground=theme.BORDER)
    canvas.pack(fill="x",pady=(12,4))
    info=tk.StringVar(master=win,value=L("Выбери событие · колесо: масштаб · перетаскивание: перемещение","Select an event · wheel: zoom · drag: pan"))
    ttk.Label(panel,textvariable=info,style="Muted.TLabel",wraplength=920).pack(anchor="w",pady=(4,8))
    table=ttk.Frame(panel);table.pack(fill="both",expand=True)
    tree=ttk.Treeview(table,columns=("time","lane","group","event","duration"),show="headings",selectmode="browse")
    for key,label,width in [("time",L("Время","Time"),80),("lane",L("Игрок","Player"),130),("group",L("Группа","Group"),145),("event",L("Событие","Event"),260),("duration",L("Длительность","Duration"),95)]:
        tree.heading(key,text=label);tree.column(key,width=width,minwidth=55,stretch=key=="event")
    for name,color in COLORS.items():tree.tag_configure(name,foreground=color)
    bar=ttk.Scrollbar(table,orient="vertical",command=tree.yview)
    horizontal=ttk.Scrollbar(table,orient="horizontal",command=tree.xview)
    tree.configure(yscrollcommand=bar.set,xscrollcommand=horizontal.set)
    horizontal.pack(side="bottom",fill="x");bar.pack(side="right",fill="y");tree.pack(side="left",fill="both",expand=True)
    state={"left":0.,"span":float(duration),"selected":None,"drag":None,"visible":[],"marks":[]};left=150
    def lane_index(e):
        return e["participant_id"]+1 if e["participant_id"] is not None else 5 if e.get("category")=="score" or e["type"]=="score" else 0
    def label(e):return display_label(e,data,ru)
    def detail(e):
        p=e["payload"]
        note=(L("пропущена промежуточная фаза","intermediate state not observed") if p.get("missing_intermediate") else
              L("подтверждено последовательностью","confirmed by sequence") if p.get("sequence_confirmed") else
              L("приблизительное время перехода","approximate transition time") if p.get("approximate") else "")
        return f"{clock(e['timestamp_ms'])}  ·  {label(e)}"+(f"  ·  {clock(e['duration_ms'])}" if e["duration_ms"] is not None else "")+("  ·  "+L("неполный интервал","incomplete interval") if p.get("complete") is False else "")+("  ·  "+note if note else "")
    def filtered():
        q=query.get().strip().casefold()
        return [e for e in events if lane_index(e) in lane_filter and event_group(e) in group_filter and event_key(e) in event_filter and (not q or q in label(e).casefold())]
    def selected():return next((e for e in state["visible"] if e["id"]==state["selected"]),None)
    def draw(*_):
        canvas.delete("all");state["marks"]=[]
        w=max(30,canvas.winfo_width()-left-15);span=state["span"];offset=state["left"]
        def pos(t):return left+(t-offset)*w/span
        active=[i for i in lanes if i in lane_filter]
        row_h=43;plot_top=40;plot_bottom=plot_top+row_h*max(1,len(active))
        canvas.configure(height=plot_bottom+9)
        ys={i:plot_top+row_h*j+row_h/2 for j,i in enumerate(active)}
        for i,y in ys.items():
            if active.index(i)%2==0:canvas.create_rectangle(0,y-row_h/2,left+w,y+row_h/2,fill=theme.BG,outline="")
            canvas.create_text(10,y,text=lanes[i][:23],anchor="w",fill=theme.TEXT,font=("Segoe UI",10))
            canvas.create_line(left,y+row_h/2,left+w,y+row_h/2,fill=theme.BORDER)
        for i in range(7):
            x=left+i*w/6;canvas.create_text(x,14,text=clock(offset+span*i/6),fill=theme.MUTED,font=("Segoe UI",9))
            canvas.create_line(x,29,x,plot_bottom,fill=theme.BORDER,dash=(2,4))
        buckets={}
        for e in state["visible"]:
            t=e["timestamp_ms"];end=t+(e["duration_ms"] or 0)
            if t>offset+span or end<offset:continue
            x=max(left,pos(t));y=ys[lane_index(e)];color=COLORS.get(e["type"],"#9AA8BD")
            if e["duration_ms"] is not None:
                x2=min(left+w,pos(end))
                if x2<x:continue
                canvas.create_rectangle(x,y-8,max(x+3,x2),y+8,fill=color,outline="",stipple="gray50" if e["payload"].get("complete") is False else "")
                if x2-x>88:canvas.create_text((x+x2)/2,y,text=LABELS.get(e["type"],(e["type"],e["type"]))[not ru],fill=theme.BG,font=("Segoe UI",8,"bold"))
                state["marks"].append((x,max(x+3,x2),y,[e]))
            else:buckets.setdefault((lane_index(e),round(x/15)),[]).append(e)
        for (i,_),bucket in buckets.items():
            x=max(left,pos(bucket[0]["timestamp_ms"]));y=ys[i];color=COLORS.get(bucket[0]["type"],"#9AA8BD")
            important=next((e for e in bucket if e["type"] in KEY_MARKERS),None)
            if important:
                glyph,color=KEY_MARKERS[important["type"]]
                canvas.create_oval(x-11,y-11,x+11,y+11,fill=color,outline=theme.SURFACE,width=2)
                canvas.create_text(x,y,text=glyph,fill="#151519",font=("Segoe UI Symbol",13,"bold"))
            else:canvas.create_polygon(x,y-7,x+7,y,x,y+7,x-7,y,fill=color,outline=theme.SURFACE,width=1)
            if len(bucket)>1:canvas.create_text(x,y-13,text=str(len(bucket)),fill=theme.TEXT,font=("Segoe UI",8))
            state["marks"].append((x-10,x+10,y,bucket))
        # Draw selection last, at its exact timestamp even inside a cluster.
        e=selected()
        if e and e["timestamp_ms"]<=offset+span and e["timestamp_ms"]+(e["duration_ms"] or 0)>=offset:
            x=max(left,pos(e["timestamp_ms"]));y=ys[lane_index(e)]
            canvas.create_line(x,28,x,plot_bottom,fill="#F5E3A5",width=2)
            if e["duration_ms"] is not None:
                end=min(left+w,pos(e["timestamp_ms"]+e["duration_ms"]))
                canvas.create_rectangle(x-2,y-12,max(x+6,end+2),y+12,outline="#FFF4CA",width=3)
            else:
                canvas.create_oval(x-12,y-12,x+12,y+12,outline="#FFF4CA",width=3)
                if e["type"] in KEY_MARKERS:
                    glyph,color=KEY_MARKERS[e["type"]]
                    canvas.create_oval(x-10,y-10,x+10,y+10,fill=color,outline=theme.BG,width=1)
                    canvas.create_text(x,y,text=glyph,fill="#151519",font=("Segoe UI Symbol",13,"bold"))
                else:canvas.create_polygon(x,y-7,x+7,y,x,y+7,x-7,y,fill="#FFF4CA",outline=theme.BG,width=1)
            tx=min(left+w-24,max(left+24,x))
            canvas.create_rectangle(tx-31,22,tx+31,38,fill="#FFF4CA",outline="")
            canvas.create_text(tx,30,text=clock(e["timestamp_ms"]),fill="#191919",font=("Segoe UI",8,"bold"))
    def refresh(*_):
        state["visible"]=filtered();tree.delete(*tree.get_children())
        n=len(state["visible"])
        count.set(L(f"Событий: {n} из {len(events)}",f"Events: {n} of {len(events)}")+
                  (L(" · Нет событий по фильтрам"," · No matching events") if not n else ""))
        for e in state["visible"]:
            tree.insert("","end",iid=str(e["id"]),values=(clock(e["timestamp_ms"]),lanes[lane_index(e)],groups[event_group(e)],marked_label(e,label(e)),clock(e["duration_ms"]) if e["duration_ms"] is not None else ""),tags=(e["type"],))
        if selected():tree.selection_set(str(state["selected"]))
        else:state["selected"]=None;info.set(L("Выбери событие","Select an event"))
        fit_button.configure(state="normal" if selected() else "disabled")
        draw()
    def reset_filters():
        lane_button.set_selection(lanes,notify=False)
        group_button.set_selection(set(groups)-{"technical","unknown"},notify=False)
        event_button.set_selection(types,notify=False)
        query.set("")
    def reset():state.update(left=0.,span=float(duration));draw()
    def clamp(offset,span):return max(0,min(offset,max(0,duration-span)))
    def fit_selected():
        e=selected()
        if not e:return
        span=min(duration,max(5000,(e["duration_ms"] or 0)*1.5))
        state.update(span=float(span),left=clamp(e["timestamp_ms"]+(e["duration_ms"] or 0)/2-span/2,span));draw()
    def zoom(event):
        w=max(1,canvas.winfo_width()-left-15);fraction=max(0,min(1,(event.x-left)/w));old=state["span"]
        new=max(min(5000,duration),min(duration,old*(.72 if event.delta>0 else 1/.72)))
        state.update(left=clamp(state["left"]+(old-new)*fraction,new),span=new);draw()
    def hit(event):return next((group for x1,x2,y,group in reversed(state["marks"]) if x1<=event.x<=x2 and abs(event.y-y)<13),[])
    def motion(event):
        canvas.delete("cursor")
        if event.x>=left:canvas.create_line(event.x,39,event.x,canvas.winfo_height()-9,fill=theme.MUTED,dash=(2,4),tags="cursor")
    def press(event):state["drag"]=(event.x,state["left"])
    def drag(event):
        if state["drag"]:
            x,offset=state["drag"];w=max(1,canvas.winfo_width()-left-15)
            state["left"]=clamp(offset-(event.x-x)*state["span"]/w,state["span"]);draw()
    def release(event):
        if state["drag"] and abs(event.x-state["drag"][0])<4:
            group=hit(event)
            if group:
                ids=[e["id"] for e in group];chosen=ids[(ids.index(state["selected"])+1)%len(ids)] if state["selected"] in ids else ids[0]
                tree.selection_set(str(chosen));tree.see(str(chosen))
        state["drag"]=None
    def select(_):
        sel=tree.selection()
        if not sel:
            fit_button.configure(state="disabled");return
        fit_button.configure(state="normal")
        state["selected"]=int(sel[0]);e=selected()
        if not e:return
        t=e["timestamp_ms"]
        if not state["left"]<=t<=state["left"]+state["span"]:state["left"]=clamp(t-state["span"]/2,state["span"])
        info.set(detail(e));draw()
    query.trace_add("write",refresh);canvas.bind("<Configure>",draw);canvas.bind("<MouseWheel>",zoom);canvas.bind("<Motion>",motion)
    canvas.bind("<Leave>",lambda _:canvas.delete("cursor"));canvas.bind("<ButtonPress-1>",press);canvas.bind("<B1-Motion>",drag);canvas.bind("<ButtonRelease-1>",release)
    tree.bind("<<TreeviewSelect>>",select);tree.bind("<Key-f>",lambda _:fit_selected());refresh()
    return win
