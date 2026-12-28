"""One local, editable screen preview for map, HUD and lobby overlays."""
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk
from dbd_tracker import desktop_theme as theme
from dbd_tracker.hook_timers import HudProfile, suggested_profile, adjust_box
from dbd_tracker.hook_timer_window import draw_slot
from dbd_tracker.hook_stage import HookFace
from dbd_tracker.map_overlay import fit_rect
from dbd_tracker.streamer_window import badge_anchor


def clamp(v,lo,hi):
    return max(lo,min(hi,v))


def map_position(rect,image_size,size,left,top):
    x,y,w,h=fit_rect(rect,image_size,size,0,0)
    return (clamp((left-x)/max(1,rect[2]-x-w),0,1),
            clamp((top-y)/max(1,rect[3]-y-h),0,1))


def open_layout(parent,maps,timers,streamers,language):
    tr=lambda ru,en:ru if language=="ru" else en
    page=ttk.Frame(parent,padding=(18,12))
    ttk.Label(page,text=tr("Расположение оверлеев","Overlay layout"),style="Heading.TLabel").pack(anchor="w")
    ttk.Label(page,text=tr("Перетаскивай элементы. У карты и HUD можно менять размер за углы.",
                          "Drag elements. Resize the map and HUD using their corner handles."),style="Muted.TLabel").pack(anchor="w",pady=(4,8))
    toolbar=ttk.Frame(page);toolbar.pack(fill="x")
    modes=[tr("Карта","Map"),tr("HUD убийцы","Killer HUD"),tr("HUD выжившего","Survivor HUD"),tr("Twitch","Twitch")]
    mode=tk.StringVar(master=page,value=modes[0])
    select=ttk.Combobox(toolbar,textvariable=mode,values=modes,state="readonly",width=22);select.pack(side="left")
    status=tk.StringVar(master=page)
    ttk.Label(toolbar,textvariable=status,style="Muted.TLabel").pack(side="left",padx=8)
    canvas=tk.Canvas(page,bg="#101115",highlightthickness=1,highlightbackground=theme.LINE,height=300)
    canvas.pack(fill="both",expand=True,pady=8)
    controls=ttk.Frame(page);controls.pack(fill="x")
    size=tk.IntVar(master=page);opacity=tk.IntVar(master=page)
    size_label=ttk.Label(controls);size_label.pack(side="left")
    scale=ttk.Scale(controls,variable=size,length=135);scale.pack(side="left",padx=(5,12))
    opacity_label=ttk.Label(controls);opacity_label.pack(side="left")
    alpha=ttk.Scale(controls,from_=15,to=100,variable=opacity,length=110);alpha.pack(side="left",padx=5)
    footer=ttk.Frame(page);footer.pack(fill="x",pady=(8,0))
    state={"shot":None,"photo":None,"photo_key":None,"map_photo":None,"map_source":None,"map_image":None,"job":None}
    draft={};drag={};geometry={};updating=False
    def role():return "killer" if select.current()==1 else "survivor"
    def reload():
        draft.update(x=maps.settings.x,y=maps.settings.y,map_size=maps.settings.size,map_opacity=maps.settings.opacity,
                     profiles=dict(timers.settings.profiles),timer_size=timers.settings.scale,timer_opacity=timers.settings.opacity,
                     badge_x=streamers.settings.badge_x,badge_y=streamers.settings.badge_y,badge_size=streamers.settings.badge_scale)
        switch()
    def switch(_=None):
        nonlocal updating
        drag.clear();updating=True
        i=select.current()
        if i==0:lo,hi,val,op=10,65,draft["map_size"],draft["map_opacity"]
        elif i==3:lo,hi,val,op=70,150,draft["badge_size"],100
        else:lo,hi,val,op=70,130,draft["timer_size"],draft["timer_opacity"]
        scale.configure(from_=lo,to=hi);size.set(round(val));opacity.set(round(op))
        alpha.configure(from_=15 if i==0 else 30,state="disabled" if i==3 else "normal")
        updating=False;render()
    def render(_=None):
        canvas.delete("all")
        cw,ch=canvas.winfo_width(),canvas.winfo_height()
        if cw<20 or ch<20:return
        shot=state["shot"];sw,sh=shot.size if shot else (1600,900)
        factor=min(cw/sw,ch/sh);w,h=round(sw*factor),round(sh*factor)
        if w<16 or h<16:return
        l,t=(cw-w)//2,(ch-h)//2
        rect=(l,t,l+w,t+h);geometry.update(rect=rect,w=w,h=h)
        canvas.create_rectangle(*rect,fill="#21242c",outline="#383a43")
        if shot:
            key=(id(shot),w,h)
            if key!=state["photo_key"]:
                state["photo"]=ImageTk.PhotoImage(shot.resize((w,h),Image.Resampling.LANCZOS),master=canvas);state["photo_key"]=key
            canvas.create_image(l,t,image=state["photo"],anchor="nw")
        i=select.current()
        box=None
        if i==0:
            path=maps.library.image_path(maps.settings.selected)
            if path!=state["map_source"]:
                state["map_source"]=path;state["map_image"]=None
                try:
                    with Image.open(path) as im:state["map_image"]=im.convert("RGBA")
                except (OSError,TypeError):pass
            im=state["map_image"];dimensions=im.size if im else (180,160)
            x,y,mw,mh=fit_rect(rect,dimensions,draft["map_size"],draft["x"],draft["y"])
            geometry["image_size"]=dimensions
            if im:
                preview=im.resize((mw,mh),Image.Resampling.LANCZOS)
                preview.putalpha(preview.getchannel("A").point(lambda a:round(a*draft["map_opacity"]/100)))
                state["map_photo"]=ImageTk.PhotoImage(preview,master=canvas);canvas.create_image(x,y,image=state["map_photo"],anchor="nw")
            else:
                canvas.create_rectangle(x,y,x+mw,y+mh,fill="#53446a",outline="")
                canvas.create_text(x+mw/2,y+mh/2,text=tr("Карта","Map"),fill="white")
            box=(x,y,x+mw,y+mh)
        elif i in (1,2):
            p=draft["profiles"].get(role(),suggested_profile())
            for n,(x,y,d) in enumerate(p.centres(rect)):
                if not shot:canvas.create_oval(x-d/2,y-d/2,x+d/2,y+d/2,fill="#41434c",outline="#797b87")
                if n==1:draw_slot(canvas,x,y,d,None,None,draft["timer_size"],min_x=l,hook=HookFace(1,22),max_x=l+w)
                else:draw_slot(canvas,x,y,d,35,7,draft["timer_size"],min_x=l,max_x=l+w)
            box=p.box(rect)
        else:
            anchors=[(.32,.36,.39,.39),(.43,.31,.50,.34),(.54,.39,.61,.42),(.65,.33,.72,.36)]
            for n,anchor in enumerate(anchors):
                x0,y0,x1,y1=anchor
                if not shot:canvas.create_text(l+(x0+x1)*w/2,t+(y0+y1)*h/2,text=f"Player {n+1}",fill="#dedee4")
                x,y=badge_anchor(rect,anchor,draft["badge_x"],draft["badge_y"])
                bw=max(20,round(40*draft["badge_size"]/100));bh=max(14,round(20*draft["badge_size"]/100))
                x,y=clamp(x,l,l+w-bw),clamp(y-bh/2,t,t+h-bh)
                canvas.create_rectangle(x,y,x+bw,y+bh,fill="#ad2439" if n==0 else "#4a4a50",outline="")
                canvas.create_text(x+bw/2,y+bh/2,text="TV" if n==0 else "×",fill="white",font=("Segoe UI",-max(8,round(11*draft["badge_size"]/100)),"bold"))
                if n==0:box=(x,y,x+bw,y+bh)
        geometry["box"]=box
        if box:
            canvas.create_rectangle(*box,outline="#c193ff",width=2,dash=(4,3))
            if i!=3:
                for x,y in ((box[0],box[1]),(box[2],box[3]),(box[0],box[3]),(box[2],box[1])):
                    canvas.create_rectangle(x-4,y-4,x+4,y+4,fill="#c193ff",outline="")
        size_label.configure(text=tr("Размер","Size")+f" {size.get()}%")
        opacity_label.configure(text=tr("Непрозрачность","Opacity")+f" {opacity.get()}%")
    def slider(_=None):
        if updating:return
        i=select.current()
        if i==0:draft.update(map_size=size.get(),map_opacity=opacity.get())
        elif i==3:draft["badge_size"]=size.get()
        else:draft.update(timer_size=size.get(),timer_opacity=opacity.get())
        render()
    scale.configure(command=slider);alpha.configure(command=slider)
    def press(e):
        box=geometry.get("box")
        if not box:return
        x0,y0,x1,y1=box
        if not (x0-8<=e.x<=x1+8 and y0-8<=e.y<=y1+8):return
        horiz="w" if abs(e.x-x0)<=8 else "e" if abs(e.x-x1)<=8 else ""
        vert="n" if abs(e.y-y0)<=8 else "s" if abs(e.y-y1)<=8 else ""
        handle=(vert+horiz or "move") if select.current()!=3 else "move"
        drag.update(x=e.x,y=e.y,box=box,handle=handle,size=draft["map_size"],bx=draft["badge_x"],by=draft["badge_y"])
    def move(e):
        if not drag:return
        dx,dy=e.x-drag["x"],e.y-drag["y"];box=drag["box"];handle=drag["handle"]
        l,t,r,b=geometry["rect"];w,h=r-l,b-t;i=select.current()
        if i==0:
            if handle=="move":draft["x"],draft["y"]=map_position((l,t,r,b),geometry["image_size"],draft["map_size"],box[0]+dx,box[1]+dy)
            else:
                delta=dx*(-1 if "w" in handle else 1) if abs(dx)>=abs(dy) else dy*(-1 if "n" in handle else 1)
                draft["map_size"]=int(clamp(round(drag["size"]+100*delta/w),10,65));size.set(draft["map_size"])
                _,_,new_w,new_h=fit_rect((l,t,r,b),geometry["image_size"],draft["map_size"],0,0)
                left=box[2]-new_w if "w" in handle else box[0]
                top=box[3]-new_h if "n" in handle else box[1]
                draft["x"],draft["y"]=map_position((l,t,r,b),geometry["image_size"],draft["map_size"],left,top)
        elif i==3:
            draft["badge_x"]=clamp(drag["bx"]+dx/w,-.15,.15);draft["badge_y"]=clamp(drag["by"]+dy/h,-.15,.15)
        else:
            local=tuple(v-(l if j%2==0 else t) for j,v in enumerate(box))
            # Use full-resolution geometry so the minimum HUD size is not tied to the preview size.
            factor=max(1,1600/w)
            updated=adjust_box(tuple(v*factor for v in local),handle,dx*factor,dy*factor,w*factor,h*factor)
            try:
                p=HudProfile.from_box(updated,w*factor,h*factor)
                if HudProfile.load(vars(p)):draft["profiles"][role()]=p
            except ValueError:pass
        render()
    canvas.bind("<Configure>",render);canvas.bind("<Button-1>",press);canvas.bind("<B1-Motion>",move);canvas.bind("<ButtonRelease-1>",lambda _:drag.clear())
    select.bind("<<ComboboxSelected>>",switch)
    def use_shot(im):
        state["shot"]=im;state["photo_key"]=None;render()
    def choose_file():
        path=filedialog.askopenfilename(parent=page,filetypes=[("Images","*.png *.jpg *.jpeg *.webp")])
        if path:
            try:
                with Image.open(path) as im:
                    if im.width*im.height>25_000_000:raise ValueError("Image too large")
                    use_shot(im.convert("RGB"))
            except (OSError,ValueError) as exc:messagebox.showerror("DBD Tracker",str(exc),parent=page)
    def capture():
        if sys.platform!="win32":return
        if state["job"] is not None:return
        status.set(tr("Переключись в игру: 3 с","Switch to DBD: 3s"))
        def read():
            state["job"]=None;status.set("")
            try:
                from PIL import ImageGrab
                game=maps.find_window()
                if not game or maps.blocked():raise RuntimeError(tr("Активируй окно игры.","Activate the game window."))
                shot=ImageGrab.grab(bbox=game.bbox,all_screens=True)
                if maps.find_window()!=game:raise RuntimeError(tr("Окно игры изменилось.","Game window changed."))
                use_shot(shot)
            except (OSError,RuntimeError) as exc:status.set(str(exc))
        state["job"]=page.after(3000,read)
    def save():
        try:
            m=maps.settings; m.x=draft["x"];m.y=draft["y"];m.size=draft["map_size"];m.opacity=draft["map_opacity"];maps.save();maps.notify()
            if select.current() in (1,2) and state["shot"] is not None:
                draft["profiles"].setdefault(role(),suggested_profile())
            t=timers.settings;changed=t.profiles!=draft["profiles"];t.profiles=dict(draft["profiles"]);t.scale=draft["timer_size"];t.opacity=draft["timer_opacity"];timers.save(changed)
            s=streamers.settings;s.badge_x=draft["badge_x"];s.badge_y=draft["badge_y"];s.badge_scale=draft["badge_size"];s.save(streamers.path)
            status.set(tr("Сохранено","Saved"))
        except OSError as exc:messagebox.showerror("DBD Tracker",str(exc),parent=page)
    ttk.Button(footer,text=tr("Загрузить снимок","Open screenshot"),command=choose_file).pack(side="left")
    ttk.Button(footer,text=tr("Снимок через 3 с","Capture in 3s"),command=capture,state="normal" if sys.platform=="win32" else "disabled").pack(side="left",padx=6)
    ttk.Button(footer,text=tr("Сохранить","Save"),style="Accent.TButton",command=save).pack(side="right")
    ttk.Button(footer,text=tr("Отменить изменения","Discard changes"),command=reload).pack(side="right",padx=6)
    def dispose(e):
        if e.widget is page and state["job"] is not None:page.after_cancel(state["job"])
    page.bind("<Destroy>",dispose,add="+")
    page.refresh_layout=reload
    reload()
    return page
