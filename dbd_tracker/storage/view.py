"""Local match queue and database maintenance windows."""
from datetime import datetime
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from .backup import backup, stage_restore, validate_backup


def open_queue(parent,queue,language,review,attach,refresh_exports):
    ru=language=="ru"
    L=lambda a,b:a if ru else b
    window=tk.Toplevel(parent)
    window.title(L("Очередь матчей","Match queue"))
    window.geometry("870x480")
    box=ttk.Frame(window,padding=15);box.pack(fill="both",expand=True)
    ttk.Label(box,text=L("Очередь матчей","Match queue"),style="Heading.TLabel").pack(anchor="w",pady=(0,12))
    ttk.Label(box,text=L("Снимки и задания сохраняются локально. Закрытие проверки не удаляет матч.",
                         "Captures and jobs are stored locally. Closing a review does not discard it."),wraplength=820).pack(anchor="w",pady=(0,8))
    table=ttk.Treeview(box,columns=("match","time","source","state","attempts","error"),show="headings",selectmode="browse")
    for key,label,width in (
        ("match",L("Матч","Match"),100),("time",L("Время","Time"),130),
        ("source",L("Источник","Source"),100),("state",L("Состояние","Status"),145),
        ("attempts",L("Попытки","Attempts"),65),("error",L("Ошибка","Error"),255)):
        table.heading(key,text=label);table.column(key,width=width,stretch=key=="error")
    table.pack(fill="both",expand=True)
    page=0;limit=100
    labels={"pending":L("Ожидает","Pending"),"processing":L("Распознавание","Recognizing"),
            "review":L("Требуется проверка","Review needed"),"error":L("Ошибка обработки","Failed"),
            "saved":L("Сохранён","Saved"),"discarded":L("Удалён","Discarded")}
    status=tk.StringVar(master=window)
    ttk.Label(box,textvariable=status).pack(anchor="w",pady=6)
    def selected():
        items=table.selection();return queue.get(items[0]) if items else None
    def refresh():
        try:
            jobs=queue.list(limit,page*limit);sel=table.selection()
            wanted=[j.id for j in jobs]
            for i in table.get_children():
                if i not in wanted:table.delete(i)
            for i,j in enumerate(jobs):
                stamp=datetime.fromisoformat(j.captured_at).astimezone().strftime("%d.%m %H:%M")
                values=(j.match_id or j.match_uuid[:8],stamp,"F9" if not j.automatic else L("Авто","Auto"),labels[j.status],j.attempts,j.error or "")
                if table.exists(j.id):table.item(j.id,values=values);table.move(j.id,"",i)
                else:table.insert("","end",iid=j.id,values=values)
            if sel and table.exists(sel[0]):table.selection_set(sel[0])
            counts=queue.stats()
            status.set(f"{L('Страница','Page')} {page+1}  |  "+"  ·  ".join(f"{labels[k]}: {v}" for k,v in counts.items() if k in labels))
            forward.configure(state="normal" if len(jobs)==limit else "disabled")
            back.configure(state="normal" if page else "disabled")
        except Exception as exc:status.set(str(exc))
    def turn(delta):
        nonlocal page
        page=max(0,page+delta);refresh()
    def action(kind):
        try:
            j=selected()
            if not j:return
            if kind=="review":
                if j.status=="review":review(j.id)
                elif j.status=="error" and queue.result(j.id) is not None:
                    messagebox.showinfo("DBD Tracker",L("Повтори распознавание или проверь ошибку.","Retry recognition or inspect the error."),parent=window)
            elif kind=="retry":queue.retry(j.id)
            elif kind=="attach" and j.status=="review":
                mid=simpledialog.askinteger("DBD Tracker",L("Номер существующего матча из истории","Existing match number from history"),parent=window,minvalue=1)
                if mid and messagebox.askyesno("DBD Tracker",L("Привязать снимок к выбранному матчу?","Attach this capture to the selected match?"),parent=window):
                    attach(j.id,mid)
            elif kind=="discard" and j.status in ("pending","review","error") and messagebox.askyesno("DBD Tracker",L("Удалить задание и исходный снимок?","Discard job and original capture?"),parent=window):
                queue.discard(j.id)
            refresh()
        except Exception as exc:messagebox.showerror("DBD Tracker",str(exc),parent=window)
    row=ttk.Frame(box);row.pack(fill="x")
    for key,title in (("review",L("Проверить","Review")),("retry",L("Повторить","Retry")),("attach",L("Привязать к матчу","Attach to match")),("discard",L("Удалить задание","Discard job"))):
        ttk.Button(row,text=title,command=lambda key=key:action(key)).pack(side="left",padx=(0,6))
    forward=ttk.Button(row,text="›",command=lambda:turn(1));forward.pack(side="right")
    back=ttk.Button(row,text="‹",command=lambda:turn(-1));back.pack(side="right")
    table.bind("<Double-1>",lambda e:action("review"))
    timer=None
    def tick():
        nonlocal timer
        refresh();timer=window.after(1000,tick)
    def closed():
        if timer is not None:window.after_cancel(timer)
        window.destroy()
    window.protocol("WM_DELETE_WINDOW",closed)
    tick()
    return window


def open_maintenance(parent,store,language,stop_for_restore,request_export):
    ru=language=="ru";L=lambda a,b:a if ru else b
    win=tk.Toplevel(parent);win.title(L("Хранилище","Storage"));win.geometry("640x390")
    box=ttk.Frame(win,padding=20);box.pack(fill="both",expand=True)
    ttk.Label(box,text=L("Хранилище данных","Data storage"),style="Heading.TLabel").pack(anchor="w")
    ttk.Label(box,text=L("Полная копия включает базу, задания, исходные снимки и исправления.",
                         "A full copy includes the database, jobs, screenshots and corrections."),wraplength=590).pack(anchor="w",pady=10)
    status=tk.StringVar(master=win,value="");ttk.Label(box,textvariable=status,wraplength=590).pack(side="bottom",anchor="w")
    def work(fn,success,after=None):
        def run():
            try:result=fn()
            except Exception as exc:result=exc
            # The GUI polls a thread-safe result; never call Tk from the worker.
            results.append((result,success,after))
        threading.Thread(target=run,daemon=True,name="dbd-storage-maintenance").start()
    results=[]
    def tick():
        while results:
            result,success,after=results.pop(0)
            if isinstance(result,Exception):status.set(str(result))
            else:
                status.set(success)
                if after:after()
        if win.winfo_exists():win.after(150,tick)
    def save():
        path=filedialog.asksaveasfilename(parent=win,defaultextension=".sqlite",filetypes=[("SQLite","*.sqlite")])
        if path:work(lambda:backup(store.path,path),L("Копия сохранена.","Backup saved."))
    def restore():
        path=filedialog.askopenfilename(parent=win,filetypes=[("SQLite","*.sqlite"),("All files","*.*")])
        if path and messagebox.askyesno("DBD Tracker",L("Заменить текущую базу выбранной копией при следующем запуске? Перед заменой будет создана резервная копия.",
                                                      "Replace the current database on the next launch? A pre-restore backup will be created."),parent=win):
            work(lambda:stage_restore(path,store.path),L("Копия готова к восстановлению.","Restore staged."),stop_for_restore)
    actions=((L("Создать полную копию / экспорт","Create full backup / export"),save),
             (L("Восстановить / импорт полной копии","Restore / import full backup"),restore),
             (L("Проверить целостность","Check integrity"),lambda:work(lambda:validate_backup(store.path),L("База прошла проверку.","Database integrity verified."))),
             (L("Повторить экспорт CSV","Retry CSV export"),lambda:request_export("csv")),
             (L("Повторить Google Sheets","Retry Google Sheets"),lambda:request_export("google")))
    for name,fn in actions:ttk.Button(box,text=name,command=fn).pack(fill="x",pady=3)
    policy=ttk.Frame(box);policy.pack(fill="x",pady=10)
    for key,label,default,minimum in (("backup_keep",L("Ежедневные копии","Daily backups"),7,1),("capture_days",L("Снимки, дней","Capture days"),7,0)):
        ttk.Label(policy,text=label).pack(side="left",padx=(0,5))
        value=tk.StringVar(master=win,value=str(store.storage_setting(key,default)))
        ttk.Spinbox(policy,from_=minimum,to=365,textvariable=value,width=5,command=lambda k=key,v=value:store.set_storage_setting(k,int(v.get()))).pack(side="left",padx=(0,8))
        def commit(event,k=key,v=value):
            try:store.set_storage_setting(k,int(v.get()))
            except Exception as exc:status.set(str(exc))
        # Bind the actual spinbox rather than the label.
        policy.winfo_children()[-1].bind("<FocusOut>",commit)
    tick()
    return win
