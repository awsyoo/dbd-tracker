"""In-app notification center; no toast windows or periodic polling."""
import tkinter as tk
from tkinter import ttk, messagebox
from dbd_tracker import desktop_theme as theme


def open_notifications(parent, history, language, changed, check_updates, can_action):
    tr=lambda ru,en:ru if language()=="ru" else en
    page=ttk.Frame(parent,padding=(20,16))
    heading=ttk.Frame(page);heading.pack(fill="x",pady=(0,12))
    ttk.Label(heading,text=tr("Уведомления","Notifications"),style="Heading.TLabel").pack(side="left")
    unread=tk.StringVar(master=page)
    ttk.Label(heading,textvariable=unread,style="Muted.TLabel").pack(side="left",padx=14)
    mark_all=ttk.Button(heading,text=tr("Прочитать все","Mark all read"),style="Toolbar.TButton",command=lambda:mark())
    mark_all.pack(side="right")
    filters={"all":tr("Все","All"),"unread":tr("Непрочитанные","Unread"),"errors":tr("Ошибки и предупреждения","Errors & warnings")}
    bar=ttk.Frame(page);bar.pack(fill="x",pady=(0,10))
    mode=tk.StringVar(master=page,value="all")
    for k,label in filters.items():
        ttk.Radiobutton(bar,text=label,value=k,variable=mode,command=lambda:refresh()).pack(side="left",padx=(0,14))
    clear=ttk.Button(bar,text=tr("Очистить","Clear"),command=lambda:clear_history())
    clear.pack(side="right")
    table=ttk.Frame(page);table.pack(fill="both",expand=True)
    tree=ttk.Treeview(table,columns=("state","event","date"),show="headings",selectmode="browse")
    for column,label,width,stretch in (("state",tr("Статус","Status"),135,False),("event",tr("Событие","Event"),350,True),("date",tr("Дата","Date"),140,False)):
        tree.heading(column,text=label,anchor="w");tree.column(column,width=width,minwidth=90,stretch=stretch)
    tree.tag_configure("error",foreground=theme.MISSING_TEXT)
    tree.tag_configure("warning",foreground=theme.UNCERTAIN_TEXT)
    tree.tag_configure("success",foreground=theme.OK)
    tree.tag_configure("info",foreground=theme.TEXT)
    tree.tag_configure("read",foreground=theme.MUTED)
    sc=ttk.Scrollbar(table,orient="vertical",command=tree.yview)
    tree.configure(yscrollcommand=sc.set);sc.pack(side="right",fill="y");tree.pack(side="left",fill="both",expand=True)
    detail=ttk.Frame(page,style="Surface.TFrame",padding=14);detail.pack(fill="x",pady=(12,0))
    title=tk.StringVar(master=page);description=tk.StringVar(master=page)
    ttk.Label(detail,textvariable=title,style="Surface.TLabel",font=("Segoe UI",11,"bold")).pack(anchor="w")
    explanation=ttk.Label(detail,textvariable=description,style="SurfaceMuted.TLabel",wraplength=550,justify="left")
    explanation.pack(anchor="w",pady=(5,10));detail.bind("<Configure>",lambda e:explanation.configure(wraplength=max(200,e.width-30)))
    actions=ttk.Frame(detail,style="Surface.TFrame");actions.pack(fill="x")
    read_button=ttk.Button(actions,text=tr("Отметить прочитанным","Mark as read"),command=lambda:mark(selected_id()))
    read_button.pack(side="left")
    update=ttk.Button(actions,text=tr("Проверить обновления","Check for updates"),style="Accent.TButton",command=lambda:check_updates() if can_action() else None)
    update.pack(side="right")
    status=tk.StringVar(master=page)
    ttk.Label(page,textvariable=status,style="Muted.TLabel").pack(anchor="w",pady=(8,0))
    def selected_id():
        sel=tree.selection();return sel[0] if sel else ""
    def selected():
        return next((n for n in history.items if n.id==selected_id()),None)
    def show_selection(*_):
        n=selected()
        if n:
            a,b=n.text(language());title.set(a);description.set(b)
        else:
            title.set(tr("Нет выбранного уведомления","No notification selected"))
            description.set(tr("Выбери событие в списке.","Select an event in the list.") if tree.get_children() else tr("Здесь будут результаты операций и сообщения приложения.","Operation results and app messages will appear here."))
        read_button.configure(state="normal" if n and not n.read else "disabled")
        if n and n.code.startswith("update_"):
            update.pack(side="right")
        else:update.pack_forget()
    def refresh():
        sel=selected_id()
        tree.delete(*tree.get_children())
        labels={"info":tr("Информация","Info"),"success":tr("Успешно","Success"),"warning":tr("Внимание","Warning"),"error":tr("Ошибка","Error")}
        for n in history.filtered(mode.get()):
            a,_=n.text(language())
            if n.count>1:a+=f" ×{n.count}"
            label=labels[n.level] if n.read else "● "+labels[n.level]
            tree.insert("","end",iid=n.id,values=(label,a,n.date()),tags=("read" if n.read else n.level,))
        if sel and tree.exists(sel):tree.selection_set(sel)
        unread.set(tr("Новых: {count}","Unread: {count}").format(count=history.unread))
        mark_all.configure(state="normal" if history.unread else "disabled")
        clear.configure(state="normal" if history.items else "disabled")
        status.set(tr("Не удалось сохранить уведомления: история доступна только в текущем сеансе.","Notification storage unavailable; history is available for this session.") if history.error else "")
        show_selection()
    def mark(ident=None):
        if ident=="":return
        history.mark_read(ident);changed()
    def clear_history():
        if messagebox.askyesno(tr("Очистить уведомления","Clear notifications"),tr("Удалить всю историю уведомлений? Матчи не будут затронуты.","Delete all notifications? Match history will not be affected."),parent=page):
            history.clear();changed()
    tree.bind("<<TreeviewSelect>>",show_selection)
    tree.bind("<Double-1>",lambda e:mark(selected_id()) if tree.identify_row(e.y) else None)
    tree.bind("<Return>",lambda e:mark(selected_id()))
    page.refresh_notifications=refresh
    refresh()
    return page
