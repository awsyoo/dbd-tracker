"""Tk workspace for the six independent SVG calibrations."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageOps

from dbd_tracker.template_calibration import TEMPLATES, template, bounds, placement, initial_placement, hud_auxiliary_shapes


class CalibrationPage(ttk.Frame):
    def __init__(self,parent,store,capture,on_changed,language,model_folder=None,game_language=lambda:"en"):
        super().__init__(parent,padding=12)
        self.store=store;self.capture=capture;self.on_changed=on_changed
        self.ru=language=="ru";self.model_folder=model_folder;self.game_language=game_language
        self.image=None;self.photo=None;self.draw_scale=1.;self.offset=(0,0)
        self.name=next(iter(TEMPLATES));self.transform=None;self.drag=None;self.offsets={};self.individual=tk.BooleanVar(master=self,value=False)
        self.capture_job=None
        self.label=tk.StringVar(master=self);self.status=tk.StringVar(master=self)
        self.size_text=tk.StringVar(master=self)
        self.scale=tk.DoubleVar(master=self,value=100.)
        self.syncing=False
        ttk.Label(self,text=self.t("Калибровка","Calibration"),font=("Segoe UI",18,"bold")).pack(anchor="w")
        ttk.Label(self,text=self.t(
            "Выберите этап игры, загрузите его снимок и совместите весь шаблон. Без сохранённой калибровки модуль выключен.",
            "Choose a game stage, load a screenshot and align the whole template. Unsaved modules stay disabled."),
            wraplength=760).pack(anchor="w",pady=(2,10))
        top=ttk.Frame(self);top.pack(fill="x")
        self.select=ttk.Combobox(top,textvariable=self.label,state="readonly",width=37)
        self.select.pack(side="left",fill="x",expand=True)
        self.select.bind("<<ComboboxSelected>>",self.select_template)
        ttk.Button(top,text=self.t("Открыть снимок","Open screenshot"),command=self.load).pack(side="left",padx=4)
        ttk.Button(top,text=self.t("Снимок через 3 с","Capture in 3 s"),command=self.delayed_capture).pack(side="left")
        controls=ttk.Frame(self);controls.pack(fill="x",pady=6)
        ttk.Label(controls,text=self.t("Масштаб (%)","Scale (%)")).pack(side="left")
        self.spin=ttk.Spinbox(controls,from_=10,to=500,increment=1,textvariable=self.scale,width=7,command=self.scale_changed)
        self.spin.pack(side="left",padx=5)
        self.spin.bind("<Return>",lambda e:self.scale_changed())
        self.spin.bind("<FocusOut>",lambda e:self.scale_changed())
        self.individual_button=ttk.Checkbutton(controls,text=self.t("По одному нику","Move individual names"),variable=self.individual)
        self.individual_button.pack(side="left",padx=5)
        ttk.Label(controls,textvariable=self.size_text).pack(side="left",padx=8)
        ttk.Button(controls,text=self.t("Сбросить положение","Reset placement"),command=self.reset).pack(side="right")
        self.canvas=tk.Canvas(self,bg="#17191c",highlightthickness=0,width=650,height=350)
        self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<Configure>",lambda e:self.redraw())
        self.canvas.bind("<ButtonPress-1>",self.press)
        self.canvas.bind("<B1-Motion>",self.move)
        self.canvas.bind("<ButtonRelease-1>",lambda e:setattr(self,"drag",None))
        self.canvas.bind("<MouseWheel>",self.wheel)
        bottom=ttk.Frame(self);bottom.pack(fill="x",pady=(8,0))
        ttk.Button(bottom,text=self.t("Сохранить","Save"),command=self.save).pack(side="left")
        ttk.Button(bottom,text=self.t("Проверить области","Inspect crops"),command=self.preview).pack(side="left",padx=5)
        ttk.Button(bottom,text=self.t("Удалить калибровку","Clear calibration"),command=self.clear).pack(side="right")
        ttk.Label(self,textvariable=self.status,wraplength=760).pack(anchor="w",pady=(6,0))
        self.refresh()

    def t(self,ru,en):return ru if self.ru else en

    def refresh(self):
        index=list(TEMPLATES).index(self.name)
        self.select["values"]=[f"{names[0 if self.ru else 1]} · "+
            (f"{p[0]}×{p[1]}" if (p:=self.store.ready_size(name)) else self.t("не настроено","not set"))
            for name,names in TEMPLATES.items()]
        self.select.current(index)
        self.individual_button.configure(state="normal" if self.name.startswith("lobby-") else "disabled")
        self.status.set(self.store.error or self.t("Перетащите шаблон мышью. Колесо меняет общий масштаб.",
                                                "Drag the template. The wheel changes its uniform scale."))

    def select_template(self,event=None):
        self.name=list(TEMPLATES)[self.select.current()]
        self.reset(saved=True)

    def set_image(self,image):
        from dbd_tracker.calibration import size_key
        size_key(image.size)
        self.image=image.convert("RGB")
        self.size_text.set(f"{image.width} × {image.height}")
        self.reset(saved=True)

    def load(self):
        filename=filedialog.askopenfilename(parent=self,filetypes=[("Images","*.png *.jpg *.jpeg *.webp *.bmp"),("All","*.*")])
        if not filename:return
        try:
            with Image.open(filename) as im:self.set_image(im)
        except Exception as exc:messagebox.showerror("DBD Tracker",str(exc),parent=self)

    def delayed_capture(self):
        if self.capture_job:return
        toplevel=self.winfo_toplevel()
        self.status.set(self.t("Переключитесь в игру.","Switch to the game."))
        toplevel.iconify()
        def take():
            self.capture_job=None
            try:self.set_image(self.capture())
            except Exception as exc:
                toplevel.deiconify();messagebox.showerror("DBD Tracker",str(exc),parent=toplevel)
            finally:toplevel.deiconify()
        self.capture_job=self.after(3000,take)

    def reset(self,saved=False):
        if self.image is None:return
        self.offsets=self.store.offsets(self.name,self.image.size) if saved else {}
        self.individual_button.configure(state="normal" if self.name.startswith("lobby-") else "disabled")
        self.transform=(self.store.transform(self.name,self.image.size) if saved else None) or initial_placement(self.name,self.image.size)
        self.sync_scale();self.redraw()

    def sync_scale(self):
        self.syncing=True
        self.scale.set(round(self.transform[2]*100,3))
        self.syncing=False

    def resize_transform(self,new_scale):
        if not self.transform or not self.image:return
        x,y,s=self.transform;l,t,r,b=bounds(template(self.name))
        maximum=min(self.image.width/(r-l),self.image.height/(b-t))
        s2=max(.05,min(maximum,new_scale))
        cx=x+(l+r)*s/2;cy=y+(t+b)*s/2
        proposal=self.clamp(cx-(l+r)*s2/2,cy-(t+b)*s2/2,s2)
        try:placement(self.name,self.image.size,*proposal,self.offsets)
        except ValueError:self.sync_scale();return
        self.transform=proposal
        self.sync_scale();self.redraw()

    def scale_changed(self):
        if self.syncing or not self.image:return
        try:self.resize_transform(float(self.scale.get())/100)
        except (tk.TclError,ValueError):self.sync_scale()

    def wheel(self,event):
        if self.transform:self.resize_transform(self.transform[2]*(1.025 if event.delta>0 else 1/1.025))

    def clamp(self,x,y,s):
        l,t,r,b=bounds(template(self.name))
        return max(-l*s,min(x,self.image.width-r*s)),max(-t*s,min(y,self.image.height-b*s)),s

    def press(self,event):
        if not self.transform:return
        if self.name.startswith("lobby-") and self.individual.get():
            ox,oy=self.offset;px=(event.x-ox)/self.draw_scale;py=(event.y-oy)/self.draw_scale
            for shape in placement(self.name,self.image.size,*self.transform,self.offsets):
                l,t,r,b=shape.bounds
                if l<=px<=r and t<=py<=b:
                    self.drag=(event.x,event.y,shape.key,*self.offsets.get(shape.key,(0,0)));return
            self.drag=None;return
        self.drag=(event.x,event.y,*self.transform)

    def move(self,event):
        if not self.drag or not self.transform:return
        ex,ey,x,y,s=self.drag
        if isinstance(x,str):
            scale=self.transform[2]*self.draw_scale
            candidate={**self.offsets,x:(y+(event.x-ex)/scale,s+(event.y-ey)/scale)}
            try:placement(self.name,self.image.size,*self.transform,candidate)
            except ValueError:return
            self.offsets=candidate
        else:
            proposal=self.clamp(x+(event.x-ex)/self.draw_scale,y+(event.y-ey)/self.draw_scale,s)
            try:placement(self.name,self.image.size,*proposal,self.offsets)
            except ValueError:return
            self.transform=proposal
        self.redraw()

    def redraw(self):
        c=self.canvas;c.delete("all")
        if self.image is None:
            c.create_text(c.winfo_width()/2,c.winfo_height()/2,text=self.t("Загрузите снимок игры","Load a game screenshot"),fill="#d5d8da")
            return
        w,h=max(1,c.winfo_width()),max(1,c.winfo_height())
        self.draw_scale=min(w/self.image.width,h/self.image.height)
        display=tuple(max(1,round(v*self.draw_scale)) for v in self.image.size)
        ox,oy=(w-display[0])/2,(h-display[1])/2;self.offset=(ox,oy)
        # Reuse the scaled screenshot while dragging; only geometry is redrawn.
        key=(id(self.image),display)
        if getattr(self,"photo_key",None)!=key:
            self.photo=ImageTk.PhotoImage(self.image.resize(display,Image.Resampling.LANCZOS),master=c)
            self.photo_key=key
        c.create_image(ox,oy,image=self.photo,anchor="nw")
        if not self.transform:return
        x,y,s=self.transform
        def screen(a,b):return ox+a*self.draw_scale,oy+b*self.draw_scale
        shapes=placement(self.name,self.image.size,x,y,s,self.offsets)
        for item in (*shapes,*hud_auxiliary_shapes(shapes,self.image.size)):
            l,t,r,b=item.bounds
            color="#42ed99"
            if item.key.startswith("hud.nick.") or item.key in ("hud.exit","hud.hatch"):color="#41cfff"
            if ".row." in item.key:color="#ffffff"
            if ".perk." in item.key:color="#d7ff91"
            if item.kind=="polygon":
                coords=[v for a,b in zip(item.coords[::2],item.coords[1::2]) for v in screen(a,b)]
                c.create_polygon(coords,outline=color,fill="",width=2)
            else:
                method=c.create_oval if item.kind=="circle" else c.create_rectangle
                method(*screen(l,t),*screen(r,b),outline=color,width=2)

    def save(self):
        if self.image is None:return
        try:
            self.store.save_template(self.name,self.image.size,*self.transform,self.offsets)
            self.on_changed();self.refresh()
            self.status.set(self.t("Шаблон сохранён. Распознавание использует только его области.",
                                   "Template saved. Recognition uses its regions only."))
        except (OSError,ValueError) as exc:messagebox.showerror("DBD Tracker",str(exc),parent=self)

    def clear(self):
        if not self.store.configured(self.name):return
        if not messagebox.askyesno("DBD Tracker",self.t("Отключить эту калибровку?","Disable this calibration?"),parent=self):return
        try:self.store.clear_template(self.name);self.on_changed();self.refresh();self.reset()
        except (OSError,ValueError) as exc:messagebox.showerror("DBD Tracker",str(exc),parent=self)

    def preview(self):
        if self.image is None:return
        try:shapes=placement(self.name,self.image.size,*self.transform,self.offsets);shapes=(*shapes,*hud_auxiliary_shapes(shapes,self.image.size))
        except ValueError as exc:messagebox.showerror("DBD Tracker",str(exc),parent=self);return
        win=tk.Toplevel(self);win.title(self.t("Проверка областей","Crop inspection"))
        win.geometry("850x600")
        toolbar=ttk.Frame(win,padding=8);toolbar.pack(fill="x")
        status=tk.StringVar(master=win,value=self.t("Проверка выполняется только по выбранным областям.","Test uses the selected regions only."))
        ttk.Label(toolbar,textvariable=status,wraplength=550).pack(side="left",fill="x",expand=True)
        canvas=tk.Canvas(win,bg="#17191c",highlightthickness=0)
        scrollbar=ttk.Scrollbar(win,orient="vertical",command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right",fill="y");canvas.pack(fill="both",expand=True)
        content=ttk.Frame(canvas,padding=8);canvas.create_window(0,0,window=content,anchor="nw")
        content.bind("<Configure>",lambda e:canvas.configure(scrollregion=canvas.bbox("all")))
        win.photos=[];inputs=[];labels={}
        for i,shape in enumerate(shapes):
            crop=shape.crop(self.image)
            inputs.append((shape.key,crop))
            crop=ImageOps.contain(crop,(240,115))
            label=ttk.Frame(content,padding=4);label.grid(row=i//3,column=i%3,sticky="nw")
            ttk.Label(label,text=shape.key).pack(anchor="w")
            photo=ImageTk.PhotoImage(crop,master=win);win.photos.append(photo)
            ttk.Label(label,image=photo).pack(anchor="w")
            labels[shape.key]=ttk.Label(label,wraplength=240)
            labels[shape.key].pack(anchor="w")
        if self.model_folder is not None:
            import queue,threading
            messages=queue.Queue();cancel=threading.Event()
            selection=self.name
            def worker(lang):
                reader=None
                try:
                    from dbd_tracker.map_overlay import Ocr
                    from dbd_tracker.recognition.detectors.maps import read_live_banner,read_tab_banner
                    from dbd_tracker.map_catalog import BY_ID
                    from dbd_tracker.digit_counter import recognize_counter_robust
                    from dbd_tracker.timeline_hud import classify_state
                    for key,crop in inputs:
                        if cancel.is_set():break
                        if ".row." in key or ".perk." in key or ".outcome." in key:continue
                        if key.startswith("hud.portrait."):
                            # Classifiers use the portrait core, not surrounding HUD.
                            w,h=crop.size;inset=.19
                            state,confidence=classify_state(crop.crop((round(w*inset),round(h*inset),round(w*(1-inset)),round(h*(1-inset)))))
                            value=f"{state or '?'} ({confidence:.0%})"
                        elif key=="hud.generators":
                            digit=recognize_counter_robust(crop);value=str(digit) if digit is not None else "?"
                        elif key in ("hud.exit","hud.hatch"):
                            from dbd_tracker.timeline_hud import template_objective_icon
                            value=("OK" if template_objective_icon(crop,key.split(".")[-1]) else "?")
                        else:
                            if reader is None:
                                effective=lang if lang!="ru" or (self.model_folder/"cyrillic.onnx").is_file() else "en"
                                reader=Ocr(self.model_folder,effective)
                            if selection in ("map-intro","map-tab"):
                                fn=read_live_banner if selection=="map-intro" else read_tab_banner
                                map_id,*_=fn(reader.read_banner,crop)
                                value=BY_ID[map_id].label("ru" if self.ru else "en") if map_id else "?"
                            else:
                                value=" | ".join(f"{text} ({confidence:.0%})" for text,confidence in reader.read(crop)) or "?"
                        messages.put((key,value))
                except Exception as exc:messages.put((None,str(exc)))
                finally:
                    native=getattr(getattr(reader,"engine",None),"worker",None)
                    if native is not None:native.close()
                    messages.put((None,None))
            pending=[None]
            def poll():
                pending[0]=None
                while True:
                    try:key,value=messages.get_nowait()
                    except queue.Empty:break
                    if key is None:
                        if value is None:
                            if status.get()==self.t("Распознавание…","Recognizing…"):
                                status.set(self.t("Проверка завершена.","Test complete."))
                            run.configure(state="normal");return
                        status.set(value)
                    else:labels[key].configure(text=value)
                pending[0]=win.after(100,poll)
            def test():
                status.set(self.t("Распознавание…","Recognizing…"))
                run.configure(state="disabled")
                threading.Thread(target=worker,args=(self.game_language(),),daemon=True).start()
                poll()
            def close():
                cancel.set()
                if pending[0] is not None:win.after_cancel(pending[0])
                win.destroy()
            run=ttk.Button(toolbar,text=self.t("Проверить распознавание","Test recognition"),command=test)
            run.pack(side="right")
            win.protocol("WM_DELETE_WINDOW",close)

    def destroy(self):
        if self.capture_job:
            self.after_cancel(self.capture_job)
            self.capture_job=None
        super().destroy()
