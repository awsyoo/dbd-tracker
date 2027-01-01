"""Read-only performance diagnostics; refresh only while the page is visible."""
import json
import tkinter as tk
from tkinter import ttk
from dbd_tracker import desktop_theme as theme
from dbd_tracker.performance_monitor import MODULES,ProcessSampler
from dbd_tracker.ui_controls import VisibleRefresh

def open_performance(parent,monitor,fetch_rates,timeline,language):
    ru=language=="ru";L=lambda a,b:a if ru else b
    win=theme.page_window(parent,L("Диагностика","Diagnostics"),(1100,680),(760,460),True)
    shell=ttk.Frame(win,padding=20);shell.pack(fill="both",expand=True)
    head=ttk.Frame(shell);head.pack(fill="x")
    ttk.Label(head,text=L("Производительность","Performance"),style="Heading.TLabel").pack(side="left")
    state={"data":{}}
    def copy():
        win.clipboard_clear();win.clipboard_append(json.dumps(state["data"],ensure_ascii=False,indent=2))
    ttk.Button(head,text=L("Копировать диагностику","Copy diagnostics"),command=copy).pack(side="right")
    metrics=ttk.Frame(shell);metrics.pack(fill="x",pady=(14,10))
    fields={}
    for i,(key,label) in enumerate((("cpu",L("ЦП приложения","App CPU")),("ram",L("Оперативная память","Working set")),("native",L("Снимков/с (реально)","Native captures/s")))):
        box=ttk.Frame(metrics,style="Card.TFrame",padding=14);box.grid(row=0,column=i,sticky="ew",padx=(0,8));metrics.columnconfigure(i,weight=1)
        ttk.Label(box,text=label,style="SurfaceMuted.TLabel").pack(anchor="w")
        fields[key]=tk.StringVar(master=win,value="—")
        ttk.Label(box,textvariable=fields[key],style="Surface.TLabel",font=("Segoe UI",20,"bold")).pack(anchor="w")
    ttk.Label(shell,text=L("Последние 10 секунд · частота, общие кадры и время обработки","Last 10 seconds · capture rate, shared frames and processing time"),style="Muted.TLabel").pack(anchor="w",pady=(4,8))
    cols=("module","target","actual","native","shared","capture","average","p95")
    table=ttk.Frame(shell);table.pack(fill="x",pady=(0,10))
    tree=ttk.Treeview(table,columns=cols,show="headings",height=7)
    labels=(L("Модуль","Module"),L("Лимит кадр/с","Limit FPS"),L("Кадр/с","Actual FPS"),L("Снимков/с","Native/s"),L("Общие","Shared"),L("Захват, мс","Capture ms"),L("Обработка, мс","Scan ms"),"P95 ms")
    for key,label in zip(cols,labels):tree.heading(key,text=label);tree.column(key,width=100 if key!="module" else 150,minwidth=70,anchor="center" if key!="module" else "w",stretch=True)
    xbar=ttk.Scrollbar(table,orient="horizontal",command=tree.xview)
    tree.configure(xscrollcommand=xbar.set);xbar.pack(side="bottom",fill="x");tree.pack(fill="x")
    note=tk.StringVar(master=win)
    ttk.Label(shell,textvariable=note,style="Muted.TLabel",wraplength=950,justify="left").pack(anchor="w")
    ttk.Label(shell,text=L("ЦП: доля всей вычислительной мощности ПК. Обработка включает ожидание и захват; частота кадров игры не измеряется. Страница не запускает захват экрана.","CPU is the app's share of all logical CPUs. Scan time includes waiting and capture; game FPS is not measured. This page never starts a screen capture."),style="Muted.TLabel",wraplength=950).pack(anchor="w",pady=8)
    sampler=ProcessSampler()
    names=dict(zip(MODULES,(L("Этап игры","Game phase"),L("Карты","Maps"),L("Таймеры","Timers"),L("Стримеры","Streamers"),L("Хронология","Timeline"),L("Итоги F9","Scoreboard F9"),L("Поиск итогового экрана","Scoreboard watcher"),L("Поиск баннера карты","Map banner watcher"),L("Визуальный этап игры","Visual game phase"),L("Отслеживание подписей","Lobby label tracking"))))
    def fmt(v):return "—" if v is None else f"{v:.1f}"
    def refresh():
        process=sampler.sample();rows=monitor.snapshot();rates=fetch_rates();p=timeline.live_status().get("performance",{})
        fields["cpu"].set(fmt(process["cpu_percent"])+"%" if process["cpu_percent"] is not None else "—")
        fields["ram"].set(f"{process['rss_bytes']/1048576:.0f} MB" if process["rss_bytes"] is not None else "—")
        fields["native"].set(fmt(sum(r["native_fps"] for r in rows.values())))
        for m,r in rows.items():
            values=(names[m],fmt(rates.get(m)),fmt(r["capture_fps"]),fmt(r["native_fps"]),r["shared"],fmt(r["capture_ms"]),fmt(r["scan_ms"]),fmt(r["p95_ms"]))
            if tree.exists(m):tree.item(m,values=values)
            else:tree.insert("","end",iid=m,values=values)
        note.set((L("Хронология: OCR ","Timeline OCR ")+fmt(p.get("ocr_ms"))+" ms · "+L("кэш OCR: ","OCR cache: ")+str(p.get("ocr_cache_hits",0))) if p else "")
        state["data"]={"process":process,"modules":rows,"capture_limits":rates,"timeline_performance":p}
        return 1000
    win.bind("<Unmap>",lambda e:setattr(sampler,"last",None) if e.widget is win else None,add="+")
    win.bind("<Map>",lambda e:setattr(sampler,"last",None) if e.widget is win else None,add="+")
    win.refresh_loop=VisibleRefresh(win,refresh)
    return win
