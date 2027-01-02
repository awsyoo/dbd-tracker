"""Live read-only observation view, with local tester feedback."""
import json
import sqlite3
import tkinter as tk
from tkinter import ttk
from dbd_tracker import desktop_theme as theme
from dbd_tracker.timeline_view import LABELS,COLORS,clock,multiselect,visible_event,display_label,player_label,merge_chases,marked_label
from dbd_tracker.timeline_catalog import GROUPS,event_group,event_label
from dbd_tracker.timeline_icons import EventIcons

def update_event_rows(tree,previous,rows):
    """Keep existing native rows; fast HUD updates must not rebuild 500 widgets."""
    wanted={iid:(values,tags,image) for iid,values,tags,image in rows}
    obsolete=set(previous)-wanted.keys()
    if obsolete:tree.delete(*obsolete)
    current=[iid for iid in tree.get_children() if iid in wanted]
    for index,(iid,values,tags,image) in enumerate(rows):
        if iid not in previous:
            tree.insert("",index,iid=iid,values=values,tags=tags,image=image)
            current.insert(index,iid)
        else:
            if previous[iid]!=(values,tags,image):tree.item(iid,values=values,tags=tags,image=image)
            if current[index]!=iid:
                tree.move(iid,"",index)
                current.remove(iid);current.insert(index,iid)
    return wanted


LIVE_STATES={"free":("Здоров","Healthy"),"injured":("Ранен","Injured"),
    "downed":("При смерти","Dying"),"carried":("На плече","Carried"),
    "hooked":("На крюке","Hooked"),"escaped":("Сбежал","Escaped"),
    "dead":("Погиб","Dead"),"sacrificed":("Принесён в жертву","Sacrificed")}

def live_event_visible(event):
    # Initial observations describe an existing condition, not a transition.
    # Intervals are useful in saved chronology, but repeat point events here.
    kind=event["type"]
    action_start=kind in {a+"_start" for a in ("repair","self_heal","heal_other","bless_totem","cleanse_totem","killer_interaction","open_exit","invocation","open_chest")}
    return visible_event(event) and not kind.endswith("_interval") and (action_start or not event["payload"].get("initial")) and kind not in {"gap","resume","hook_stage","interrupted"}


def open_live_timeline(parent,controller,language,embedded=False,set_enabled=None,portraits=None,character_for_name=None,chase_gap=lambda:5,icon_directory=None):
    ru=language=="ru"
    L=lambda a,b:a if ru else b
    win=theme.page_window(parent,L("Журнал матча","Live match log"),(1040,620),(640,440),embedded)
    icons=EventIcons(win,icon_directory)
    body=ttk.Frame(win,padding=16);body.pack(fill="both",expand=True)
    header=ttk.Frame(body);header.pack(fill="x")
    ttk.Label(header,text=L("Журнал матча","Live match log"),style="Heading.TLabel").pack(side="left")
    current=tk.Label(header,bg=theme.BG,fg=theme.MUTED);current.pack(side="right")
    enabled=tk.BooleanVar(master=win,value=controller.enabled())
    if set_enabled:
        def change_enabled():
            set_enabled(enabled.get());restart()
        ttk.Checkbutton(header,text=L("Запись событий","Record events"),variable=enabled,command=change_enabled).pack(side="right",padx=10)
    elapsed=tk.StringVar(master=win,value="00:00")
    ttk.Label(header,textvariable=elapsed,style="Heading.TLabel").pack(side="left",padx=15)
    status=tk.StringVar(master=win);ttk.Label(body,textvariable=status,style="Muted.TLabel",wraplength=820).pack(anchor="w",pady=(6,8))
    slots=ttk.Frame(body,style="Card.TFrame",padding=12);slots.pack(fill="x")
    from PIL import Image,ImageTk
    from dbd_tracker.character_artwork import portrait_tile
    portrait=[];portrait_icons=[];portrait_keys=[None]*4
    for i in range(4):
        slots.columnconfigure(i,weight=1)
        cell=tk.Frame(slots,bg=theme.SURFACE);cell.grid(row=0,column=i,sticky="ew",padx=5)
        icon=tk.Label(cell,bg=theme.SURFACE);icon.pack(side="left",padx=(0,8));portrait_icons.append(icon)
        label=tk.Label(cell,bg=theme.SURFACE,fg=theme.MUTED,anchor="w",justify="left",wraplength=125)
        label.pack(side="left",fill="x",expand=True);portrait.append(label)
    info=tk.StringVar(master=win);ttk.Label(body,textvariable=info,style="Muted.TLabel",wraplength=820).pack(anchor="w",pady=(7,2))
    groups={k:v[not ru] for k,v in GROUPS.items()}
    filter_row=ttk.Frame(body);filter_row.pack(fill="x",pady=(0,7))
    group_combo,group_filter=multiselect(filter_row,groups,L("Группы","Groups"),lambda:filters_changed(),set(groups)-{"technical","unknown"},ru=ru)
    group_combo.pack(side="left")
    ttk.Button(filter_row,text=L("Сбросить фильтры","Reset filters"),style="Toolbar.TButton",command=lambda:group_combo.set_selection(set(groups)-{"technical","unknown"})).pack(side="left",padx=8)
    count=tk.StringVar(master=win);ttk.Label(filter_row,textvariable=count,style="Muted.TLabel").pack(side="right")
    table=ttk.Frame(body);table.pack(fill="both",expand=True)
    tree=ttk.Treeview(table,columns=("time","player","event"),show=("tree","headings"),selectmode="browse")
    tree.column("#0",width=38,minwidth=38,stretch=False)
    tree.heading("#0",text="")
    for key,title,width in (("time",L("Время","Time"),85),("player",L("Игрок","Player"),170),("event",L("Событие","Event"),320)):
        tree.heading(key,text=title);tree.column(key,width=width,stretch=key=="event")
    for name,color in COLORS.items():tree.tag_configure(name,foreground=color)
    bar=ttk.Scrollbar(table,orient="vertical",command=tree.yview);horizontal=ttk.Scrollbar(table,orient="horizontal",command=tree.xview)
    tree.configure(yscrollcommand=bar.set,xscrollcommand=horizontal.set)
    horizontal.pack(side="bottom",fill="x");bar.pack(side="right",fill="y");tree.pack(side="left",fill="both",expand=True)
    foot=ttk.Frame(body);foot.pack(fill="x",pady=(10,0))
    note=tk.StringVar(master=win);ttk.Entry(foot,textvariable=note).pack(side="left",fill="x",expand=True,padx=(0,6))
    detail=tk.StringVar(master=win,value=L("Выбери событие или запиши пропуск.","Select an event or report a missed event."))
    ttk.Label(body,textvariable=detail,style="Muted.TLabel",wraplength=820).pack(anchor="w",pady=(6,0))
    state={"key":None,"data":None,"snap":None,"timer":None,"rows":{},"feedback":None,"slot_display":[None]*4}
    verdicts={"correct":L("Верно","Correct"),"incorrect":L("Ошибка","Incorrect"),"missing":L("Пропуск","Missing")}
    labels={"disabled":L("Отключено","Disabled"),"busy":L("Пауза: обработка матча","Paused: processing match"),
        "unfocused":L("Ожидание активного окна DBD","Waiting for DBD foreground"),"phase_wait":L("Ожидание матча","Waiting for match"),"error":L("Ошибка распознавания","Recognition error"),
        "finished":L("Матч завершён","Match finished"),"interrupted":L("Запись прервана","Interrupted"),
        "intro":L("Запись начата: карта определена, ожидание HUD","Recording started: map detected, waiting for HUD"),
        "scanning":L("Поиск HUD","Looking for HUD"),"hud_paused":L("HUD скрыт: хронология продолжается","HUD hidden: timeline remains active"),"hud_missing":L("HUD не подтверждён","HUD not confirmed"),
        "confirming":L("Подтверждение начала матча","Confirming match start"),"recording":L("Запись идёт","Recording")}
    def label_event(e):
        text=display_label(e,state["data"] or {},ru,details=False)
        if e["duration_ms"] is not None:text+=f" · {clock(e['duration_ms'])}"
        return marked_label(e,text)
    def selected():
        sel=tree.selection()
        return next((e for e in (state["data"] or {}).get("events",[]) if sel and str(e["id"])==sel[0]),None)
    def mark(verdict):
        snap=state["snap"];data=state["data"];event=selected() if verdict!="missing" else None
        if not snap or not data or (verdict!="missing" and not event):return
        try:
            controller.store.add_feedback(snap["session_id"],snap["duration_ms"] if snap["duration_ms"] is not None else data["duration_ms"],verdict,note.get(),event["id"] if event else None)
            note.set("");state["key"]=None;detail.set(L("Замечание сохранено локально.","Feedback saved locally."))
        except (sqlite3.Error,ValueError) as exc:detail.set(str(exc))
    mark_buttons={}
    for verdict in ("correct","incorrect","missing"):
        b=ttk.Button(foot,text=verdicts[verdict],command=lambda v=verdict:mark(v),state="disabled")
        b.pack(side="left",padx=2);mark_buttons[verdict]=b
    def enable_feedback():
        available=bool(state["data"] and state["snap"] and state["snap"].get("session_id"))
        key=(available,bool(selected()) if available else False)
        if key==state["feedback"]:return
        state["feedback"]=key
        for verdict,b in mark_buttons.items():
            b.configure(state="normal" if available and (verdict=="missing" or key[1]) else "disabled")
    def copy():
        snap=controller.live_status();data=controller.store.live(snap.get("session_id")) or {}
        # No screenshots or network transmission; copy only on request.
        export={"status":snap.get("status"),"session":snap.get("session_id"),"error":snap.get("error"),
                "phase":snap.get("phase"),"objectives":snap.get("objectives"),"diagnostics":snap.get("diagnostic"),"performance":snap.get("performance"),"text_performance":snap.get("text_performance"),"text_error":snap.get("text_error"),"hud_fps":snap.get("hud_fps"),"capture_totals":snap.get("capture_totals"),"states":snap.get("states"),"scans":snap.get("scan_count"),**data}
        win.clipboard_clear();win.clipboard_append(json.dumps(export,ensure_ascii=False,indent=2,default=str))
        detail.set(L("Диагностика скопирована (может содержать ники).","Diagnostics copied (may contain names)."))
    ttk.Button(header,text=L("Копировать диагностику","Copy diagnostics"),command=copy).pack(side="right",padx=10)
    def selection(_):
        e=selected()
        if e:detail.set(f"{clock(e['timestamp_ms'])} · {label_event(e)}")
        enable_feedback()
    tree.bind("<<TreeviewSelect>>",selection)
    def refresh():
        state["timer"]=None
        if not win.winfo_exists():return
        try:
            snap=controller.live_status(diagnostics=False);state["snap"]=snap;obs=snap["observation"];mode=snap["status"]
            enabled.set(controller.enabled())
            elapsed.set(clock(snap.get("elapsed_ms") or snap.get("duration_ms") or 0).split(".")[0])
            current.configure(text=labels.get(mode,mode),fg=theme.OK if mode in ("recording","intro") else theme.MISSING_TEXT if mode=="error" else theme.UNCERTAIN_TEXT)
            status.set(L("Запись отключена.","Recording disabled.") if mode=="disabled" else L("HUD временно скрыт.","HUD temporarily hidden.") if mode=="hud_paused" else "")
            for i,widget in enumerate(portrait):
                stable=snap["states"][i]
                rawname=LIVE_STATES.get(stable,(L("Ожидание","Waiting"),L("Ожидание","Waiting")))[not ru]
                name=snap["names"].get(str(i)) or L(f"Выживший {i+1}",f"Survivor {i+1}")
                character=character_for_name(name) if character_for_name else None
                captured=snap.get("portrait_tiles",(None,)*4)[i]
                key=(character,name,getattr(portraits,"generation",None),captured)
                if portrait_keys[i]!=key:
                    tile=Image.frombytes("RGB",(40,42),captured) if captured else portrait_tile(portraits if character else None,"survivor",character or name,40,42)
                    photo=ImageTk.PhotoImage(tile,master=win)
                    portrait_icons[i].configure(image=photo);portrait_icons[i].photo=photo;portrait_keys[i]=key
                stale=snap.get("state_unknown",(False,)*4)[i]
                if stale:rawname=L("Последний: ","Last: ")+rawname
                display=(f"{name}\n{rawname}",theme.MUTED if stale else theme.OK if stable=="free" else COLORS.get(stable,theme.MUTED))
                if state["slot_display"][i]!=display:
                    widget.configure(text=display[0],fg=display[1]);state["slot_display"][i]=display
            objective=snap.get("objectives") or {}
            gen=snap["generators"]
            items=[L("Осталось генераторов: ","Generators remaining: ")+str(gen if gen is not None else L("не определено","unknown"))]
            if objective.get("exit_ready"):items.append(L("Выходы доступны","Exits available"))
            if objective.get("hatch_open"):items.append(L("Люк открыт","Hatch open"))
            if objective.get("collapse"):items.append(L("Коллапс","Endgame collapse"))
            info.set(" · ".join(items))
            key=(snap["session_id"],snap["revision"],chase_gap())
            if key!=state["key"]:
                data=controller.store.live(snap["session_id"]);state["data"]=data;state["key"]=key
                sel=tree.selection();y=tree.yview()[0];rows=[]
                view_events=merge_chases(data["events"],chase_gap()) if data else []
                if data:
                    for e in view_events:
                        kind=event_group(e)
                        if not live_event_visible(e) or kind not in group_filter:continue
                        slot=e["participant_id"];player=player_label(data,slot,ru) if slot is not None else L("Мои действия","My actions") if e["type"]=="score" else L("Матч","Match")
                        rows.append((str(e["id"]),(clock(e["timestamp_ms"]),player,label_event(e)),(e["type"],),icons.photo(e)))
                state["rows"]=update_event_rows(tree,state["rows"],rows)
                if sel and tree.exists(sel[0]) and tree.selection()!=sel:tree.selection_set(sel[0])
                tree.yview_moveto(y)
                total=sum(live_event_visible(e) for e in view_events) if data else 0
                n=len(tree.get_children())
                count.set(L(f"Событий: {n} из {total}",f"Events: {n} of {total}"))
                if not n:detail.set(L("Нет событий по выбранным фильтрам.","No events match the selected filters."))
                elif not tree.selection():detail.set(L("Выбери событие или запиши пропуск.","Select an event or report a missed event."))
            enable_feedback()
        except (sqlite3.Error,ValueError) as exc:status.set(str(exc))
        finally:
            if win.winfo_exists() and win.winfo_ismapped() and controller.enabled():state["timer"]=win.after(250,refresh)
    def stop_refresh(event=None):
        if event is not None and event.widget is not win:return
        if state["timer"] is not None:
            try:win.after_cancel(state["timer"])
            except tk.TclError:pass
            state["timer"]=None
    def restart(event=None):
        if event is not None and event.widget is not win:return
        stop_refresh()
        if win.winfo_exists():refresh()
    def filters_changed():
        state["key"]=None;restart()
    win.refresh_live=restart
    win.bind("<Map>",restart,add="+")
    win.bind("<Unmap>",stop_refresh,add="+")
    win.bind("<Destroy>",stop_refresh,add="+")
    refresh();return win
