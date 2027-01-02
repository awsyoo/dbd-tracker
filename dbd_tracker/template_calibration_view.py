"""Tk workspace for the six independent SVG calibrations."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageOps

from dbd_tracker.template_calibration import TEMPLATES, template, bounds, placement, initial_placement, hud_auxiliary_shapes, lobby_shapes, HUD_OBJECTIVES


class CalibrationPage(ttk.Frame):
    def __init__(self,parent,store,capture,on_changed,language,model_folder=None,game_language=lambda:"en"):
        super().__init__(parent,padding=12)
        self.store=store;self.capture=capture;self.on_changed=on_changed
        self.ru=language=="ru";self.model_folder=model_folder;self.game_language=game_language
        self.image=None;self.photo=None;self.draw_scale=1.;self.offset=(0,0)
        self.name=next(iter(TEMPLATES));self.transform=None;self.drag=None;self.offsets={}
        self.rectangles={};self.selected=None
        self.capture_job=None
        self.label=tk.StringVar(master=self);self.status=tk.StringVar(master=self)
        self.size_text=tk.StringVar(master=self)
        self.scale=tk.DoubleVar(master=self,value=100.)
        self.syncing=False
        ttk.Label(self,text=self.t("Калибровка","Calibration"),font=("Segoe UI",18,"bold")).pack(anchor="w")
        ttk.Label(self,text=self.t(
            "Выберите этап игры и загрузите снимок. В лобби настройте каждый ник отдельно, в остальных шаблонах совместите все области.",
            "Choose a game stage and load a screenshot. Adjust each lobby name separately; align other templates as a whole."),
            wraplength=760).pack(anchor="w",pady=(2,10))
        top=ttk.Frame(self);top.pack(fill="x")
        self.select=ttk.Combobox(top,textvariable=self.label,state="readonly",width=37)
        self.select.pack(side="left",fill="x",expand=True)
        self.select.bind("<<ComboboxSelected>>",self.select_template)
        ttk.Button(top,text=self.t("Открыть снимок","Open screenshot"),command=self.load).pack(side="left",padx=4)
        ttk.Button(top,text=self.t("Снимок через 3 с","Capture in 3 s"),command=self.delayed_capture).pack(side="left")
        controls=ttk.Frame(self);controls.pack(fill="x",pady=6)
        self.scale_controls=ttk.Frame(controls)
        ttk.Label(self.scale_controls,text=self.t("Масштаб (%)","Scale (%)")).pack(side="left")
        self.spin=ttk.Spinbox(self.scale_controls,from_=10,to=500,increment=1,textvariable=self.scale,width=7,command=self.scale_changed)
        self.spin.pack(side="left",padx=5)
        self.spin.bind("<Return>",lambda e:self.scale_changed())
        self.spin.bind("<FocusOut>",lambda e:self.scale_changed())
        self.lobby_controls=ttk.Label(controls,text=self.t("Ники: перемещение за центр, размер за края","Names: drag inside to move, edges to resize"))
        self.slot_text=tk.StringVar(master=self)
        self.slot_label=ttk.Label(controls,textvariable=self.slot_text)
        self.hud_control=ttk.Combobox(controls,state="readonly",width=23,values=(
            self.t("Весь HUD","Entire HUD"),self.t("Значок выхода","Exit icon"),self.t("Значок люка","Hatch icon"),self.t("Количество генераторов","Generator count")))
        self.hud_control.current(0)
        self.hud_control.bind("<<ComboboxSelected>>",lambda e:self.redraw())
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
        self.update_controls()
        self.status.set(self.store.error or (self.t("Настройте все четыре области независимо. Захватите текст ника полностью.",
                    "Adjust all four regions independently. Include the entire nickname.") if self.is_lobby()
                    else self.t("Перетащите шаблон мышью. Колесо меняет общий масштаб.",
                                "Drag the template. The wheel changes its uniform scale.")))

    def is_lobby(self):return self.name.startswith("lobby-")

    def update_controls(self):
        self.scale_controls.pack_forget()
        self.lobby_controls.pack_forget()
        self.slot_label.pack_forget()
        self.hud_control.pack_forget()
        if self.is_lobby():
            self.lobby_controls.pack(side="left")
            self.slot_label.pack(side="left",padx=5)
        else:
            self.scale_controls.pack(side="left")
            if self.name=="match-hud":self.hud_control.pack(side="left",padx=6)

    def select_template(self,event=None):
        self.name=list(TEMPLATES)[self.select.current()]
        self.refresh()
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
        self.drag=None;self.selected=None;self.slot_text.set("");self.hud_control.current(0)
        self.update_controls()
        if self.image is None:return
        self.offsets=self.store.offsets(self.name,self.image.size) if saved else {}
        self.transform=(self.store.transform(self.name,self.image.size) if saved else None) or initial_placement(self.name,self.image.size)
        if self.is_lobby():
            self.rectangles=self.store.lobby_rectangles(self.name,self.image.size) if saved else {}
            if not self.rectangles:
                # Initial geometry is only a proposal in the editor.
                s=min(self.image.width/2560,self.image.height/1440)
                self.rectangles={p.key:p.box(self.image.size) for p in placement(self.name,self.image.size,0,0,s)}
            self.selected=next(iter(self.rectangles))
        else:self.rectangles={}
        self.sync_scale();self.redraw()

    def shapes(self):
        return (lobby_shapes(self.name,self.image.size,self.rectangles) if self.is_lobby()
                else placement(self.name,self.image.size,*self.transform,self.offsets))

    def auxiliary_shapes(self,shapes):
        return hud_auxiliary_shapes(shapes,self.image.size,self.offsets,self.transform)

    def hud_selected(self):
        return ("", *HUD_OBJECTIVES)[max(0,self.hud_control.current())] if self.name=="match-hud" else ""

    def sync_scale(self):
        self.syncing=True
        self.scale.set(round(self.transform[2]*100,3))
        self.syncing=False

    def resize_transform(self,new_scale):
        if self.is_lobby() or not self.transform or not self.image:return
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
        if self.transform and not self.is_lobby():self.resize_transform(self.transform[2]*(1.025 if event.delta>0 else 1/1.025))

    def clamp(self,x,y,s):
        l,t,r,b=bounds(template(self.name))
        return max(-l*s,min(x,self.image.width-r*s)),max(-t*s,min(y,self.image.height-b*s)),s

    def press(self,event):
        if not self.transform:return
        if self.is_lobby():
            ox,oy=self.offset;px=(event.x-ox)/self.draw_scale;py=(event.y-oy)/self.draw_scale
            for key,box in self.rectangles.items():
                l,t,r,b=box
                hx=min(5/self.draw_scale,(r-l)/4);hy=min(5/self.draw_scale,(b-t)/4)
                if l-hx<=px<=r+hx and t-hy<=py<=b+hy:
                    horizontal=-1 if abs(px-l)<=hx else 1 if abs(px-r)<=hx else 0
                    vertical=-1 if abs(py-t)<=hy else 1 if abs(py-b)<=hy else 0
                    self.selected=key
                    self.drag=(event.x,event.y,key,box,(horizontal,vertical));self.redraw();return
            self.drag=None;return
        objective=self.hud_selected()
        if objective:
            self.drag=(event.x,event.y,objective,self.offsets.get(objective,(0,0)),self.transform[2])
        else:self.drag=(event.x,event.y,*self.transform)

    def move(self,event):
        if not self.drag or not self.transform:return
        ex,ey,x,y,s=self.drag
        if self.is_lobby():
            l,t,r,b=y;horizontal,vertical=s
            dx=round((event.x-ex)/self.draw_scale);dy=round((event.y-ey)/self.draw_scale)
            w,h=self.image.size
            if horizontal or vertical:
                if horizontal<0:l=max(0,min(r-8,l+dx))
                if horizontal>0:r=min(w,max(l+8,r+dx))
                if vertical<0:t=max(0,min(b-8,t+dy))
                if vertical>0:b=min(h,max(t+8,b+dy))
            else:
                dx=max(-l,min(w-r,dx));dy=max(-t,min(h-b,dy))
                l,t,r,b=l+dx,t+dy,r+dx,b+dy
            candidate={**self.rectangles,x:(l,t,r,b)}
            try:lobby_shapes(self.name,self.image.size,candidate)
            except ValueError:return
            self.rectangles=candidate
        elif isinstance(x,str):
            dx=(event.x-ex)/self.draw_scale/s;dy=(event.y-ey)/self.draw_scale/s
            proposed={**self.offsets,x:(y[0]+dx,y[1]+dy)}
            try:placement(self.name,self.image.size,*self.transform,proposed)
            except ValueError:return
            self.offsets=proposed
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
        shapes=self.shapes()
        selected=self.hud_selected()
        items=(*shapes,*self.auxiliary_shapes(shapes))
        for item in sorted(items,key=lambda item:item.key==selected):
            l,t,r,b=item.bounds
            color="#42ed99"
            if item.key.startswith("hud.nick.") or item.key in HUD_OBJECTIVES:color="#41cfff"
            if item.key.startswith("hud.activity."):color="#fbbf24"
            if item.key==selected:color="#42ed99"
            if ".row." in item.key:color="#ffffff"
            if ".perk." in item.key:color="#d7ff91"
            if item.kind=="polygon":
                coords=[v for a,b in zip(item.coords[::2],item.coords[1::2]) for v in screen(a,b)]
                c.create_polygon(coords,outline=color,fill="",width=2)
            else:
                method=c.create_oval if item.kind=="circle" else c.create_rectangle
                if self.is_lobby() and item.key==self.selected:color="#41cfff"
                method(*screen(l,t),*screen(r,b),outline=color,width=2)
                if self.is_lobby():
                    # Mark all four corners on the selected rectangle; edges
                    # are draggable as well. Keep the center free for moving.
                    if item.key==self.selected:
                        for a,d in ((l,t),(l,b),(r,t),(r,b)):
                            sx,sy=screen(a,d)
                            c.create_rectangle(sx-3,sy-3,sx+3,sy+3,fill=color,outline="#17191c")
                        self.slot_text.set(f"{item.key.rsplit('.',1)[-1]}: {int(r-l)} × {int(b-t)}")

    def save(self):
        if self.image is None:return
        try:
            if self.is_lobby():self.store.save_lobby_rectangles(self.name,self.image.size,self.rectangles)
            else:self.store.save_template(self.name,self.image.size,*self.transform,self.offsets)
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
        try:shapes=self.shapes();shapes=(*shapes,*self.auxiliary_shapes(shapes))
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
                        elif key.startswith("hud.activity."):
                            from dbd_tracker.timeline_hud import activity
                            value=activity(crop) or "?"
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
