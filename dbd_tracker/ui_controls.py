"""Reusable desktop controls; popups stay inside their owning native window."""
import tkinter as tk
from tkinter import ttk, font
from dbd_tracker import desktop_theme as theme
from dbd_tracker.ui_motion import Motion, preference, blend, PANEL_SECONDS


def popup_bounds(owner_width,owner_height,anchor_x,anchor_y,anchor_width,anchor_height,width,height):
    """Client coordinates, including anchors near the edge of any monitor."""
    w=max(1,min(width,owner_width-12))
    x=max(6,min(anchor_x,owner_width-w-6))
    below=max(0,owner_height-anchor_y-anchor_height-9)
    above=max(0,anchor_y-9)
    if below>=height or below>=above:
        h=max(1,min(height,below));y=anchor_y+anchor_height+3
    else:
        h=max(1,min(height,above));y=anchor_y-h-3
    y=max(0,min(y,owner_height-h))
    return int(x),int(y),int(w),int(h)


def _within(widget,ancestor):
    return widget is not None and (widget is ancestor or str(widget).startswith(str(ancestor)+"."))


class AnchoredPanel(tk.Frame):
    """Non-modal panel in client space, avoiding negative desktop coordinates and global grabs."""
    def __init__(self,anchor,on_close=lambda:None):
        self.anchor=anchor;self.owner=anchor.winfo_toplevel();self.on_close=on_close
        super().__init__(self.owner,bg=theme.BG,highlightbackground=theme.BORDER,highlightthickness=1,bd=0)
        self._bindings=[];self._closed=False;self._size=None;self._focus_job=None
        self.motion=Motion(self,lambda:preference(self))
        for widget,event,handler in ((self.owner,"<ButtonPress-1>",self._outside),
                                     (self.owner,"<FocusOut>",self._focus_out),
                                     (self.owner,"<MouseWheel>",self._wheel_outside),
                                     (self.owner,"<Button-4>",self._wheel_outside),
                                     (self.owner,"<Button-5>",self._wheel_outside),
                                     (self.owner,"<Configure>",self._resize),
                                     (self.anchor,"<Unmap>",self._anchor_gone),
                                     (self.anchor,"<Destroy>",self._anchor_gone)):
            self._bindings.append((widget,event,widget.bind(event,handler,add="+")))

    def show(self,width,height):
        if self._closed:return
        self._size=(width,height);self._position()
        if self._closed:return
        self.lift()
        def animate_border(event):
            if event.widget is not self:return
            self.unbind("<Map>",identifier)
            self.motion.animate("panel",lambda p:self.configure(
                highlightbackground=blend(theme.ACCENT,theme.BORDER,p)),PANEL_SECONDS)
        identifier=self.bind("<Map>",animate_border,add="+")

    def _position(self):
        if self._closed or not self._size:return
        if not self.anchor.winfo_ismapped():self.close();return
        x,y,w,h=popup_bounds(self.owner.winfo_width(),self.owner.winfo_height(),
                             self.anchor.winfo_rootx()-self.owner.winfo_rootx(),
                             self.anchor.winfo_rooty()-self.owner.winfo_rooty(),
                             self.anchor.winfo_width(),self.anchor.winfo_height(),*self._size)
        self.place(x=x,y=y,width=w,height=h)

    def _resize(self,event):
        if event.widget is self.owner:self._position()

    def _outside(self,event):
        if not _within(event.widget,self) and not _within(event.widget,self.anchor):self.close()

    def _wheel_outside(self,event):
        if not _within(event.widget,self):self.close()

    def _anchor_gone(self,event):
        if event.widget is self.anchor:self.close()

    def _focus_out(self,event):
        if self._closed:return
        if self._focus_job is not None:
            self.after_cancel(self._focus_job)
        self._focus_job=self.after_idle(self._check_focus)

    def _check_focus(self):
        self._focus_job=None
        focus=self.owner.focus_get()
        if not _within(focus,self) and not _within(focus,self.anchor):self.close()

    def close(self,restore_focus=False):
        if self._closed:return
        self._closed=True
        self.motion.cancel_all()
        if self._focus_job is not None:
            try:self.after_cancel(self._focus_job)
            except tk.TclError:pass
        for widget,event,identifier in self._bindings:
            try:
                if widget.winfo_exists():widget.unbind(event,identifier)
            except tk.TclError:pass
        self._bindings.clear()
        self.on_close()
        try:
            self.destroy()
            if restore_focus and self.anchor.winfo_exists() and self.anchor.winfo_ismapped():self.anchor.focus_set()
        except tk.TclError:pass


class CheckboxDropdown(ttk.Button):
    """Independent checkbox choices, immediate changes and keyboard navigation."""
    def __init__(self,parent,items,caption,on_change,initial=None,ru=True):
        self.items=dict(items);self.caption=caption;self.on_change=on_change;self.ru=ru
        self.selected=set(self.items) if initial is None else set(initial)&set(self.items)
        self.panel=None;self.checks={};self.variables={};self.visible=[];self.query=None
        self.L=lambda a,b:a if ru else b
        super().__init__(parent,style="Toolbar.TButton",command=self.toggle,width=len(caption)+len(f" · {len(items)}/{len(items)} ▾"))
        self.bind("<Down>",lambda _:self.open() or "break")
        self.bind("<Escape>",lambda _:self._escape() if self.panel else None)
        self.bind("<Destroy>",lambda e:self.close() if e.widget is self else None)
        self._caption()

    def _caption(self):
        self.configure(text=f"{self.caption} · {len(self.selected)}/{len(self.items)} ▾")

    def set_selection(self,keys,*,notify=True):
        new=set(keys)&set(self.items)
        changed=new!=self.selected
        self.selected.clear();self.selected.update(new)
        self._caption()
        for k,var in self.variables.items():var.set(k in self.selected)
        if self.panel:
            self.count.set(self.L(f"Выбрано {len(new)} из {len(self.items)}",f"Selected {len(new)} of {len(self.items)}"))
            self.all_button.configure(state="disabled" if len(new)==len(self.items) else "normal")
            self.none_button.configure(state="disabled" if not new else "normal")
        if changed and notify:self.on_change()

    def _changed(self,key):
        new=set(self.selected)
        if self.variables[key].get():new.add(key)
        else:new.discard(key)
        self.set_selection(new)

    def _closed(self):
        self.panel=None;self.checks={};self.variables={};self.visible=[];self.query=None

    def close(self,restore=False):
        if self.panel:self.panel.close(restore_focus=restore)

    def _escape(self,*_):
        self.close(True);return "break"

    def toggle(self):
        if self.panel:self.close(True)
        else:self.open()

    def open(self):
        if self.panel or not self.winfo_ismapped():return
        self.panel=panel=AnchoredPanel(self,self._closed)
        self.count=tk.StringVar(master=panel)
        header=ttk.Frame(panel,padding=(10,8,10,5));header.pack(fill="x")
        ttk.Label(header,textvariable=self.count,style="Muted.TLabel").pack(anchor="w")
        self.query=tk.StringVar(master=panel)
        search=None
        if len(self.items)>7:
            ttk.Label(header,text=self.L("Поиск","Search"),style="Column.TLabel").pack(anchor="w",pady=(5,2))
            search=ttk.Entry(header,textvariable=self.query);search.pack(fill="x")
        actions=ttk.Frame(header);actions.pack(fill="x",pady=(6,0))
        self.all_button=ttk.Button(actions,text=self.L("Выбрать все","Select all"),command=lambda:self.set_selection(self.items),style="Toolbar.TButton");self.all_button.pack(side="left",fill="x",expand=True,padx=(0,4))
        self.none_button=ttk.Button(actions,text=self.L("Снять все","Clear all"),command=lambda:self.set_selection(()),style="Toolbar.TButton");self.none_button.pack(side="left",fill="x",expand=True)
        footer=ttk.Frame(panel,padding=(10,5,10,8));footer.pack(side="bottom",fill="x")
        done=ttk.Button(footer,text=self.L("Готово","Done"),command=lambda:self.close(True),style="Accent.TButton");done.pack(side="right")
        ttk.Label(footer,text=self.L("Esc","Esc"),style="Muted.TLabel").pack(side="left")
        body=ttk.Frame(panel,padding=(8,0,5,0));body.pack(fill="both",expand=True)
        self.canvas=tk.Canvas(body,bg=theme.BG,highlightthickness=0,bd=0,takefocus=False)
        scrollbar=ttk.Scrollbar(body,orient="vertical",command=self.canvas.yview)
        scrollbar.pack(side="right",fill="y");self.canvas.pack(side="left",fill="both",expand=True)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.list_frame=ttk.Frame(self.canvas);item=self.canvas.create_window((0,0),window=self.list_frame,anchor="nw")
        self.canvas.bind("<Configure>",lambda e:self.canvas.itemconfigure(item,width=e.width))
        self.list_frame.bind("<Configure>",lambda _:self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.empty=ttk.Label(self.list_frame,text=self.L("Нет совпадений","No matches"),style="Muted.TLabel",padding=8)
        for k,label in self.items.items():
            var=tk.BooleanVar(master=panel,value=k in self.selected);self.variables[k]=var
            check=ttk.Checkbutton(self.list_frame,text=label,variable=var,command=lambda key=k:self._changed(key),style="Filter.TCheckbutton")
            self.checks[k]=check
            check.bind("<Up>",lambda e,key=k:self._move(key,-1))
            check.bind("<Down>",lambda e,key=k:self._move(key,1))
            check.bind("<Return>",lambda e,c=check:(c.invoke(),"break")[-1])
            check.bind("<FocusIn>",lambda e,c=check:self._reveal(c))
        def bind_controls(widget):
            widget.bind("<Escape>",self._escape,add="+")
            widget.bind("<MouseWheel>",self._wheel,add="+")
            widget.bind("<Button-4>",self._wheel,add="+");widget.bind("<Button-5>",self._wheel,add="+")
            for child in widget.winfo_children():bind_controls(child)
        bind_controls(panel)
        if search:search.bind("<Down>",lambda _:self._move(None,1))
        self.query.trace_add("write",lambda *_:self._filter())
        self._filter();self.set_selection(self.selected)
        panel.update_idletasks()
        if self.panel is not panel:return
        measure=font.nametofont("TkDefaultFont",root=self).measure
        width=max(self.winfo_width(),315,max((measure(v)+64 for v in self.items.values()),default=0))
        height=header.winfo_reqheight()+footer.winfo_reqheight()+min(9,max(1,len(self.items)))*31+12
        panel.show(width,height)
        if self.panel is panel:
            if search:search.focus_set()
            elif self.visible:self.checks[self.visible[0]].focus_set()
            else:done.focus_set()

    def _filter(self):
        q=self.query.get().strip().casefold();self.visible=[]
        for key,check in self.checks.items():
            check.pack_forget()
            if q in self.items[key].casefold():
                self.visible.append(key);check.pack(fill="x",anchor="w")
        if self.visible:self.empty.pack_forget()
        else:self.empty.pack(anchor="w")
        self.canvas.yview_moveto(0)

    def _move(self,key,delta):
        if self.visible:
            i=self.visible.index(key)+delta if key in self.visible else 0
            self.checks[self.visible[max(0,min(len(self.visible)-1,i))]].focus_set()
        return "break"

    def _reveal(self,check):
        self.canvas.update_idletasks()
        if not self.panel:return
        top=self.canvas.canvasy(0);h=self.canvas.winfo_height();total=max(1,self.list_frame.winfo_height())
        y=check.winfo_y();end=y+check.winfo_height()
        if y<top:self.canvas.yview_moveto(y/total)
        elif end>top+h:self.canvas.yview_moveto(max(0,(end-h)/total))

    def _wheel(self,event):
        delta=getattr(event,"delta",0)
        if not delta:delta=120 if getattr(event,"num",0)==4 else -120
        self.canvas.yview_scroll(-1 if delta>0 else 1,"units")
        return "break"


def search_field(parent,variable,clear_label,width=22):
    """A search entry with an explicit clear action, retaining focus after clear."""
    box=ttk.Frame(parent)
    entry=ttk.Entry(box,textvariable=variable,width=width);entry.pack(side="left",fill="x",expand=True)
    def clear(*_):
        variable.set("");entry.focus_set();return "break"
    button=ttk.Button(box,text=clear_label,style="Picker.TButton",command=clear);button.pack(side="left",padx=(5,0))
    def sync(*_):button.configure(state="normal" if variable.get() else "disabled")
    trace=variable.trace_add("write",sync);sync()
    entry.bind("<Escape>",lambda _:clear() if variable.get() else None)
    def destroyed(event):
        if event.widget is box:
            try:variable.trace_remove("write",trace)
            except tk.TclError:pass
    box.bind("<Destroy>",destroyed)
    return box,entry


class VisibleRefresh:
    """Run one Tk refresh job only while its page and ancestors are visible."""
    def __init__(self,widget,callback):
        self.widget=widget;self.callback=callback;self.job=None;self.closed=False
        self.bindings=[]
        parent=widget
        while parent is not None:
            for event,handler in (("<Map>",self._mapped),("<Unmap>",self._unmapped)):
                identifier=parent.bind(event,handler,add="+")
                self.bindings.append((parent,event,identifier))
            parent=getattr(parent,"master",None)
        widget.bind("<Destroy>",self._destroyed,add="+")
        self.wake()

    def _mapped(self,event):
        if any(event.widget is w for w,_,_ in self.bindings):self.wake()

    def _unmapped(self,event):
        if any(event.widget is w for w,_,_ in self.bindings):self.cancel()

    def wake(self):
        if not self.closed and self.job is None:
            self.job=self.widget.after_idle(self._run)

    def _run(self):
        self.job=None
        if self.closed or not self.widget.winfo_viewable():return
        delay=self.callback()
        if not self.closed and self.widget.winfo_viewable() and self.job is None:
            self.job=self.widget.after(max(1,int(delay)),self._run)

    def cancel(self):
        if self.job is not None:
            try:self.widget.after_cancel(self.job)
            except tk.TclError:pass
            self.job=None

    def _destroyed(self,event):
        if event.widget is not self.widget:return
        self.closed=True;self.cancel()
        for widget,sequence,identifier in self.bindings:
            try:
                if widget.winfo_exists():widget.unbind(sequence,identifier)
            except tk.TclError:pass
        self.bindings.clear()


def bind_scrollwheel(canvas,container):
    """Scroll a settings panel with the wheel, preserving input control behaviour."""
    def wheel(event):
        delta=getattr(event,"delta",0)
        if not delta:delta=120 if getattr(event,"num",0)==4 else -120
        steps=max(1,abs(delta)//120)
        canvas.yview_scroll(-steps if delta>0 else steps,"units")
        return "break"
    def visit(widget):
        if not isinstance(widget,(ttk.Combobox,ttk.Scale,ttk.Spinbox,tk.Scale,tk.Spinbox)):
            for event in ("<MouseWheel>","<Button-4>","<Button-5>"):
                widget.bind(event,wheel,add="+")
        for child in widget.winfo_children():visit(child)
    visit(canvas)
    if container not in canvas.winfo_children():visit(container)
