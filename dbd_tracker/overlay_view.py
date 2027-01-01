"""Independent overlay settings page with editable placement preview."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import webbrowser
import queue
import threading
from dbd_tracker.map_download import download_missing
from PIL import Image, ImageTk
from dbd_tracker.map_catalog import MAPS, BY_ID, SOURCE, normalize
from dbd_tracker.map_overlay import fit_rect
from dbd_tracker import desktop_theme as theme
from dbd_tracker.ui_controls import search_field,bind_scrollwheel

def open_overlay(parent, controller, language):
    tr=lambda ru,en:ru if language=="ru" else en
    page=ttk.Frame(parent,padding=(20,18))
    cfg=controller.settings;library=controller.library
    ttk.Label(page,text=tr("Карты координации","Clock maps"),style="Heading.TLabel").pack(anchor="w")
    ttk.Label(page,text=tr("Часы для координации по карте · Hens Classic","Clock callouts · Hens Classic"),style="Muted.TLabel").pack(anchor="w",pady=(2,12))
    from dbd_tracker.hotkeys import MAP_SHORTCUT
    ttk.Label(page,text=tr(f"{MAP_SHORTCUT} · Скрыть / показать карту",f"{MAP_SHORTCUT} · Show / hide map"),style="Muted.TLabel").pack(anchor="w",pady=(0,8))
    header=ttk.Frame(page);header.pack(fill="x",pady=(0,12))
    enabled=tk.BooleanVar(master=page,value=cfg.enabled);auto=tk.BooleanVar(master=page,value=cfg.automatic)
    def change_mode():
        cfg.enabled=enabled.get();cfg.automatic=auto.get()
        save(True)
    ttk.Checkbutton(header,text=tr("Включить оверлей","Enable overlay"),variable=enabled,command=change_mode).pack(side="left")
    ttk.Checkbutton(header,text=tr("Автоопределение","Auto detection"),variable=auto,command=change_mode).pack(side="left",padx=18)
    ttk.Button(header,text=tr("Открыть карты Hens","Open Hens maps"),command=lambda:webbrowser.open(SOURCE)).pack(side="right")
    info=tk.StringVar(master=page)
    ttk.Label(page,textvariable=info,style="Muted.TLabel",wraplength=820).pack(anchor="w",pady=(0,10))
    body=ttk.Frame(page);body.pack(fill="both",expand=True)
    left=ttk.Frame(body);left.pack(side="left",fill="both",expand=True,padx=(0,12))
    side=ttk.Frame(body,width=330);side.pack(side="right",fill="both");side.pack_propagate(False)
    side_scroll=ttk.Scrollbar(side);side_scroll.pack(side="right",fill="y")
    side_canvas=tk.Canvas(side,bg=theme.BG,highlightthickness=0,yscrollcommand=side_scroll.set)
    side_canvas.pack(side="left",fill="both",expand=True);side_scroll.configure(command=side_canvas.yview)
    right=ttk.Frame(side_canvas);window=side_canvas.create_window((0,0),window=right,anchor="nw")
    right.bind("<Configure>",lambda _:side_canvas.configure(scrollregion=side_canvas.bbox("all")))
    side_canvas.bind("<Configure>",lambda e:side_canvas.itemconfigure(window,width=e.width))
    ttk.Label(left,text=tr("Каталог карт","Map catalog"),style="Section.TLabel").pack(anchor="w")
    query=tk.StringVar(master=page)
    ttk.Label(left,text=tr("Поиск карты","Find map"),style="Muted.TLabel").pack(anchor="w",pady=(5,0))
    search_box,search=search_field(left,query,tr("Очистить","Clear"),18);search_box.pack(fill="x",pady=(3,5))
    old=tk.BooleanVar(master=page,value=False)
    ttk.Checkbutton(left,text=tr("Старые варианты карт","Old map variants"),variable=old,command=lambda:refresh_tree()).pack(anchor="w",pady=(0,5))
    frame=ttk.Frame(left);frame.pack(fill="both",expand=True)
    tree=ttk.Treeview(frame,columns=("name","image"),show="headings",selectmode="browse")
    tree.heading("name",text=tr("Карта","Map"),anchor="w");tree.heading("image",text=tr("Изображение","Image"),anchor="w")
    tree.column("name",width=225,minwidth=100,stretch=True);tree.column("image",width=90,minwidth=70,stretch=False)
    tree.tag_configure("ready",foreground=theme.OK)
    scroll=ttk.Scrollbar(frame,command=tree.yview);tree.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right",fill="y");tree.pack(fill="both",expand=True)
    buttons=ttk.Frame(left);buttons.pack(before=frame,fill="x",pady=(4,4))
    more=ttk.Frame(left);more.pack(before=frame,fill="x",pady=(0,6))
    def save(reset=False):
        try:controller.changed(reset);render()
        except OSError as exc:messagebox.showerror("DBD Tracker",str(exc),parent=page)
    def current_selection():
        sel=tree.selection();return sel[0] if sel else None
    def select_map(_=None):
        mid=current_selection()
        if mid and mid!=cfg.selected:cfg.selected=mid;save()
    def import_single():
        mid=current_selection()
        if not mid:return
        path=filedialog.askopenfilename(parent=page,filetypes=[(tr("Изображения","Images"),"*.png *.jpg *.jpeg *.webp")])
        if not path:return
        try:library.import_image(mid,path);refresh_tree();controller.notify();render()
        except Exception as exc:messagebox.showerror("DBD Tracker",str(exc),parent=page)
    def import_folder():
        folder=filedialog.askdirectory(parent=page)
        if not folder:return
        try:
            added,skipped=library.import_folder(folder);refresh_tree();controller.notify();render()
            messagebox.showinfo("DBD Tracker",tr("Импортировано: ","Imported: ")+str(len(added))+tr("; пропущено: ","; skipped: ")+str(len(skipped))+
                ("\n"+", ".join(skipped[:8]) if skipped else ""),parent=page)
        except Exception as exc:messagebox.showerror("DBD Tracker",str(exc),parent=page)
    ttk.Button(buttons,text=tr("Импорт карты","Import map"),command=import_single).pack(side="left")
    ttk.Button(buttons,text=tr("Импорт папки","Import folder"),command=import_folder).pack(side="left",padx=(6,0))
    ttk.Button(more,text=tr("Выбрать для игры","Use in game"),command=lambda:controller.set_manual(current_selection())).pack(side="right")
    progress=tk.StringVar(master=page,value="")
    cancel=threading.Event();messages=queue.Queue();poll_job=[None]
    def download():
        if not messagebox.askyesno("Hens Classic",tr(
            "Загрузить отсутствующие карты Classic с сайта Hens только на этот компьютер? Авторские изображения не входят в релиз. Используй и распространяй их только с разрешения правообладателей.",
            "Download missing Classic maps directly from Hens to this computer only? Artwork is not bundled. Use and redistribute only with the rights holders' permission."),parent=page):return
        cancel.clear();download_btn.configure(state="disabled")
        progress.set(tr("Получение каталога…","Reading catalog…"))
        def work():
            try:messages.put(("done",download_missing(library,lambda i,n,name:messages.put(("progress",(i,n,name))),cancel.is_set)))
            except Exception as exc:messages.put(("error",str(exc)))
        def poll():
            poll_job[0]=None
            try:
                while True:
                    kind,result=messages.get_nowait()
                    if kind=="progress":
                        i,n,name=result;progress.set(f"{i}/{n} · {name}")
                    else:
                        download_btn.configure(state="normal");refresh_tree();controller.notify();render()
                        if kind=="done":
                            added,failed=result
                            progress.set(tr("Загружено: ","Downloaded: ")+str(len(added))+tr("; не удалось: ","; failed: ")+str(len(failed)))
                            if failed:messagebox.showwarning("Hens Classic","\n".join(f"{name}: {reason}" for name,reason in failed[:8]),parent=page)
                        else:
                            progress.set(tr("Загрузка остановлена","Download stopped"))
                            messagebox.showerror("Hens Classic",result,parent=page)
                        return
            except queue.Empty:poll_job[0]=page.after(150,poll)
        threading.Thread(target=work,daemon=True).start();poll_job[0]=page.after(150,poll)
    download_btn=ttk.Button(more,text=tr("Загрузить Classic","Download Classic"),style="Accent.TButton",command=download)
    download_btn.pack(side="left")
    ttk.Label(left,textvariable=progress,style="Muted.TLabel",wraplength=340).pack(before=frame,anchor="w")
    def dispose_download(e):
        if e.widget is page:
            cancel.set()
            if poll_job[0] is not None:
                try:page.after_cancel(poll_job[0])
                except tk.TclError:pass
                poll_job[0]=None
    page.bind("<Destroy>",dispose_download,add="+")
    ttk.Label(right,text=tr("Расположение на экране","Screen placement"),style="Section.TLabel").pack(anchor="w")
    canvas=tk.Canvas(right,bg="#101013",highlightthickness=1,highlightbackground=theme.LINE,height=188)
    canvas.pack(fill="x",pady=(8,5))
    ttk.Label(right,text=tr("Перетащи карту в области предпросмотра.","Drag the map in the preview area."),style="Muted.TLabel").pack(anchor="w",pady=(0,8))
    opacity=tk.IntVar(master=page,value=cfg.opacity);size=tk.IntVar(master=page,value=cfg.size)
    placement_sliders={}
    def slider(label,var,low,high,prop):
        row=ttk.Frame(right);row.pack(fill="x",pady=(4,0))
        ttk.Label(row,text=label).pack(side="left")
        value=ttk.Label(row,text=f"{var.get()}%");value.pack(side="right")
        def adjust(v):
            n=round(float(v));var.set(n);setattr(cfg,prop,n);value.configure(text=f"{n}%");render()
        scale=ttk.Scale(right,from_=low,to=high,variable=var,command=adjust)
        placement_sliders[prop]=(var,value)
        scale.pack(fill="x",pady=(0,4));scale.bind("<ButtonRelease-1>",lambda _:save());scale.bind("<KeyRelease>",lambda _:save())
    slider(tr("Непрозрачность","Opacity"),opacity,15,100,"opacity")
    slider(tr("Размер","Size"),size,10,65,"size")
    monitors=[tr("Экран игры","Game display"),tr("Другой монитор","Other display")]
    monitor=tk.StringVar(master=page,value=monitors[cfg.monitor=="other"])
    ttk.Label(right,text=tr("Монитор","Display")).pack(anchor="w",pady=(5,2))
    combo=ttk.Combobox(right,textvariable=monitor,values=monitors,state="readonly");combo.pack(fill="x")
    def change_monitor(_):
        cfg.monitor="other" if combo.current()==1 else "game";save()
    combo.bind("<<ComboboxSelected>>",change_monitor)
    langs=["English","Русский (local model)"]
    lang=tk.StringVar(master=page,value=langs[cfg.game_language=="ru"])
    ttk.Label(right,text=tr("Язык игры (OCR)","Game language (OCR)")).pack(anchor="w",pady=(8,2))
    lang_combo=ttk.Combobox(right,textvariable=lang,values=langs,state="readonly");lang_combo.pack(fill="x")
    def change_lang(_):
        cfg.game_language="ru" if lang_combo.current()==1 else "en";save(True)
    lang_combo.bind("<<ComboboxSelected>>",change_lang)
    ttk.Label(right,text=tr("Для русского OCR нужны локальные файлы модели и словаря. Ручной выбор доступен всегда.","Russian OCR needs local model and dictionary files. Manual selection always works."),style="Muted.TLabel",wraplength=340).pack(anchor="w",pady=(4,6))
    def test_overlay():
        if not library.available(cfg.selected):
            messagebox.showinfo("DBD Tracker",tr("Сначала загрузи или импортируй Classic для выбранной карты.","Download or import the Classic image for the selected map first."),parent=page);return
        controller.preview()
    ttk.Button(right,text=tr("Проверить оверлей (8 с)","Test overlay (8 s)"),style="Accent.TButton",command=test_overlay).pack(fill="x",pady=(4,0))
    ttk.Label(right,text=tr("Оверлей пропускает клики. F10 скрывает / возвращает; F9 сохраняет матч.","Clicks pass through. F10 toggles the overlay; F9 records a match."),style="Muted.TLabel",wraplength=340).pack(anchor="w",pady=(8,0))

    preview_cache={"source":None,"image":None,"photo_key":None,"photo":None}
    def render(_=None):
        canvas.delete("all")
        w,h=max(1,canvas.winfo_width()),max(1,canvas.winfo_height())
        if w<10 or h<10:return
        key=None
        if library.available(cfg.selected):
            try:
                path=library.image_path(cfg.selected);key=(path,path.stat().st_mtime_ns)
            except OSError:pass
        if key!=preview_cache["source"]:
            preview_cache.update(source=key,image=None,photo_key=None,photo=None)
            if key:
                try:
                    with Image.open(key[0]) as im:
                        image=im.convert("RGBA");image.thumbnail((840,840),Image.Resampling.LANCZOS)
                    preview_cache["image"]=image
                except OSError:preview_cache["source"]=None
        image=preview_cache["image"]
        bounds=fit_rect((0,0,w,h),image.size if image else (180,160),cfg.size,cfg.x,cfg.y)
        x,y,iw,ih=bounds
        if image:
            photo_key=(key,iw,ih,cfg.opacity)
            if preview_cache["photo_key"]!=photo_key:
                resized=image.resize((iw,ih),Image.Resampling.LANCZOS)
                resized.putalpha(resized.getchannel("A").point(lambda a:round(a*cfg.opacity/100)))
                preview_cache.update(photo_key=photo_key,photo=ImageTk.PhotoImage(resized,master=canvas))
            canvas.create_image(x,y,image=preview_cache["photo"],anchor="nw")
        else:
            canvas.create_rectangle(x,y,x+iw,y+ih,fill="#40314D",outline="#9272AB",width=1)
            canvas.create_text(x+iw/2,y+ih/2,text="12",fill="#EDE4F6")
        canvas.create_rectangle(x,y,x+iw,y+ih,outline=theme.FOCUS,dash=(3,3))
        canvas.bounds=bounds
    drag={}
    def drag_start(event):
        x,y,w,h=getattr(canvas,"bounds",(0,0,0,0))
        if x<=event.x<=x+w and y<=event.y<=y+h:drag.update(x=event.x-x,y=event.y-y)
    def drag_move(event):
        if not drag:return
        _,_,w,h=canvas.bounds
        cfg.x=max(0,min(1,(event.x-drag["x"])/max(1,canvas.winfo_width()-w)))
        cfg.y=max(0,min(1,(event.y-drag["y"])/max(1,canvas.winfo_height()-h)));render()
    def drag_end(_):
        if drag:drag.clear();save()
    canvas.bind("<Configure>",render);canvas.bind("<Button-1>",drag_start);canvas.bind("<B1-Motion>",drag_move);canvas.bind("<ButtonRelease-1>",drag_end)
    def refresh_tree(*_):
        tree.delete(*tree.get_children())
        q=normalize(query.get())
        for m in MAPS:
            if m.old and not old.get():continue
            if q and not any(q in normalize(n) for n in (*m.names,m.realm)):continue
            available=library.available(m.id)
            tree.insert("","end",iid=m.id,values=(m.label(language),tr("Готово","Ready") if available else tr("Нет","Missing")),tags=("ready",) if available else ())
        if tree.exists(cfg.selected):tree.selection_set(cfg.selected);tree.see(cfg.selected)

    def status():
        active=controller.state.current
        parts=[tr("Карт импортировано: ","Maps imported: ")+str(library.count())+"/"+str(len(MAPS))]
        if active:parts.append(tr("Текущая карта: ","Current map: ")+BY_ID[active].label(language))
        if controller.error:parts.append(tr("OCR: ","OCR: ")+controller.error)
        elif controller.suspended:parts.append(tr("Скрыт (F10)","Hidden (F10)"))
        elif cfg.enabled:parts.append(tr("Ожидание / активен","Waiting / active"))
        else:parts.append(tr("Выключен","Disabled"))
        info.set("  ·  ".join(parts))
    query.trace_add("write",refresh_tree);tree.bind("<<TreeviewSelect>>",select_map)
    controller.listeners.append(status)
    page.bind("<Destroy>",lambda e:controller.listeners.remove(status) if e.widget is page and status in controller.listeners else None,add="+")
    bind_scrollwheel(side_canvas,right)
    def refresh_layout():
        for prop,(var,label) in placement_sliders.items():
            n=getattr(cfg,prop);var.set(n);label.configure(text=f"{n}%")
        render()
    page.refresh_layout=refresh_layout
    refresh_tree();status()
    return page
