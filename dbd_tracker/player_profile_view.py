"""Additional player-card tabs. All data is local and observed."""
import math
import tkinter as tk
from tkinter import ttk
from dbd_tracker import desktop_theme as theme
from dbd_tracker.player_directory import profile_stats,co_players
from dbd_tracker.perk_icon_view import PerkRows
from dbd_tracker.portrait_view import PortraitRows

def _label(language,ru,en):return ru if language=="ru" else en

def _table(parent, columns, headings, widths):
    frame=ttk.Frame(parent);frame.pack(fill="both",expand=True)
    tree=ttk.Treeview(frame,columns=columns,show="headings",selectmode="browse",height=4)
    for key,label,width in zip(columns,headings,widths):
        tree.heading(key,text=label,anchor="w" if key=="name" else "center")
        tree.column(key,width=width,minwidth=60,anchor="w" if key=="name" else "center",stretch=key=="name")
    bar=ttk.Scrollbar(frame,orient="vertical",command=tree.yview);bar.pack(side="right",fill="y")
    horizontal=ttk.Scrollbar(frame,orient="horizontal",command=tree.xview);horizontal.pack(side="bottom",fill="x")
    tree.configure(yscrollcommand=bar.set,xscrollcommand=horizontal.set)
    tree.pack(fill="both",expand=True)
    return tree

def _clear(frame):
    for child in frame.winfo_children():child.destroy()

def _roles(language,role):
    return _label(language,"Выживший","Survivor") if role=="survivor" else _label(language,"Убийца","Killer") if role=="killer" else _label(language,"Неизвестно","Unknown")

def loadouts_tab(frame, player, matches, decode, character, perk_name, language, *, artwork=None, portraits=None):
    _clear(frame)
    L=lambda a,b:_label(language,a,b)
    data=profile_stats(player,matches,decode)
    note=ttk.Label(frame,text=L("Доли рассчитаны по доступным данным; неполные перки могут занижать частоту. Полный билд: все 4 слота известны.",
                                  "Shares use available data; incomplete perks may undercount usage. A complete build has all four slots known."),style="Muted.TLabel",wraplength=760)
    note.pack(anchor="w",pady=(0,8))
    controls=ttk.Frame(frame);controls.pack(fill="x",pady=(0,8))
    modes={"all":L("Обе роли","Both roles"),"survivor":L("Выжившие","Survivors"),"killer":L("Убийцы","Killers")}
    view=tk.StringVar(master=frame,value=modes["all"])
    choice=ttk.Combobox(controls,textvariable=view,values=list(modes.values()),state="readonly",width=19);choice.pack(side="right")
    category=tk.StringVar(master=frame,value="builds")
    labels={"outcomes":L("Исходы","Outcomes"),"characters":L("Персонажи","Characters"),"perks":L("Перки","Perks"),"builds":L("Билды","Builds")}
    buttons={}
    summary=tk.StringVar(master=frame)
    ttk.Label(frame,textvariable=summary,style="Muted.TLabel").pack(anchor="w",pady=(0,8))
    detail=tk.StringVar(master=frame)
    ttk.Label(frame,textvariable=detail,wraplength=740,style="Surface.TLabel",padding=8).pack(side="bottom",fill="x",pady=(8,0))
    pageline=ttk.Frame(frame);pageline.pack(side="bottom",fill="x",pady=(5,0))
    page=0;page_label=tk.StringVar(master=frame)
    ttk.Label(pageline,textvariable=page_label,style="Muted.TLabel").pack(side="left")
    def turn(delta):
        nonlocal page
        page+=delta;render(reset=False)
    next_button=ttk.Button(pageline,text=L("Далее ›","Next ›"),style="Toolbar.TButton",command=lambda:turn(1));next_button.pack(side="right")
    prev_button=ttk.Button(pageline,text=L("‹ Назад","‹ Back"),style="Toolbar.TButton",command=lambda:turn(-1));prev_button.pack(side="right",padx=6)
    tree=_table(frame,("name","role","count","share"),(L("Название","Name"),L("Роль","Role"),L("Встречи","Matches"),L("Доля","Share")),(470,105,90,88))
    pictures=PerkRows(tree,artwork,"",4)
    character_pictures=PortraitRows(tree,portraits,enable=False)
    def show_detail(_=None):
        selected=tree.selection()
        detail.set(tree.item(selected[0],"values")[0] if selected else L("Выбери строку для подробностей","Select a row for details"))
    tree.bind("<<TreeviewSelect>>",show_detail)
    def render(reset=True):
        nonlocal page
        if reset:page=0
        kind=category.get();role=next(k for k,v in modes.items() if v==view.get())
        for k,button in buttons.items():button.configure(style="TabActive.TButton" if k==kind else "Tab.TButton")
        tree.delete(*tree.get_children());pictures.clear();character_pictures.clear()
        if kind in ("builds","perks"):pictures.enable(4 if kind=="builds" else 1)
        elif kind=="characters":character_pictures.enable()
        else:pictures.disable()
        totals=data["complete_builds"] if kind=="builds" else data["known_perks"] if kind=="perks" else data["role_counts"]
        summary.set(L("Матчей с полным билдом: ","Complete builds: ")+str(sum(n for r,n in data["complete_builds"].items() if role=="all" or r==role))+
                    "   ·   "+L("Матчей с данными о перках: ","Matches with perk data: ")+str(sum(n for r,n in data["known_perks"].items() if role=="all" or r==role)))
        outcomes={"dead":L("Погиб","Died"),"sacrificed":L("Пожертвован","Sacrificed"),"escaped":L("Побег","Escaped"),"left":L("Выход","Left"),"partial":L("Частичный итог","Partial result"),"unknown":L("Неизвестно","Unknown")}
        rows=[(key,count) for key,count in sorted(data[kind].items(),key=lambda x:(-x[1],str(x[0]))) if role=="all" or role==key[0]]
        pages=max(1,(len(rows)+99)//100);page=max(0,min(page,pages-1))
        page_label.set(L("Страница","Page")+f" {page+1}/{pages}")
        prev_button.configure(state="normal" if page else "disabled")
        next_button.configure(state="normal" if page+1<pages else "disabled")
        for (r,name),count in rows[page*100:(page+1)*100]:
            if kind=="builds":label=" · ".join(perk_name(v) if v else L("Пусто","Empty") for v in name)
            elif kind=="perks":label=perk_name(name)
            elif kind=="characters":label=character(name)
            else:label=outcomes.get(name,name)
            denominator=totals[r]
            icon=pictures.image(r,name if kind=="builds" else (name,)) if kind in ("builds","perks") else character_pictures.image(r,name) if kind=="characters" else ""
            tree.insert("","end",image=icon,values=(label,_roles(language,r),count,f"{count/denominator:.0%}" if denominator else "—"))
        if not tree.get_children():tree.insert("","end",values=(L("Нет записанных данных","No recorded data"),"","",""))
        tree.selection_set(tree.get_children()[0]);show_detail()
    for key,label in labels.items():
        def choose(k=key):category.set(k);render()
        buttons[key]=ttk.Button(controls,text=label,command=choose,style="Tab.TButton");buttons[key].pack(side="left",padx=(0,4))
    choice.bind("<<ComboboxSelected>>",lambda _:render());render()

def graph_tab(frame, player, players, language, open_player, open_history, open_graph=None):
    _clear(frame)
    L=lambda a,b:_label(language,a,b)
    edges=co_players(player,players)
    head=ttk.Frame(frame);head.pack(fill="x")
    ttk.Label(head,text=L("Совместные встречи","Shared encounters")+f": {len(edges)}",style="Section.TLabel").pack(side="left")
    if open_graph:ttk.Button(head,text=L("Открыть полный граф","Open full graph"),command=lambda:open_graph(player.key)).pack(side="right")
    ttk.Label(frame,text=L("Связь означает участие в одном матче, а не дружбу. На схеме до 8 наиболее частых связей; ниже полный список.",
                          "An edge means shared matches, not friendship. The graph shows up to eight strongest links; all are listed below."),style="Muted.TLabel",wraplength=760).pack(anchor="w",pady=(3,6))
    canvas=tk.Canvas(frame,height=244,bg=theme.SURFACE,highlightthickness=1,highlightbackground=theme.BORDER)
    canvas.pack(fill="x",pady=(0,8))
    def draw(_=None):
        canvas.delete("all");w=max(320,canvas.winfo_width());h=244;cx=w/2;cy=h/2
        top=edges[:8]
        nodes=[]
        for i,(other,shared) in enumerate(top):
            angle=2*math.pi*i/max(1,len(top))-math.pi/2
            x=cx+max(82,w/2-88)*math.cos(angle);y=cy+85*math.sin(angle)
            color=theme.OK if len(shared)>1 else theme.BORDER
            canvas.create_line(cx,cy,x,y,fill=color,width=min(4,1+len(shared)))
            nodes.append((i,other,shared,x,y))
        canvas.create_rectangle(cx-72,cy-16,cx+72,cy+16,outline=theme.FOCUS,fill=theme.SELECTION)
        canvas.create_text(cx,cy,text=player.label[:20],fill=theme.TEXT,font=("Segoe UI",10,"bold"))
        for i,other,shared,x,y in nodes:
            tag=f"player{i}";text=other.label if len(other.label)<=19 else other.label[:17]+"…"
            canvas.create_rectangle(x-69,y-15,x+69,y+15,fill=theme.FIELD,outline=theme.BORDER,tags=(tag,))
            canvas.create_text(x,y,text=f"{text} ({len(shared)})",fill=theme.TEXT,font=("Segoe UI",9),tags=(tag,))
            canvas.tag_bind(tag,"<Button-1>",lambda _,k=other.key:open_player(k,"graph"))
            canvas.tag_bind(tag,"<Enter>",lambda _:canvas.configure(cursor="hand2"))
            canvas.tag_bind(tag,"<Leave>",lambda _:canvas.configure(cursor=""))
        if not top:canvas.create_text(cx,cy+42,text=L("Нет других известных участников","No other known participants"),fill=theme.MUTED)
    canvas.bind("<Configure>",draw);draw()
    tree=_table(frame,("name","count","last"),(L("Игрок","Player"),L("Общие матчи","Shared matches"),L("Последний матч","Latest match")),(315,125,125))
    for i,(other,shared) in enumerate(edges):tree.insert("","end",iid=str(i),values=(other.label,len(shared),f"#{shared[0]}"))
    action=ttk.Frame(frame);action.pack(fill="x",pady=(7,0))
    def chosen():
        sel=tree.selection()
        return edges[int(sel[0])] if sel else None
    def visit():
        item=chosen()
        if item:open_player(item[0].key,"graph")
    def match():
        item=chosen()
        if item:open_history(item[1][0])
    go=ttk.Button(action,text=L("Карточка игрока","Player card"),command=visit);go.pack(side="right")
    last=ttk.Button(action,text=L("Последний общий матч","Latest shared match"),command=match);last.pack(side="right",padx=8)
    def enable(_=None):
        for b in (go,last):b.configure(state="normal" if chosen() else "disabled")
    tree.bind("<<TreeviewSelect>>",enable);tree.bind("<Double-1>",lambda _:visit());enable()
