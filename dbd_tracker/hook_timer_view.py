"""Settings and one-time HUD calibration. No captured screenshot is saved."""
import sys
import time
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from PIL import Image,ImageTk
from dbd_tracker.hook_timers import HudProfile,ROLES,core_box,suggested_profile,adjust_box,builtin_references,observe_icon,classify_observation,timer_face,FADE_SECONDS,TimerFace
from dbd_tracker.hook_timer_window import draw_slot
from dbd_tracker.hook_stage import HookFace, bar_box, read_hook_bar
from dbd_tracker import desktop_theme as theme
from dbd_tracker.ui_controls import VisibleRefresh,bind_scrollwheel

def calibrate_dialog(parent,controller,role,shot,language,on_saved):
    tr=lambda ru,en:ru if language=="ru" else en
    top=tk.Toplevel(parent);top.title(tr("Калибровка HUD","HUD calibration"));top.transient(parent.winfo_toplevel())
    w,h=shot.size
    ratio=min(900/w, max(180,parent.winfo_screenheight()*.53)/h,1)
    dw,dh=max(1,round(w*ratio)),max(1,round(h*ratio))
    ttk.Label(top,padding=(12,8),text=tr(
        "Перетащи рамку за середину, растяни за края или углы. Четыре круга должны точно совпадать с портретами.",
        "Drag the frame from its centre; resize using the edges or corners. Align all four circles with the portraits."),
        wraplength=dw).pack(anchor="w")
    canvas=tk.Canvas(top,bg=theme.BG,width=dw,height=dh,highlightthickness=0)
    canvas.pack(padx=12)
    canvas.photo=ImageTk.PhotoImage(shot.resize((dw,dh),Image.Resampling.LANCZOS),master=top)
    canvas.create_image(0,0,image=canvas.photo,anchor="nw")
    role_profile=controller.settings.profiles.get(role) or suggested_profile()
    bounds=list(role_profile.box((0,0,w,h)))
    drag={}
    labels={"hooked":tr("Крюк","Hooked"),"free":tr("Портрет","Portrait"),
            "downed":tr("На земле","Downed"),"carried":tr("На плече","Carried"),"dead":tr("Выбыл","Out")}
    alignment=tk.StringVar(master=top)
    def hit_handle(px,py):
        x0,y0,x1,y1=[v*ratio for v in bounds]
        e=7
        horizontal="w" if abs(px-x0)<=e else "e" if abs(px-x1)<=e else ""
        vertical="n" if abs(py-y0)<=e else "s" if abs(py-y1)<=e else ""
        if x0-e<=px<=x1+e and y0-e<=py<=y1+e:
            return vertical+horizontal or "move"
        return ""
    cursors={"move":"fleur","w":"sb_h_double_arrow","e":"sb_h_double_arrow",
             "n":"sb_v_double_arrow","s":"sb_v_double_arrow","nw":"sizing","ne":"sizing","sw":"sizing","se":"sizing"}
    def hover(e):
        if not drag:
            try:canvas.configure(cursor=cursors.get(hit_handle(e.x,e.y),""))
            except tk.TclError:canvas.configure(cursor="")
    def redraw():
        canvas.delete("guide")
        x0,y0,x1,y1=[v*ratio for v in bounds]
        canvas.create_rectangle(x0,y0,x1,y1,outline="#ddaafa",width=2,tags="guide")
        try:p=HudProfile.from_box(bounds,w,h)
        except ValueError:return
        states=[]
        refs=builtin_references()
        for i,(x,y,d) in enumerate(p.centres((0,0,w,h)),1):
            name,_=classify_observation(observe_icon(shot.crop(core_box((x,y,d)))),refs)
            reading=read_hook_bar(shot.crop(bar_box((x,y,d)))) if name=="hooked" else None
            if name=="hooked":
                canvas.create_rectangle(*(v*ratio for v in bar_box((x,y,d))),outline="#ed7777",dash=(3,2),tags="guide")
            states.append(str(i)+": "+labels.get(name,tr("Неясно","Unknown"))+
                          (f" · {round(reading.fraction*100)}%" if reading else ""))
            x*=ratio;y*=ratio;d*=ratio
            color="#f4c84d" if name=="hooked" else "#ddaafa"
            canvas.create_oval(x-d/2,y-d/2,x+d/2,y+d/2,outline=color,width=2,tags="guide")
            canvas.create_text(x+d*.72,y,text=str(i),fill="#ffffff",font=("Segoe UI",11,"bold"),tags="guide")
        for x,y in ((x0,y0),((x0+x1)/2,y0),(x1,y0),(x0,(y0+y1)/2),(x1,(y0+y1)/2),
                    (x0,y1),((x0+x1)/2,y1),(x1,y1)):
            canvas.create_rectangle(x-4,y-4,x+4,y+4,fill="#ddaafa",outline="#342144",tags="guide")
        alignment.set("  ·  ".join(states))
    def press(e):
        handle=hit_handle(e.x,e.y)
        if handle:drag.update(start=(e.x,e.y),box=tuple(bounds),handle=handle)
    def move(e):
        if "start" not in drag:return
        x,y=drag["start"]
        bounds[:]=adjust_box(drag["box"],drag["handle"],(e.x-x)/ratio,(e.y-y)/ratio,w,h)
        redraw()
    def release(e):
        move(e);drag.clear();hover(e)
    canvas.bind("<Motion>",hover)
    canvas.bind("<Button-1>",press);canvas.bind("<B1-Motion>",move);canvas.bind("<ButtonRelease-1>",release)
    redraw()
    ttk.Label(top,padding=(12,8),textvariable=alignment,wraplength=dw).pack(anchor="w")
    ttk.Label(top,padding=(12,0),text=tr("Состояния определяются автоматически. Выбирать или обучать их не нужно.",
        "States are recognized automatically. No labeling or training is needed."),wraplength=dw,style="Muted.TLabel").pack(anchor="w")
    footer=ttk.Frame(top,padding=12);footer.pack(fill="x")
    def close():
        controller.calibrating=False
        try:top.grab_release()
        except tk.TclError:pass
        top.destroy()
    def save():
        try:
            profile=HudProfile.from_box(bounds,w,h)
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
    ttk.Label(page,text=tr("Таймеры HUD","HUD timers"),style="Heading.TLabel").pack(anchor="w")
    row=ttk.Frame(page);row.pack(fill="x",pady=(8,10))
    ds=tk.BooleanVar(master=page,value=cfg.ds);endurance=tk.BooleanVar(master=page,value=cfg.endurance)
    revive=tk.BooleanVar(master=page,value=cfg.revive_endurance)
    hook_stage=tk.BooleanVar(master=page,value=cfg.hook_stage)
    def save(reset=False):
        cfg.ds=ds.get();cfg.endurance=endurance.get();cfg.revive_endurance=revive.get();cfg.hook_stage=hook_stage.get()
        revive_toggle.configure(state="normal" if cfg.endurance else "disabled")
        controller.save(reset)
    ttk.Checkbutton(row,text=tr("Воля к жизни (Решающий удар) · 60 с","Will to Live (Decisive Strike) · 60s"),variable=ds,command=lambda:save(True)).pack(side="left")
    ttk.Checkbutton(row,text=tr("Стойкость · 10 с","Endurance · 10s"),variable=endurance,command=lambda:save(True)).pack(side="left",padx=(12,0))
    revive_toggle=ttk.Checkbutton(page,text=tr("Стойкость после подъёма с земли · до 10 с","Endurance after recovery · up to 10s"),
                                  variable=revive,command=lambda:save(True))
    revive_toggle.pack(anchor="w",pady=(0,5))
    if not cfg.endurance:revive_toggle.configure(state="disabled")
    ttk.Checkbutton(page,text=tr("Таймер стадии крюка · по полоске HUD","Hook stage timer · from HUD bar"),
                    variable=hook_stage,command=lambda:save(True)).pack(anchor="w",pady=(0,5))
    ttk.Label(page,text=tr("Отсчёты приблизительные. Крюк: ‖ означает предполагаемую паузу, число показывает остаток при обычной скорости; скрытый HUD не считывается. Функция экспериментальная; одобрения BHVR нет.",
        "Countdowns are estimates. Hook: ‖ indicates an inferred pause, with remaining normal-speed seconds; hidden HUD is not read. Experimental; not approved by BHVR."),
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
    role=tk.StringVar(master=page,value=role_names[0])
    combo=ttk.Combobox(left,textvariable=role,values=role_names,state="readonly");combo.pack(fill="x",pady=(6,4));combo.current(0)
    info=tk.StringVar(master=page);progress=tk.StringVar(master=page)
    def current_role():return ROLES[max(0,combo.current())]
    def refresh():
        p=cfg.profiles.get(current_role())
        info.set(tr("Расположение: ","Placement: ")+(tr("сохранено","saved") if p else tr("автоматический поиск","automatic detection"))+
                 (" · "+tr("Распознавание встроено","Detection built in") if builtin_references() else ""))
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
    capture_job=[None]
    def capture():
        if sys.platform!="win32":messagebox.showinfo("DBD Tracker",tr("Захват доступен только в Windows.","Capture is available on Windows only."),parent=page);return
        chosen=current_role();controller.calibrating=True;controller.finish_match()
        capture_btn.configure(state="disabled");file_btn.configure(state="disabled")
        progress.set(tr("Переключись в игру. Снимок через 3 секунды.","Switch to DBD. Capture in 3 seconds."))
        def read():
            capture_job[0]=None
            try:
                game=controller.find_window()
                if game is None or controller.capture_broker is None:raise RuntimeError(tr("Свежий кадр DBD недоступен.","No fresh DBD frame available."))
                im=controller.capture_broker.calibration_image(game)
                if controller.find_window()!=game:raise RuntimeError(tr("Окно изменилось.","Game window changed."))
                page.winfo_toplevel().deiconify();open_shot(im,chosen)
            except Exception as exc:unlock();messagebox.showerror("DBD Tracker",str(exc),parent=page)
        capture_job[0]=page.after(3000,read)
    buttons=ttk.Frame(left);buttons.pack(fill="x",pady=(2,4))
    capture_btn=ttk.Button(buttons,text=tr("Снимок HUD (3 с)","Capture HUD (3s)"),style="Accent.TButton",command=capture);capture_btn.pack(side="left")
    file_btn=ttk.Button(buttons,text=tr("Из файла","From file"),command=from_file);file_btn.pack(side="left",padx=6)
    ttk.Label(left,textvariable=progress,style="Muted.TLabel",wraplength=400).pack(anchor="w")
    ttk.Label(left,text=tr("Один раз совмести четыре круга с портретами для каждой роли. Распознавание уже встроено. Снимки не сохраняются.",
        "Align the four circles with the portraits once per role. Detection is built in. Screenshots are not stored."),
        style="Muted.TLabel",wraplength=400).pack(anchor="w",pady=(4,8))
    ttk.Label(left,text=tr("Выбор профиля в игре","In-game profile selection")).pack(anchor="w")
    profile_values=[tr("Автоматически","Automatic"),*role_names]
    profile_combo=ttk.Combobox(left,state="readonly",values=profile_values);profile_combo.pack(fill="x",pady=(4,8))
    profile_combo.current(("auto",*ROLES).index(cfg.profile_mode))
    def mode(_):
        cfg.profile_mode=("auto",*ROLES)[profile_combo.current()];save(True)
    profile_combo.bind("<<ComboboxSelected>>",mode)
    placement_sliders={}
    for label,prop,lo,hi in ((tr("Поправка времени (с)","Timing offset (s)"),"delay",-2,4),
                             (tr("Размер (%)","Size (%)"),"scale",70,130),(tr("Непрозрачность (%)","Opacity (%)"),"opacity",30,100)):
        r=ttk.Frame(left);r.pack(fill="x",pady=(2,0))
        ttk.Label(r,text=label).pack(side="left")
        value=ttk.Label(r,text=str(getattr(cfg,prop)));value.pack(side="right")
        def change(v,prop=prop,value=value):
            n=round(float(v),1) if prop=="delay" else round(float(v));setattr(cfg,prop,n);value.configure(text=str(n))
        slider=ttk.Scale(left,from_=lo,to=hi,command=change);slider.set(getattr(cfg,prop));slider.pack(fill="x")
        placement_sliders[prop]=(slider,value)
        slider.bind("<ButtonRelease-1>",lambda _:save());slider.bind("<KeyRelease>",lambda _:save())
    ttk.Label(left,text=tr("0 = момент изменения HUD. Плюс сдвигает отсчёт позже, минус раньше.","0 = HUD transition. Positive starts later, negative earlier."),style="Muted.TLabel",wraplength=400).pack(anchor="w",pady=(4,0))
    status=tk.StringVar(master=page)
    ttk.Label(left,textvariable=status,style="Muted.TLabel",wraplength=400).pack(anchor="w",pady=(6,0))
    ttk.Label(right,text=tr("Предпросмотр","Preview"),style="Section.TLabel").pack(anchor="w")
    canvas=tk.Canvas(right,bg="#101013",height=225,highlightthickness=1,highlightbackground=theme.LINE)
    canvas.pack(fill="x",pady=(5,6))
    preview=[None,0.]
    preview_key=[None]
    preview_kind=tk.StringVar(master=page,value="hook" if cfg.hook_stage and not (cfg.ds or cfg.endurance) else "protection")
    def demo(index):
        preview[:]=[index,time.monotonic()]
        if not controller.blocked():controller.preview(index,current_role(),hook=preview_kind.get()=="hook")
        page.refresh_loop.cancel();page.refresh_loop.wake()
    kind=ttk.Frame(right);kind.pack(fill="x",pady=(0,4))
    ttk.Radiobutton(kind,text=tr("Защита","Protection"),variable=preview_kind,value="protection").pack(side="left")
    ttk.Radiobutton(kind,text=tr("Крюк","Hook"),variable=preview_kind,value="hook").pack(side="left",padx=8)
    test=ttk.Frame(right);test.pack(fill="x")
    for i in range(4):ttk.Button(test,text=str(i+1),width=3,command=lambda i=i:demo(i)).pack(side="left",padx=(0,4))
    ttk.Label(right,text=tr("Нажми номер слота для теста. F10 скрывает оба модуля, F9 сбрасывает таймеры.",
        "Select a slot to test it. F10 hides both modules; F9 resets timers."),style="Muted.TLabel",wraplength=280).pack(anchor="w",pady=(6,0))
    def render():
        elapsed=time.monotonic()-preview[1]
        animated=preview[0] is not None and elapsed<8+FADE_SECONDS
        # Idle canvas is static. Only redraw when the visual state changes.
        key=(preview[0],round(elapsed*12),cfg.scale,preview_kind.get()) if animated else ("idle",)
        if preview_key[0]!=key:
            preview_key[0]=key
            canvas.delete("all")
            for i in range(4):
                x,y,d=120,29+54*i,42
                canvas.create_oval(x-d/2,y-d/2,x+d/2,y+d/2,fill="#34363c",outline="#62646c")
                canvas.create_oval(x-6,y-12,x+6,y,fill="#8b8e99",outline="")
                canvas.create_arc(x-14,y-2,x+14,y+22,start=0,extent=180,fill="#8b8e99",outline="")
                canvas.create_text(x+36,y,text=str(i+1),fill="#a9acb4",anchor="w")
                if animated and preview[0]==i:
                    if preview_kind.get()=="hook":
                        remaining=36-min(elapsed,4)
                        # Native-style bar only in the demo; the live overlay
                        # draws the capsule, not a second progress bar.
                        for a,b,f in ((.73,1.35,1.),(1.39,2.01,remaining/70)):
                            canvas.create_rectangle(x+d*a,y+d*.30,x+d*b,y+d*.42,fill="#393338",outline="")
                            canvas.create_rectangle(x+d*a,y+d*.30,x+d*(a+(b-a)*f),y+d*.42,fill="#b95053",outline="")
                        draw_slot(canvas,x,y,d,None,None,cfg.scale,now=time.monotonic(),
                                  hook=HookFace(1,remaining,elapsed>=4,elapsed<4,remaining/70))
                    else:
                        draw_slot(canvas,x,y,d,timer_face(48-elapsed) if elapsed<8 else TimerFace(40.,max(0.,1+(8-elapsed)/FADE_SECONDS)),
                                  timer_face(8-elapsed),cfg.scale,now=time.monotonic())
        labels={"disabled":tr("Таймеры выключены","Timers disabled"),"calibrate":tr("Настрой расположение HUD","Calibrate HUD placement"),
                "missing_signatures":tr("Не найдена база распознавания","Missing detection signatures"),"discovering":tr("Поиск HUD в игре","Searching for in-game HUD"),"suspended":tr("Оверлей скрыт (F10)","Overlay hidden (F10)"),"tracking":tr("HUD отслеживается","Tracking HUD"),"waiting":tr("Ожидание окна DBD","Waiting for DBD")}
        live=controller.last_states.get(controller.active or current_role(),())
        active_labels={"free":tr("портрет","portrait"),"hooked":tr("крюк","hook"),"downed":tr("на земле","downed"),"carried":tr("на плече","carried"),"dead":tr("выбыл","out"),"injured":tr("ранен","injured"),"escaped":tr("сбежал","escaped"),"sacrificed":tr("жертва","sacrificed")}
        details=" · ".join(f"{i+1}: {active_labels.get(name,'?')}" for i,name in enumerate(live))
        status.set(controller.error or (labels.get(controller.status,"")+(("\n"+details) if controller.status=="tracking" else "")))
        return 80 if animated else 500
    def destroy(e):
        if e.widget is page:
            controller.calibrating=False
            if capture_job[0] is not None:
                try:page.after_cancel(capture_job[0])
                except tk.TclError:pass
    page.bind("<Destroy>",destroy,add="+")
    bind_scrollwheel(left_canvas,left)
    def refresh_layout():
        refresh()
        for prop,(slider,value) in placement_sliders.items():
            n=getattr(cfg,prop);slider.set(n);value.configure(text=str(n))
    page.refresh_layout=refresh_layout
    refresh();page.refresh_loop=VisibleRefresh(page,render)
    return page
