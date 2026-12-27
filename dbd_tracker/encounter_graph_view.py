"""Bounded, interactive local encounter graph embedded in the desktop workspace."""
import math
import queue
import threading
import tkinter as tk
from tkinter import ttk

from dbd_tracker import desktop_theme as theme
from dbd_tracker.ui_controls import search_field
from dbd_tracker.encounter_graph import GraphIndex, Viewport, bounded_view, edge_width, layout_graph, pair, period_bounds

PAGE=60


def open_graph(parent,fetch,language,format_date,open_player,open_history):
    L=lambda ru,en:ru if language=="ru" else en
    win=ttk.Frame(parent,padding=16)
    title=ttk.Frame(win);title.pack(fill="x")
    ttk.Label(title,text=L("Граф знакомств","Encounter graph"),style="Heading.TLabel").pack(side="left")
    counts=tk.StringVar(master=win)
    ttk.Label(title,textvariable=counts,style="Muted.TLabel").pack(side="right")
    ttk.Label(win,text=L("Связь означает совместное участие в матче, а не знакомство, дружбу или постоянную команду. Ники не являются ID аккаунтов.",
                          "An edge means a shared match, not friendship, acquaintance or a regular team. Nicknames are not account IDs."),style="Muted.TLabel",wraplength=850).pack(anchor="w",pady=(4,10))

    filters=ttk.Frame(win);filters.pack(fill="x")
    query=tk.StringVar(master=win)
    ttk.Label(filters,text=L("Игрок","Player")).pack(side="left",padx=(0,5))
    search_box,search=search_field(filters,query,L("Очистить","Clear"),22);search_box.pack(side="left",fill="x",expand=True,padx=(0,12))
    presets={"all":L("Всё время","All time"),"7":L("7 дней","7 days"),"30":L("30 дней","30 days"),"90":L("90 дней","90 days"),"custom":L("Свой период","Custom range")}
    period=tk.StringVar(master=win,value=presets["all"])
    ttk.Label(filters,text=L("Период","Period")).pack(side="left",padx=(0,5))
    period_box=ttk.Combobox(filters,textvariable=period,values=list(presets.values()),state="readonly",width=14);period_box.pack(side="left",padx=(0,10))
    minimum=tk.StringVar(master=win,value="1")
    ttk.Label(filters,text=L("Мин. встреч","Min. matches")).pack(side="left",padx=(0,5))
    min_box=ttk.Spinbox(filters,from_=1,to=100000,increment=1,textvariable=minimum,width=5);min_box.pack(side="left")
    dates=ttk.Frame(win)
    start=tk.StringVar(master=win);end=tk.StringVar(master=win)
    ttk.Label(dates,text=L("С (дд.мм.гггг)","From (dd.mm.yyyy)")).pack(side="left")
    ttk.Entry(dates,textvariable=start,width=13).pack(side="left",padx=6)
    ttk.Label(dates,text=L("По","To")).pack(side="left")
    ttk.Entry(dates,textvariable=end,width=13).pack(side="left",padx=6)
    apply=ttk.Button(dates,text=L("Применить","Apply"),command=lambda:request());apply.pack(side="left",padx=6)

    tools=ttk.Frame(win);tools.pack(fill="x",pady=(10,8))
    ttk.Button(tools,text=L("Весь граф","Overview"),command=lambda:overview()).pack(side="left")
    focus_btn=ttk.Button(tools,text=L("Окружение игрока","Player neighborhood"),command=lambda:neighborhood());focus_btn.pack(side="left",padx=5)
    ttk.Button(tools,text=L("Вписать","Fit"),command=lambda:fit()).pack(side="left")
    ttk.Button(tools,text="−",width=3,command=lambda:zoom_center(1/1.22)).pack(side="right")
    ttk.Button(tools,text="+",width=3,command=lambda:zoom_center(1.22)).pack(side="right",padx=5)
    zoom_text=tk.StringVar(master=win,value="100%")
    ttk.Label(tools,textvariable=zoom_text,style="Muted.TLabel").pack(side="right",padx=5)

    footer=ttk.Frame(win);footer.pack(side="bottom",fill="x",pady=(7,0))
    notice=tk.StringVar(master=win,value=L("Загрузка истории…","Loading history…"))
    ttk.Label(footer,textvariable=notice,style="Muted.TLabel",wraplength=850).pack(anchor="w")
    body=ttk.Frame(win);body.pack(fill="both",expand=True)
    body.columnconfigure(0,weight=1);body.columnconfigure(1,weight=0,minsize=245);body.rowconfigure(0,weight=1)
    canvas=tk.Canvas(body,bg=theme.SURFACE,highlightthickness=1,highlightbackground=theme.BORDER,width=420,height=300,takefocus=True)
    canvas.grid(row=0,column=0,sticky="nsew",padx=(0,10))
    inspector=ttk.Frame(body,width=266,padding=(0,0,0,0));inspector.grid(row=0,column=1,sticky="nsew");inspector.pack_propagate(False)
    label=tk.StringVar(master=win);sub=tk.StringVar(master=win)
    ttk.Label(inspector,textvariable=label,style="Section.TLabel",wraplength=252).pack(anchor="w")
    ttk.Label(inspector,textvariable=sub,style="Muted.TLabel",wraplength=252).pack(anchor="w",pady=(4,6))
    actions=ttk.Frame(inspector);actions.pack(side="bottom",fill="x",pady=(6,0))
    primary=ttk.Button(actions,style="Accent.TButton",command=lambda:primary_action());primary.pack(fill="x",pady=(0,4))
    secondary=ttk.Button(actions,command=lambda:secondary_action());secondary.pack(fill="x",pady=(0,4))
    back=ttk.Button(actions,text=L("← К списку игроков","← Player list"),command=lambda:back_action());back.pack(fill="x")
    pages=ttk.Frame(inspector);pages.pack(side="bottom",fill="x",pady=(5,0))
    page_label=tk.StringVar(master=win)
    ttk.Label(pages,textvariable=page_label,style="Muted.TLabel").pack(side="left")
    next_btn=ttk.Button(pages,text="›",width=3,command=lambda:page_turn(1));next_btn.pack(side="right")
    prev_btn=ttk.Button(pages,text="‹",width=3,command=lambda:page_turn(-1));prev_btn.pack(side="right",padx=4)
    listing=ttk.Frame(inspector);listing.pack(fill="both",expand=True)
    tree=ttk.Treeview(listing,columns=("name","count"),show="headings",selectmode="browse",height=5)
    tree.column("name",width=164,minwidth=85,anchor="w",stretch=True)
    tree.column("count",width=65,minwidth=55,anchor="center",stretch=False)
    scrollbar=ttk.Scrollbar(listing,orient="vertical",command=tree.yview);tree.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right",fill="y");tree.pack(fill="both",expand=True)
    view=Viewport()
    state=dict(graph=None,visible=None,positions={},focus=None,node=None,edge=None,mode="players",page=0,rows=[],
               items={},drag=None,redraw=None,filter_after=None,poll=None,version=0,revision=0,pending_focus=None,
               loading=False,disposed=False,search_after=None,fit_after=None)
    tasks=queue.Queue(maxsize=1);results=queue.Queue();stopped=threading.Event()

    def worker():
        index=None;revision=-1
        while not stopped.is_set():
            try:job=tasks.get(timeout=.2)
            except queue.Empty:continue
            if job is None:return
            token,rev,bounds,limit=job
            try:
                if revision!=rev or index is None:
                    entries,matches=fetch();index=GraphIndex(entries,matches);revision=rev
                results.put((token,index.filter(*bounds,minimum=limit),None))
            except Exception as exc:results.put((token,None,str(exc)))

    threading.Thread(target=worker,daemon=True,name="dbd-encounter-graph").start()

    def request(refresh=False):
        if refresh:state["revision"]+=1
        if state["filter_after"] is not None:
            win.after_cancel(state["filter_after"]);state["filter_after"]=None
        try:
            key=next(k for k,v in presets.items() if period.get()==v)
            bounds=period_bounds(key,start=start.get(),end=end.get())
            limit=int(minimum.get())
            if not 1<=limit<=100000:raise ValueError()
        except (ValueError,StopIteration):
            notice.set(L("Проверь даты и минимальное число встреч (1–100000).","Check dates and minimum matches (1–100000)."));return
        state["version"]+=1;state["loading"]=True
        notice.set(L("Обновление графа…","Updating graph…"))
        job=(state["version"],state["revision"],bounds,limit)
        try:tasks.get_nowait()
        except queue.Empty:pass
        tasks.put_nowait(job)
        if state["poll"] is None:state["poll"]=win.after(25,poll)

    def poll():
        state["poll"]=None
        while True:
            try:token,graph,error=results.get_nowait()
            except queue.Empty:break
            if token!=state["version"]:continue
            state["loading"]=False
            if error:
                notice.set(L("Не удалось построить граф: ","Could not build graph: ")+error);continue
            state["graph"]=graph
            pending=state["pending_focus"];state["pending_focus"]=None
            if pending in graph.players:
                state.update(node=pending,focus=pending,edge=None,mode="node",page=0)
            elif state["node"] not in graph.players:
                state.update(node=None,focus=None,edge=None,mode="players",page=0)
            if state["edge"] not in graph.edges:
                state["edge"]=None
                if state["mode"]=="edge":state["mode"]="node" if state["node"] else "players"
            if state["focus"] not in graph.players:state["focus"]=None
            rebuild();render_inspector()
            if pending is not None and pending not in graph.players:
                notice.set(L("Игрок больше не найден в истории.","Player no longer found in history."))
        if state["loading"]:state["poll"]=win.after(40,poll)

    def period_changed(_=None):
        if period.get()==presets["custom"]:
            dates.pack(fill="x",before=tools,pady=(7,0))
        else:
            dates.pack_forget();request()
    period_box.bind("<<ComboboxSelected>>",period_changed)
    def schedule_filter(*_):
        if state["filter_after"] is not None:win.after_cancel(state["filter_after"])
        state["filter_after"]=win.after(220,request)
    minimum.trace_add("write",schedule_filter)

    def summary():
        g=state["graph"];v=state["visible"]
        if not g or not v:return
        counts.set(L("Игроки","Players")+f": {len(g.players):,}   ·   "+L("Связи","Edges")+f": {len(g.edges):,}")
        local_total=1+len(g.neighbors[state["focus"]]) if state["focus"] in g.players else len(g.players)
        note=(L("На схеме","On canvas")+f": {len(v.nodes)}/{local_total} "+L("игроков","players")+f", {len(v.edges)} "+L("связей","edges")+
              "   ·   "+L("Колесо: масштаб · Перетаскивание: перемещение · Двойной клик: карточка",
                          "Wheel: zoom · Drag: pan · Double-click: card"))
        if len(v.nodes)<local_total or (state["focus"] is None and len(v.edges)<len(g.edges)):
            note+="   ·   "+L("Все данные доступны через поиск и список связей.","All data is available via search and the connection list.")
        notice.set(note)

    def rebuild():
        g=state["graph"]
        if g is None:return
        pinned=state["edge"] or ((state["node"],) if state["node"] else ())
        v=bounded_view(g,state["focus"],pinned)
        state["visible"]=v;state["positions"]=layout_graph(v,g,state["focus"])
        fit();summary()

    def fit():
        view.fit(state["positions"],max(1,canvas.winfo_width()),max(1,canvas.winfo_height()))
        redraw()
    def deferred_fit(_=None):
        if state["fit_after"] is not None:win.after_cancel(state["fit_after"])
        def execute():
            state["fit_after"]=None
            if state["graph"] is not None and canvas.winfo_ismapped():fit()
        state["fit_after"]=win.after(65,execute)
    canvas.bind("<Configure>",deferred_fit)

    def schedule_draw():
        if state["redraw"] is None:state["redraw"]=win.after(25,redraw)

    def redraw():
        if state["redraw"] is not None:
            win.after_cancel(state["redraw"]);state["redraw"]=None
        canvas.delete("all");state["items"]={}
        zoom_text.set(f"{view.scale:.0%}")
        g=state["graph"];v=state["visible"]
        w,h=canvas.winfo_width(),canvas.winfo_height()
        if g is None or v is None or not v.nodes:
            canvas.create_text(w/2,h/2,fill=theme.MUTED,text=L("Нет подходящих игроков","No matching players"));return
        points={k:view.project(*pos) for k,pos in state["positions"].items()}
        def visible(x,y,margin=30):return -margin<x<w+margin and -margin<y<h+margin
        active=state["node"];chosen=state["edge"]
        selected_neighbors=set(n for n,_ in g.neighbors.get(active,()))
        for a,b in v.edges:
            x,y=points[a];xx,yy=points[b]
            if max(x,xx)<-10 or min(x,xx)>w+10 or max(y,yy)<-10 or min(y,yy)>h+10:continue
            e=(a,b);n=len(g.edges[e]);selected=e==chosen;incident=active in e
            color=theme.FOCUS if selected else theme.KILLER if incident else "#414149" if active or chosen else "#60606C"
            size=min(10.,edge_width(n))+(1 if selected else 0)
            item=canvas.create_line(x,y,xx,yy,fill=color,width=size)
            state["items"][item]=("edge",e)
            if selected or incident or len(v.edges)<=30 or view.scale>=1.45:
                mx,my=(x+xx)/2,(y+yy)/2
                if visible(mx,my,0):
                    item=canvas.create_text(mx,my-8,text=str(n),fill=theme.TEXT if selected or incident else theme.MUTED,font=("Segoe UI",9))
                    state["items"][item]=("edge",e)
        for k in v.nodes:
            x,y=points[k]
            if not visible(x,y,70):continue
            selected=k==active or (chosen and k in chosen);related=k in selected_neighbors
            r=min(12.,max(5.,5.+.8*math.log2(1+g.degree[k])))
            fill=theme.ACCENT if k==active else theme.SELECTION if selected else "#74717A" if related or not active else "#49494F"
            item=canvas.create_oval(x-r,y-r,x+r,y+r,fill=fill,outline=theme.FOCUS if selected else theme.BORDER,width=2 if selected else 1)
            state["items"][item]=("node",k)
            if selected or (len(v.nodes)<=35 and view.scale>=.45) or view.scale>=1.1:
                name=g.players[k].label
                if len(name)>23:name=name[:21]+"…"
                item=canvas.create_text(x,y+r+9,text=name,fill=theme.TEXT if selected or related else theme.MUTED,font=("Segoe UI",9))
                state["items"][item]=("node",k)

    def hit(x,y):
        # Nodes take precedence over edges; use distance to line for thin edges.
        candidates=canvas.find_overlapping(x-5,y-5,x+5,y+5)
        items=state["items"]
        for item in reversed(candidates):
            if item in items and items[item][0]=="node":return items[item]
        g=state["graph"]
        if not g:return None
        closest=None
        for item in reversed(candidates):
            if item not in items or items[item][0]!="edge":continue
            edge=items[item][1]
            a,b=edge;x1,y1=view.project(*state["positions"][a]);x2,y2=view.project(*state["positions"][b])
            dx,dy=x2-x1,y2-y1;length=dx*dx+dy*dy
            t=max(0.,min(1.,((x-x1)*dx+(y-y1)*dy)/length)) if length else 0.
            d=(x-x1-t*dx)**2+(y-y1-t*dy)**2
            if canvas.type(item)=="text" and item in canvas.find_overlapping(x,y,x,y):d=0
            if d<=max(6.,edge_width(len(g.edges[edge]))/2+3)**2 and (closest is None or d<closest[0]):closest=(d,edge)
        return ("edge",closest[1]) if closest else None

    def press(event):
        canvas.focus_set();state["drag"]=(event.x,event.y,event.x,event.y,False)
    def drag(event):
        d=state["drag"]
        if d is None:return
        ox,oy,x,y,moved=d
        moved=moved or abs(event.x-ox)+abs(event.y-oy)>5
        if moved:
            view.pan(event.x-x,event.y-y);schedule_draw()
        state["drag"]=(ox,oy,event.x,event.y,moved)
    def release(event):
        d=state["drag"];state["drag"]=None
        if not d or d[-1]:return
        target=hit(event.x,event.y)
        if target:
            if target[0]=="node":select_node(target[1])
            else:select_edge(target[1])
    def double(event):
        target=hit(event.x,event.y)
        if target and target[0]=="node":open_player(target[1])
        return "break"
    def wheel(event):
        factor=1.22 if getattr(event,"num",None)==4 or getattr(event,"delta",0)>0 else 1/1.22
        view.zoom(event.x,event.y,factor);schedule_draw();return "break"
    def zoom_center(factor):
        view.zoom(canvas.winfo_width()/2,canvas.winfo_height()/2,factor);schedule_draw()
    canvas.bind("<ButtonPress-1>",press);canvas.bind("<B1-Motion>",drag);canvas.bind("<ButtonRelease-1>",release)
    canvas.bind("<Double-Button-1>",double)
    canvas.bind("<ButtonPress-2>",press);canvas.bind("<B2-Motion>",drag);canvas.bind("<ButtonRelease-2>",lambda _:state.update(drag=None))
    canvas.bind("<MouseWheel>",wheel);canvas.bind("<Button-4>",wheel);canvas.bind("<Button-5>",wheel)
    def hover(event):
        if state["drag"]:return
        target=hit(event.x,event.y);canvas.configure(cursor="hand2" if target else "fleur")
    canvas.bind("<Motion>",hover)

    def overview():
        state.update(focus=None,node=None,edge=None,mode="players",page=0)
        rebuild();render_inspector()
    def neighborhood():
        if state["node"] is None:return
        state["focus"]=state["node"];state["edge"]=None;state["mode"]="node";state["page"]=0
        rebuild();render_inspector()

    def select_node(key,force_focus=False):
        g=state["graph"]
        if not g or key not in g.players:return
        state.update(node=key,edge=None,mode="node",page=0)
        if force_focus or key not in state["positions"]:
            state["focus"]=key;rebuild()
        else:redraw()
        render_inspector()

    def select_edge(edge):
        g=state["graph"]
        if not g or edge not in g.edges:return
        if state["node"] not in edge:state["node"]=edge[0]
        state.update(edge=edge,mode="edge",page=0)
        if not state["visible"] or edge not in state["visible"].edges:
            state["focus"]=state["node"];rebuild()
        else:redraw()
        render_inspector()

    def selected_row():
        selection=tree.selection()
        return state["rows"][int(selection[0])] if selection and int(selection[0])<len(state["rows"]) else None

    def render_inspector():
        g=state["graph"];mode=state["mode"];n=state["node"];edge=state["edge"]
        if not g:return
        if mode=="edge" and edge in g.edges:
            a,b=edge;label.set(g.players[a].label+" / "+g.players[b].label)
            ids=g.edges[edge];sub.set(L("Общих матчей","Shared matches")+f": {len(ids)}")
            keys=ids
            display=lambda mid:(mid,(f"#{mid}",format_date(g.matches[mid].date) if g.matches.get(mid) else "—"))
            headings=(L("Матч","Match"),L("Дата","Date"))
            primary.configure(text=L("Открыть матч","Open match"));secondary.configure(text=L("Карточка игрока","Player card"))
            back.configure(text=L("← Связи игрока","← Player connections"))
            tree.column("name",width=68,stretch=False);tree.column("count",width=150,stretch=True)
        elif mode=="node" and n in g.players:
            label.set(g.players[n].label)
            sub.set(L("Связей в выбранном периоде","Connections in this period")+f": {len(g.neighbors[n])}")
            keys=g.neighbors[n]
            display=lambda item:(pair(n,item[0]),(g.players[item[0]].label,item[1]))
            headings=(L("Игрок","Player"),L("Матчи","Matches"))
            primary.configure(text=L("Общие матчи связи","Shared matches"));secondary.configure(text=L("Карточка игрока","Player card"))
            back.configure(text=L("← К списку игроков","← Player list"))
            tree.column("name",width=164,stretch=True);tree.column("count",width=65,stretch=False)
        else:
            state["mode"]="players";label.set(L("Игроки","Players"))
            found=g.search(query.get());sub.set(L("Найдено","Found")+f": {len(found)}")
            keys=found
            display=lambda k:(k,(g.players[k].label,len(g.neighbors[k])))
            headings=(L("Игрок","Player"),L("Связи","Links"))
            primary.configure(text=L("Показать игрока","Show player"));secondary.configure(text=L("Карточка игрока","Player card"))
            back.configure(text=L("← К списку игроков","← Player list"))
            tree.column("name",width=164,stretch=True);tree.column("count",width=65,stretch=False)
        tree.heading("name",text=headings[0]);tree.heading("count",text=headings[1])
        pages=max(1,(len(keys)+PAGE-1)//PAGE);state["page"]=max(0,min(state["page"],pages-1))
        start_at=state["page"]*PAGE;state["rows"]=[display(k) for k in keys[start_at:start_at+PAGE]]
        tree.delete(*tree.get_children())
        for i,(_,values) in enumerate(state["rows"]):tree.insert("","end",iid=str(i),values=values)
        if state["rows"]:tree.selection_set("0")
        page_label.set(f"{state['page']+1} / {pages}")
        prev_btn.configure(state="normal" if state["page"] else "disabled");next_btn.configure(state="normal" if state["page"]+1<pages else "disabled")
        enable()

    def enable(_=None):
        row=selected_row()
        primary.configure(state="normal" if row else "disabled")
        secondary.configure(state="normal" if (row if state["mode"]=="players" else state["node"]) else "disabled")
        back.configure(state="disabled" if state["mode"]=="players" else "normal")
        focus_btn.configure(state="normal" if state["node"] else "disabled")
    def page_turn(delta):
        state["page"]+=delta;render_inspector()
    def primary_action():
        row=selected_row()
        if not row:return
        if state["mode"]=="node":select_edge(row[0])
        elif state["mode"]=="edge":open_history(row[0])
        else:select_node(row[0],True)
    def secondary_action():
        row=selected_row()
        if state["mode"]=="players":
            if row:open_player(row[0])
        elif state["node"]:open_player(state["node"])
    def back_action():
        if state["mode"]=="edge" and state["node"]:
            select_node(state["node"]);return
        state.update(mode="players",page=0);render_inspector()
    tree.bind("<<TreeviewSelect>>",enable);tree.bind("<Double-1>",lambda _:primary_action());tree.bind("<Return>",lambda _:primary_action())
    def search_changed(*_):
        if state["search_after"] is not None:win.after_cancel(state["search_after"])
        def update():
            state["search_after"]=None;state.update(mode="players",page=0);render_inspector()
        state["search_after"]=win.after(140,update)
    query.trace_add("write",search_changed)
    def search_enter(_):
        if state["search_after"] is not None:
            win.after_cancel(state["search_after"]);state["search_after"]=None
        g=state["graph"]
        if g:
            keys=g.search(query.get())
            if keys:select_node(keys[0],True)
        return "break"
    search.bind("<Return>",search_enter)

    def focus_player(key):
        if key is None:return
        g=state["graph"]
        if g and key in g.players:select_node(key,True)
        else:
            # A card can link to a player outside the current period. Reset
            # filters only for explicit cross-navigation, not for normal refresh.
            state["pending_focus"]=key;period.set(presets["all"]);minimum.set("1");dates.pack_forget();request()

    def dispose(event):
        if event.widget is not win or state["disposed"]:return
        state["disposed"]=True;stopped.set()
        for k in ("redraw","filter_after","poll","search_after","fit_after"):
            if state[k] is not None:
                try:win.after_cancel(state[k])
                except tk.TclError:pass
        try:tasks.get_nowait()
        except queue.Empty:pass
        try:tasks.put_nowait(None)
        except queue.Full:pass
    win.bind("<Destroy>",dispose,add="+")
    win.refresh_graph=lambda:request(True)
    win.focus_player=focus_player
    # Expose the view APIs for local smoke tests without poking Tk internals.
    win.graph_state=state;win.graph_canvas=canvas;win.graph_tree=tree
    win.graph_select_node=select_node;win.graph_select_edge=select_edge
    win.graph_period=period;win.graph_minimum=minimum;win.graph_query=query
    win.graph_request=request
    win.graph_viewport=view
    enable();request(True)
    return win
