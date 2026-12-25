"""Settings and one-time HUD calibration. No captured screenshot is saved."""
import sys
import time
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from PIL import Image,ImageTk
from hook_timers import HudProfile,STATES,ROLES,core_box
from hook_timer_window import draw_slot
import desktop_theme as theme

def calibrate_dialog(parent,controller,role,shot,language,on_saved):
    tr=lambda ru,en:ru if language=="ru" else en
    top=tk.Toplevel(parent);top.title(tr("Калибровка HUD","HUD calibration"));top.transient(parent.winfo_toplevel())
    w,h=shot.size
    ratio=min(900/w, max(180,parent.winfo_screenheight()*.53)/h,1)
    dw,dh=max(1,round(w*ratio)),max(1,round(h*ratio))
    ttk.Label(top,padding=(12,8),text=tr(
        "Обведи четыре портрета одним прямоугольником: от верхнего края первого до нижнего края четвёртого. Не захватывай ники.",
        "Drag a rectangle around all four portraits, from the first top edge to the last bottom edge. Exclude names."),
        wraplength=dw).pack(anchor="w")
    canvas=tk.Canvas(top,bg=theme.BG,width=dw,height=dh,highlightthickness=0)
    canvas.pack(padx=12)
    canvas.photo=ImageTk.PhotoImage(shot.resize((dw,dh),Image.Resampling.LANCZOS),master=top)
    canvas.create_image(0,0,image=canvas.photo,anchor="nw")
    role_profile=controller.settings.profiles.get(role)
    if role_profile:bounds=list(role_profile.box((0,0,w,h)))
    else:
        diameter=h*.045;x=w*.035;y=h*.34;pitch=h*.075
        bounds=[x,y,x+diameter,y+diameter+3*pitch]
    drag={}
    def redraw():
        canvas.delete("guide")
        x0,y0,x1,y1=[v*ratio for v in bounds]
        canvas.create_rectangle(x0,y0,x1,y1,outline="#ddaafa",width=2,tags="guide")
        try:p=HudProfile.from_box(bounds,w,h)
        except ValueError:return
        for i,(x,y,d) in enumerate(p.centres((0,0,w,h)),1):
            x*=ratio;y*=ratio;d*=ratio
            canvas.create_oval(x-d/2,y-d/2,x+d/2,y+d/2,outline="#ddaafa",width=2,tags="guide")
            canvas.create_text(x+d*.72,y,text=str(i),fill="#ffffff",font=("Segoe UI",11,"bold"),tags="guide")
    def press(e):
        drag["start"]=(e.x,e.y)
    def move(e):
        if "start" not in drag:return
        x,y=drag["start"];bounds[:]=[max(0,min(x,e.x))/ratio,max(0,min(y,e.y))/ratio,
                                   min(dw,max(x,e.x))/ratio,min(dh,max(y,e.y))/ratio]
        redraw()
    def release(e):
        move(e);drag.clear()
    canvas.bind("<Button-1>",press);canvas.bind("<B1-Motion>",move);canvas.bind("<ButtonRelease-1>",release)
    redraw()
    ttk.Label(top,padding=(12,8),text=tr("Отметь достоверные состояния для обучения. Неясные оставь пропущенными. Образец «На крюке» обязателен для автоопределения.",
        "Label only certain states to teach detection. Skip uncertain rows. A Hooked sample is required for automatic detection."),wraplength=dw).pack(anchor="w")
    row=ttk.Frame(top,padding=(12,0));row.pack(fill="x")
    choices=[tr("Пропустить","Skip"),tr("Свободен","Free / portrait"),tr("На крюке","Hooked"),tr("На земле","Downed"),tr("На плече","Carried"),tr("Погиб / выбыл","Dead / out")]
    combos=[]
    for i in range(4):
        col=ttk.Frame(row);col.pack(side="left",fill="x",expand=True,padx=(0,5))
        ttk.Label(col,text=str(i+1)).pack(anchor="w")
        combo=ttk.Combobox(col,state="readonly",values=choices,width=14);combo.pack(fill="x");combo.current(0);combos.append(combo)
    footer=ttk.Frame(top,padding=12);footer.pack(fill="x")
    def close():
        controller.calibrating=False
        try:top.grab_release()
        except tk.TclError:pass
        top.destroy()
    def save():
        try:
            profile=HudProfile.from_box(bounds,w,h)
            for index,combo in enumerate(combos):
                value=combo.current()
                if value>0:
                    controller.settings.add_sample(STATES[value-1],shot.crop(core_box(profile.centres((0,0,w,h))[index])))
            controller.settings.profiles[role]=profile
            controller.save(True);on_saved();close()
        except (ValueError,OSError) as exc:messagebox.showerror("DBD Tracker",str(exc),parent=top)
    ttk.Button(footer,text=tr("Отмена","Cancel"),command=close).pack(side="right")
    ttk.Button(footer,text=tr("Сохранить калибровку","Save calibration"),style="Accent.TButton",command=save).pack(side="right",padx=(0,8))
    top.protocol("WM_DELETE_WINDOW",close)
    top.update_idletasks();top.lift();top.grab_set()

def open_timers(parent,controller,language):
    tr=lambda ru,en:ru if language=="ru" else en
    page=ttk.Frame(parent,padding=(16,12));cfg=controller.settings
    ttk.Label(page,text=tr("Таймеры после снятия с крюка","Unhook timers"),style="Section.TLabel").pack(anchor="w")
    row=ttk.Frame(page);row.pack(fill="x",pady=(8,10))
    ds=tk.BooleanVar(value=cfg.ds);endurance=tk.BooleanVar(value=cfg.endurance)
    def save(reset=False):
        cfg.ds=ds.get();cfg.endurance=endurance.get();controller.save(reset)
    ttk.Checkbutton(row,text=tr("Воля к жизни (Решающий удар) · 60 с","Will to Live (Decisive Strike) · 60s"),variable=ds,command=lambda:save(True)).pack(side="left")
    ttk.Checkbutton(row,text=tr("Стойкость · 10 с","Endurance · 10s"),variable=endurance,command=lambda:save(True)).pack(side="left",padx=(12,0))
    ttk.Label(page,text=tr("Отсчёт показывает возможное время эффекта, а не наличие перка. Функция экспериментальная; одобрения BHVR нет.",
        "Countdowns estimate a possible duration, not whether a perk is equipped. Experimental; not approved by BHVR."),
        style="Muted.TLabel",wraplength=760).pack(anchor="w",pady=(0,8))
    body=ttk.Frame(page);body.pack(fill="both",expand=True)
    left_area=ttk.Frame(body);left_area.pack(side="left",fill="both",expand=True,padx=(0,16))
    right=ttk.Frame(body,width=300);right.pack(side="right",fill="both");right.pack_propagate(False)
    scroll=ttk.Scrollbar(left_area);scroll.pack(side="right",fill="y")
    left_canvas=tk.Canvas(left_area,bg=theme.BG,highlightthickness=0,yscrollcommand=scroll.set)
    left_canvas.pack(side="left",fill="both",expand=True);scroll.configure(command=left_canvas.yview)
    left=ttk.Frame(left_canvas);left_id=left_canvas.create_window((0,0),window=left,anchor="nw")
    left.bind("<Configure>",lambda _:left_canvas.configure(scrollregion=left_canvas.bbox("all")))
    left_canvas.bind("<Configure>",lambda e:left_canvas.itemconfigure(left_id,width=e.width))
    ttk.Label(left,text=tr("Калибровка HUD","HUD calibration"),style="Section.TLabel").pack(anchor="w")
    role_names=[tr("Убийца","Killer"),tr("Выживший","Survivor")]
    role=tk.StringVar(value=role_names[0])
    combo=ttk.Combobox(left,textvariable=role,values=role_names,state="readonly");combo.pack(fill="x",pady=(6,4));combo.current(0)
    info=tk.StringVar();progress=tk.StringVar()
    def current_role():return ROLES[max(0,combo.current())]
    def refresh():
        p=cfg.profiles.get(current_role());refs=cfg.references
        info.set(tr("Расположение: ","Placement: ")+(tr("сохранено","saved") if p else tr("не настроено","not calibrated"))+
                 " · "+tr("Крюк: ","Hook: ")+str(len(refs["hooked"]))+" · "+tr("Портреты: ","Portraits: ")+str(len(refs["free"])))
    combo.bind("<<ComboboxSelected>>",lambda _:refresh())
    ttk.Label(left,textvariable=info,style="Muted.TLabel",wraplength=400).pack(anchor="w",pady=(0,4))
    def unlock():
        controller.calibrating=False;progress.set("");capture_btn.configure(state="normal");file_btn.configure(state="normal")
    def open_shot(image,chosen):
        progress.set("");capture_btn.configure(state="normal");file_btn.configure(state="normal")
        calibrate_dialog(page,controller,chosen,image,language,refresh)
    def from_file():
        path=filedialog.askopenfilename(parent=page,filetypes=[(tr("Снимки экрана","Screenshots"),"*.png *.jpg *.jpeg *.webp")])
        if not path:return
        try:
            with Image.open(path) as im:
                if im.width*im.height>25_000_000:raise ValueError("Image too large")
                shot=im.convert("RGB")
            controller.calibrating=True;controller.finish_match();open_shot(shot,current_role())
        except Exception as exc:unlock();messagebox.showerror("DBD Tracker",str(exc),parent=page)
    def capture():
        if sys.platform!="win32":messagebox.showinfo("DBD Tracker",tr("Захват доступен только в Windows.","Capture is available on Windows only."),parent=page);return
        chosen=current_role();controller.calibrating=True;controller.finish_match()
        capture_btn.configure(state="disabled");file_btn.configure(state="disabled")
        progress.set(tr("Переключись в игру. Снимок через 3 секунды.","Switch to DBD. Capture in 3 seconds."))
        def read():
            try:
                from PIL import ImageGrab
                game=controller.find_window()
                if game is None:raise RuntimeError(tr("Окно DBD не активно.","DBD is not in the foreground."))
                im=ImageGrab.grab(bbox=game.bbox,all_screens=True)
                if controller.find_window()!=game:raise RuntimeError(tr("Окно изменилось.","Game window changed."))
                page.winfo_toplevel().deiconify();open_shot(im,chosen)
            except Exception as exc:unlock();messagebox.showerror("DBD Tracker",str(exc),parent=page)
        page.after(3000,read)
    buttons=ttk.Frame(left);buttons.pack(fill="x",pady=(2,4))
    capture_btn=ttk.Button(buttons,text=tr("Снимок HUD (3 с)","Capture HUD (3s)"),style="Accent.TButton",command=capture);capture_btn.pack(side="left")
    file_btn=ttk.Button(buttons,text=tr("Из файла","From file"),command=from_file);file_btn.pack(side="left",padx=6)
    ttk.Label(left,textvariable=progress,style="Muted.TLabel",wraplength=400).pack(anchor="w")
    ttk.Label(left,text=tr("Один раз обведи портреты для каждой роли. Для запуска автоопределения сохрани хотя бы один образец крюка; добавь образцы свободного, лежащего, переносимого и погибшего для точности. Снимки не сохраняются.",
        "Outline portraits once per role. Save at least one hooked example, and add free, downed, carried and dead examples for accuracy. Screenshots are not stored."),
        style="Muted.TLabel",wraplength=400).pack(anchor="w",pady=(4,8))
    ttk.Label(left,text=tr("Выбор профиля в игре","In-game profile selection")).pack(anchor="w")
    profile_values=[tr("Автоматически","Automatic"),*role_names]
    profile_combo=ttk.Combobox(left,state="readonly",values=profile_values);profile_combo.pack(fill="x",pady=(4,8))
    profile_combo.current(("auto",*ROLES).index(cfg.profile_mode))
    def mode(_):
        cfg.profile_mode=("auto",*ROLES)[profile_combo.current()];save(True)
    profile_combo.bind("<<ComboboxSelected>>",mode)
    for label,prop,lo,hi in ((tr("Задержка (с)","Start delay (s)"),"delay",0,4),
                             (tr("Размер (%)","Size (%)"),"scale",70,130),(tr("Непрозрачность (%)","Opacity (%)"),"opacity",30,100)):
        r=ttk.Frame(left);r.pack(fill="x",pady=(2,0))
        ttk.Label(r,text=label).pack(side="left")
        value=ttk.Label(r,text=str(getattr(cfg,prop)));value.pack(side="right")
        def change(v,prop=prop,value=value):
            n=round(float(v),1) if prop=="delay" else round(float(v));setattr(cfg,prop,n);value.configure(text=str(n))
        slider=ttk.Scale(left,from_=lo,to=hi,command=change);slider.set(getattr(cfg,prop));slider.pack(fill="x")
        slider.bind("<ButtonRelease-1>",lambda _:save());slider.bind("<KeyRelease>",lambda _:save())
    status=tk.StringVar()
    ttk.Label(left,textvariable=status,style="Muted.TLabel",wraplength=400).pack(anchor="w",pady=(6,0))
    ttk.Label(right,text=tr("Предпросмотр","Preview"),style="Section.TLabel").pack(anchor="w")
    canvas=tk.Canvas(right,bg="#101013",height=225,highlightthickness=1,highlightbackground=theme.LINE)
    canvas.pack(fill="x",pady=(5,6))
    preview=[None,0.]
    preview_job=[None]
    def demo(index):
        preview[:]=[index,time.monotonic()]
        if cfg.profiles.get(current_role()) and not controller.blocked():controller.preview(index,current_role())
    test=ttk.Frame(right);test.pack(fill="x")
    for i in range(4):ttk.Button(test,text=str(i+1),width=3,command=lambda i=i:demo(i)).pack(side="left",padx=(0,4))
    ttk.Label(right,text=tr("Нажми номер слота для теста. F10 скрывает оба модуля, F9 сбрасывает таймеры.",
        "Select a slot to test it. F10 hides both modules; F9 resets timers."),style="Muted.TLabel",wraplength=280).pack(anchor="w",pady=(6,0))
    def render():
        if not page.winfo_ismapped():
            preview_job[0]=page.after(250,render);return
        canvas.delete("all")
        for i in range(4):
            x,y,d=120,29+54*i,42
            canvas.create_oval(x-d/2,y-d/2,x+d/2,y+d/2,fill="#34363c",outline="#62646c")
            canvas.create_oval(x-6,y-12,x+6,y,fill="#8b8e99",outline="")
            canvas.create_arc(x-14,y-2,x+14,y+22,start=0,extent=180,fill="#8b8e99",outline="")
            canvas.create_text(x+36,y,text=str(i+1),fill="#a9acb4",anchor="w")
            if preview[0]==i:
                elapsed=time.monotonic()-preview[1]
                if elapsed<8:
                    draw_slot(canvas,x,y,d,48-elapsed,8-elapsed,cfg.scale)
        labels={"disabled":tr("Таймеры выключены","Timers disabled"),"calibrate":tr("Настрой расположение HUD","Calibrate HUD placement"),
                "sample":tr("Нужен образец крюка","Hook sample required"),"tracking":tr("HUD отслеживается","Tracking HUD"),"waiting":tr("Ожидание окна DBD","Waiting for DBD")}
        status.set(controller.error or labels.get(controller.status,""))
        preview_job[0]=page.after(80,render)
    def destroy(e):
        if e.widget is page:
            controller.calibrating=False
            if preview_job[0] is not None:
                try:page.after_cancel(preview_job[0])
                except tk.TclError:pass
    page.bind("<Destroy>",destroy,add="+")
    refresh();render()
    return page
