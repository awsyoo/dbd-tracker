"""Unified native workspace and keyboard-driven command menu."""
from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk
import unicodedata
import sys
import ctypes
from dbd_tracker import desktop_theme as theme
from PIL import Image,ImageDraw,ImageTk
from dbd_tracker.statistics_view import number,percent
from dbd_tracker.localization import translate
from dbd_tracker.personal_stats import summarize,filter_matches
from datetime import datetime
from dbd_tracker.ui_motion import Motion, ButtonMotion, SECTION_SECONDS, blend
from dbd_tracker.portrait_view import PortraitRows


def search_key(text):
    return unicodedata.normalize("NFC",text).casefold().strip()


@dataclass(frozen=True)
class Command:
    key: str
    title: str
    action: object
    aliases: tuple[str,...]=()
    shortcut: str=""


def search_commands(commands,query):
    terms=search_key(query).split()
    if not terms:return list(commands)
    def matches(command):
        haystack=search_key(" ".join((command.title,command.key,*command.aliases)))
        return all(t in haystack for t in terms)
    return [c for c in commands if matches(c)]


def navigation_icon(key,color,master,*,unread=False,marker=None,marker_progress=1.):
    """Original, restrained 18px monochrome navigation glyphs."""
    scale=3
    im=Image.new("RGBA",(18*scale,18*scale))
    d=ImageDraw.Draw(im)
    def line(points):
        d.line([(round(x*scale),round(y*scale)) for x,y in points],fill=color,width=4,joint="curve")
    def ellipse(box):
        d.ellipse(tuple(round(x*scale) for x in box),outline=color,width=4)
    if key=="overview":
        line([(2.5,8),(9,2.6),(15.5,8),(15.5,15),(11,15),(11,10.5),(7,10.5),(7,15),(2.5,15),(2.5,8)])
    elif key=="statistics":
        line([(3,15),(3,4)]);line([(3,15),(16,15)])
        for x,h in ((6,9),(10,5),(14,2.5)):line([(x,14),(x,h)])
    elif key in ("history","live_timeline"):
        ellipse((2.7,2.7,15.3,15.3));line([(9,5.5),(9,9.3),(12,11)])
    elif key=="players":
        ellipse((3.5,3,8,7.5));ellipse((10,4,14,8))
        line([(2,14.5),(2,12),(4.5,9.5),(7,9.5),(9.5,12),(9.5,14.5)])
        line([(11,10),(13,10),(16,12),(16,14.5)])
    elif key=="graph":
        line([(5,6),(12.5,12)]);line([(5,6),(12.5,4)]);line([(12.5,4),(12.5,12)])
        for x,y in ((5,6),(12.5,4),(12.5,12)):
            d.ellipse(tuple(round(v*scale) for v in (x-2,y-2,x+2,y+2)),fill=color)
    elif key=="characters":
        ellipse((6,2.5,12,8.5));line([(3.5,15),(3.5,13),(6.5,10),(11.5,10),(14.5,13),(14.5,15)])
    elif key=="perks":
        line([(9,2),(16,9),(9,16),(2,9),(9,2)]);line([(9,5),(9,13)]);line([(5,9),(13,9)])
    elif key=="overlays":
        line([(2,6),(9,2),(16,6),(9,10),(2,6)]);line([(2,10),(9,14),(16,10)])
    elif key=="streamers":
        line([(2,4),(16,4),(16,13),(11,13),(8,16),(8,13),(2,13),(2,4)])
        line([(6,7),(6,10)]);line([(12,7),(12,10)])
    elif key=="notifications":
        line([(3,13),(5,10),(5,7),(6,4),(9,3),(12,4),(13,7),(13,10),(15,13),(3,13)])
        line([(7,15),(9,16),(11,15)]);line([(9,1.8),(9,3)])
    elif key=="updates":
        d.arc((3*scale,3*scale,15*scale,15*scale),start=35,end=320,fill=color,width=4)
        line([(15,3),(15,8),(10,8)])
    elif key=="changelog":
        line([(4,2.5),(11,2.5),(14.5,6),(14.5,15.5),(4,15.5),(4,2.5)])
        line([(11,2.5),(11,6),(14.5,6)]);line([(6.5,9),(12,9)]);line([(6.5,12),(11,12)])
    elif key=="demo":
        line([(5,3),(14.5,9),(5,15),(5,3)])
    else:
        ellipse((5,5,13,13));ellipse((7.5,7.5,10.5,10.5))
        for a,b in [((9,2.5),(9,5)),((9,13),(9,15.5)),((2.5,9),(5,9)),((13,9),(15.5,9)),
                    ((4.3,4.3),(6,6)),((12,12),(13.7,13.7)),((4.3,13.7),(6,12)),((12,6),(13.7,4.3))]:line([a,b])
    if unread:
        d.ellipse((36,0,53,17),fill=theme.BG)
        d.ellipse((40,4,50,14),fill=theme.MISSING_TEXT)
    im=im.resize((18,18),Image.Resampling.LANCZOS)
    if marker is not None:
        # Keep the same dimensions in every frame; no child window or geometry
        # operation is needed to draw the active navigation indicator.
        tile=Image.new("RGBA",(24,18))
        tile.alpha_composite(im,(6,0))
        if marker:
            half=max(1,round(7*marker_progress))
            ImageDraw.Draw(tile).rounded_rectangle((0,9-half,2,8+half),radius=1,fill=marker)
        im=tile
    return ImageTk.PhotoImage(im,master=master)


def palette_bounds(owner,workarea):
    """Place the command palette within the owner's monitor, including negative coordinates."""
    x,y,w,h=owner;l,t,r,b=workarea
    width=max(1,min(570,r-l-50));height=max(1,min(360,b-t-80))
    px=x+(w-width)//2;py=y+min(70,max(0,(h-height)//2))
    return max(l,min(px,r-width)),max(t,min(py,b-height)),width,height


class Workspace:
    """The sidebar remains mounted while lazily created pages retain their filters."""
    def __init__(self,root,L,logo,version,status,ref_status,can_open_commands,*,animations=lambda:True):
        self.root=root;self.L=L;self.pages={};self.nav={};self.commands=[];self.icons={}
        self.active=None;self.palette=None;self.can_open_commands=can_open_commands
        self.animations=animations;self.motion=Motion(root,animations);self.nav_frames={}
        self.button_motion=ButtonMotion(root,self.motion);self.transition_heading=None
        self.heading_frames=tuple(f"MotionHeading{i}.Heading.TLabel" for i in range(7))
        style=ttk.Style(root)
        for i,name in enumerate(self.heading_frames):
            style.configure(name,foreground=blend("#B6A8DC",theme.TEXT,i/6))
        self.frame=ttk.Frame(root);self.frame.pack(fill="both",expand=True)
        self.sidebar=ttk.Frame(self.frame,style="Sidebar.TFrame",padding=(12,16,12,10),width=218)
        self.sidebar.pack(side="left",fill="y");self.sidebar.pack_propagate(False)
        brand=ttk.Frame(self.sidebar,style="Sidebar.TFrame");brand.pack(fill="x",padx=5,pady=(0,21))
        # Keep the original DBD Tracker icon; no reference-app assets are used.
        ttk.Label(brand,image=logo,style="Sidebar.TLabel").pack(side="left",padx=(0,8))
        ttk.Label(brand,text="DBD Tracker",style="Brand.TLabel").pack(side="left")
        self.navigation=ttk.Frame(self.sidebar,style="Sidebar.TFrame");self.navigation.pack(fill="x")
        self.tools=ttk.Frame(self.sidebar,style="Sidebar.TFrame");self.tools.pack(side="bottom",fill="x",before=self.navigation)
        self.footer=ttk.Frame(self.tools,style="Sidebar.TFrame")
        self.footer.pack(side="bottom",fill="x",padx=5,pady=(9,1))
        self.version=ttk.Label(self.footer,text=f"v{version}",style="SidebarMuted.TLabel")
        self.version.pack(side="left",padx=5)
        self.update_button=None
        separator=tk.Frame(self.frame,bg=theme.LINE,width=1);separator.pack(side="left",fill="y")
        main=ttk.Frame(self.frame);main.pack(side="left",fill="both",expand=True)
        header=ttk.Frame(main,padding=(20,10));header.pack(fill="x");self.header=header
        self.notification_button=None;self.notification_count=0
        self.changelog_button=None;self.changelog_unread=False
        self.command_button=ttk.Button(header,text=L("Команды")+"   Ctrl+K",style="Toolbar.TButton",command=self.open_palette)
        self.command_button.pack(side="right")
        self.shortcut=ttk.Label(header,text="F9  ·  "+L("Запись матча"),style="Muted.TLabel")
        self.shortcut.pack(side="left")
        self.section_line=tk.Canvas(main,height=2,bg=theme.LINE,highlightthickness=0,bd=0,takefocus=False)
        self.section_line.pack(fill="x")
        self.section_indicator=self.section_line.create_rectangle(0,0,0,2,outline="",fill=theme.LINE)
        bottom=ttk.Frame(main,style="Surface.TFrame",padding=(16,8));bottom.pack(side="bottom",fill="x")
        self.status_label=ttk.Label(bottom,textvariable=status,style="Surface.TLabel",justify="left",wraplength=650)
        self.status_label.pack(side="left",fill="x",expand=True)
        self.ref_label=ttk.Label(bottom,textvariable=ref_status,style="SurfaceMuted.TLabel",justify="right",wraplength=255)
        self.ref_label.pack(side="right",padx=(12,0))
        main.bind("<Configure>",lambda e:self.status_label.configure(wraplength=max(240,e.width-310)))
        self.content=ttk.Frame(main);self.content.pack(fill="both",expand=True)
        root.bind("<Control-k>",lambda _:self.open_palette(),add="+")
        root.bind("<Control-K>",lambda _:self.open_palette(),add="+")

    def install_updates(self,action):
        from dbd_tracker.journal_view import HoverTip
        self.update_icon=navigation_icon("updates",theme.MUTED,self.root)
        self.update_button=ttk.Button(self.footer,image=self.update_icon,compound="image",
                                      style="Toolbar.TButton",takefocus=True,command=lambda:self.run_shortcut(action))
        self.update_button.pack(side="right")
        self.update_tip=HoverTip(self.update_button)
        self.update_tip.text=self.L("Проверить обновления")

    def set_update_checking(self,checking):
        if self.update_button is not None:
            self.update_button.state(["disabled"] if checking else ["!disabled"])
            self.update_tip.text=self.L("Проверка обновлений..." if checking else "Проверить обновления")

    def install_notifications(self,action):
        self.notification_icons=(navigation_icon("notifications",theme.MUTED,self.root),
                                 navigation_icon("notifications",theme.MISSING_TEXT,self.root))
        self.notice_frames=tuple(navigation_icon("notifications",color,self.root) for color in
            ("#A9A2C1","#B6A8DC","#C0AFFF","#D8CCFF","#EDEEF2"))
        self.notification_button=ttk.Button(self.header,compound="left",style="Toolbar.TButton",
                                            command=lambda:self.run_shortcut(action))
        self.notification_button.pack(side="right",padx=(0,8))
        self.set_notification_count(self.notification_count)
        self.add_tool("notifications","Уведомления",action,("notifications","inbox","ошибки","обновления"),visible=False)

    def set_notification_count(self,count):
        previous=self.notification_count
        self.notification_count=count
        self.motion.cancel("notice")
        if self.notification_button is not None:
            suffix=("  "+("99+" if count>99 else str(count))) if count else ""
            self.notification_button.configure(text=self.L("Уведомления")+suffix,
                    image=self.notification_icons[int(count>0)])
            if count>previous:
                def draw(p):
                    if self.notification_button.winfo_exists():
                        self.notification_button.configure(image=self.notification_icons[int(count>0)] if p>=1 else self.notice_frames[min(4,round(p*4))])
                self.motion.animate("notice",draw,.16)

    def install_changelog(self,action,unread=False):
        from dbd_tracker.journal_view import HoverTip
        self.changelog_icons=(navigation_icon("changelog",theme.MUTED,self.root),
                              navigation_icon("changelog",theme.MUTED,self.root,unread=True),
                              navigation_icon("changelog",theme.MISSING_TEXT,self.root))
        self.changelog_button=ttk.Button(self.header,compound="image",style="Toolbar.TButton",
                                        takefocus=True,command=lambda:self.run_shortcut(action))
        self.changelog_button.pack(side="right",padx=(0,8))
        self.changelog_tip=HoverTip(self.changelog_button)
        self.set_changelog_unread(unread)
        self.add_tool("changelog","Что нового",action,("changelog","release notes","whats new","история изменений","версии"),visible=False)

    def set_changelog_unread(self,unread):
        self.changelog_unread=unread
        if self.changelog_button is not None:
            label=self.L("Что нового")
            self.changelog_button.configure(text=label,image=self.changelog_icons[2 if self.active=="changelog" else int(unread)])
            self.changelog_tip.text=label + (" · "+self.L("Доступны новые изменения") if unread else "")

    def add_nav(self,key,title,action,aliases=(),shortcut=""):
        self.icons[key]=(navigation_icon(key,theme.MUTED,self.root,marker=""),navigation_icon(key,theme.TEXT,self.root,marker=theme.ACCENT))
        b=ttk.Button(self.navigation,text=self.L(title),image=self.icons[key][0],compound="left",command=action,style="Nav.TButton",takefocus=True)
        b.pack(fill="x",pady=2)
        self.nav[key]=(b,title)
        self.commands.append(Command(key,title,action,aliases,shortcut))
        if shortcut:
            self.root.bind(f"<Control-Key-{shortcut[-1]}>",lambda _,action=action:self.run_shortcut(action),add="+")
        return b

    def add_tool(self,key,title,action,aliases=(),visible=True):
        if visible:
            self.icons[key]=(navigation_icon(key,theme.MUTED,self.root,marker=""),navigation_icon(key,theme.TEXT,self.root,marker=theme.ACCENT))
            b=ttk.Button(self.tools,text=self.L(title),image=self.icons[key][0],compound="left",command=action,style="Nav.TButton",takefocus=True)
            b.pack(fill="x",pady=2)
            self.nav[key]=(b,title)
        self.commands.append(Command(key,title,action,aliases))

    def run_shortcut(self,action):
        if self.can_open_commands():action()
        return "break"

    def animate_navigation(self,key):
        """Animate only fixed-size image pixels, never Tk geometry or stacking."""
        self.motion.cancel("navigation")
        item=self.nav.get(key)
        if item is None:return
        button=item[0]
        if not self.motion.allowed():return
        if key not in self.nav_frames:
            self.nav_frames[key]=tuple(
                navigation_icon(key,blend(theme.MUTED,theme.TEXT,i/6),self.root,
                                marker=blend(theme.NAV_ACTIVE,theme.ACCENT,i/6),
                                marker_progress=i/6)
                for i in range(6))+(self.icons[key][1],)
        frames=self.nav_frames[key]
        def draw(p):
            if button.winfo_exists():
                button.configure(image=frames[min(len(frames)-1,round(p*(len(frames)-1)))])
        self.motion.animate("navigation",draw,SECTION_SECONDS)

    def _reset_section(self):
        self.motion.cancel("section")
        if self.transition_heading is not None:
            label=self.transition_heading
            self.transition_heading=None
            if label.winfo_exists():label.configure(style="Heading.TLabel")
        self.section_line.coords(self.section_indicator,0,0,0,2)

    def animate_section(self,page):
        """Keep content visible and interactive while the title and accent resolve."""
        self._reset_section()
        if not self.motion.allowed():return
        # Only the first page heading, not all labels/tables or live counters.
        candidates=[page]
        for _ in range(4):
            next_level=[]
            for container in candidates:
                for child in container.winfo_children():
                    if isinstance(child,ttk.Label) and child.cget("style")=="Heading.TLabel":
                        self.transition_heading=child
                        break
                    if isinstance(child,ttk.Frame):next_level.append(child)
                if self.transition_heading is not None:break
            if self.transition_heading is not None:break
            candidates=next_level[:20]
        def draw(p):
            if p>=1:
                self._reset_section()
                return
            width=min(max(1,self.section_line.winfo_width()),round(24+120*p))
            self.section_line.coords(self.section_indicator,0,0,width,2)
            self.section_line.itemconfigure(self.section_indicator,fill=blend(theme.ACCENT,theme.LINE,p))
            if self.transition_heading is not None and self.transition_heading.winfo_exists():
                self.transition_heading.configure(style=self.heading_frames[round(p*6)])
        self.motion.animate("section",draw,SECTION_SECONDS)

    def show(self,key,page):
        if page is None or not page.winfo_exists():return
        self.button_motion.settle()
        self.pages={k:p for k,p in self.pages.items() if p.winfo_exists()}
        if self.pages.get(key) is not page:
            self.pages[key]=page
            def remove(event):
                if event.widget is page and self.pages.get(key) is page:
                    self.pages.pop(key,None)
            page.bind("<Destroy>",remove,add="+")
        for active,p in self.pages.items():
            if p.winfo_exists() and active!=key:p.pack_forget()
        page.pack(fill="both",expand=True)
        changed=self.active!=key
        self.active=key
        self.set_changelog_unread(self.changelog_unread)
        for k,(b,title) in self.nav.items():
            active_nav=k==key or (key=="timeline" and k=="history") or (key in ("heatmap","map_stats","sessions","matchups") and k=="statistics")
            b.configure(style="NavActive.TButton" if active_nav else "Nav.TButton",image=self.icons[k][int(active_nav)])
        page.lift()
        self.motion.cancel("navigation")
        if changed:
            active_key="history" if key=="timeline" else "statistics" if key in ("heatmap","map_stats","sessions","matchups") else key
            self.animate_navigation(active_key)
            self.animate_section(page)

    def relocalize(self):
        for b,title in self.nav.values():b.configure(text=self.L(title))
        self.command_button.configure(text=self.L("Команды")+"   Ctrl+K")
        self.shortcut.configure(text="F9  ·  "+self.L("Запись матча"))
        self.set_notification_count(self.notification_count)
        self.set_changelog_unread(self.changelog_unread)
        if self.update_button is not None:self.update_tip.text=self.L("Проверить обновления")

    def open_palette(self):
        if self.palette is not None and self.palette.winfo_exists():
            self.palette.lift();return "break"
        if not self.can_open_commands():return "break"
        pop=tk.Toplevel(self.root);self.palette=pop
        pop.title(self.L("Команды"));pop.configure(bg=theme.BG);pop.transient(self.root)
        from dbd_tracker.journal_view import cursor_workarea
        owner=(self.root.winfo_rootx(),self.root.winfo_rooty(),self.root.winfo_width(),self.root.winfo_height())
        x,y,width,height=palette_bounds(owner,cursor_workarea(self.root,owner[0]+owner[2]//2,owner[1]+owner[3]//2))
        pop.geometry(f"{width}x{height}" if sys.platform=="win32" else f"{width}x{height}{x:+d}{y:+d}")
        pop.resizable(False,False);theme.dark_titlebar(pop)
        frame=ttk.Frame(pop,padding=16);frame.pack(fill="both",expand=True)
        q=tk.StringVar(master=pop);entry=ttk.Entry(frame,textvariable=q,font=("Segoe UI",12))
        ttk.Label(frame,text=self.L("Найти раздел или действие"),style="Muted.TLabel").pack(anchor="w",pady=(0,6))
        entry.pack(fill="x",pady=(0,8))
        hint=ttk.Label(frame,text=self.L("↑ ↓  Выбрать   ·   Enter  Открыть   ·   Esc  Закрыть"),style="Muted.TLabel")
        hint.pack(side="bottom",anchor="w",pady=(8,0))
        listbox=ttk.Frame(frame);listbox.pack(fill="both",expand=True)
        tree=ttk.Treeview(listbox,columns=("command","shortcut"),show="",selectmode="browse")
        tree.column("command",width=410,anchor="w",stretch=True);tree.column("shortcut",width=80,anchor="e",stretch=False)
        sc=ttk.Scrollbar(listbox,orient="vertical",command=tree.yview);tree.configure(yscrollcommand=sc.set)
        sc.pack(side="right",fill="y");tree.pack(fill="both",expand=True)
        visible=[]
        def refresh(*_):
            visible[:]=search_commands([Command(c.key,self.L(c.title),c.action,(c.title,*c.aliases),c.shortcut) for c in self.commands],q.get())
            tree.delete(*tree.get_children())
            for i,c in enumerate(visible):tree.insert("","end",iid=str(i),values=(c.title,c.shortcut))
            if visible:tree.selection_set("0");tree.see("0")
        def navigate(delta):
            if visible:
                sel=tree.selection();i=int(sel[0]) if sel else 0
                i=max(0,min(len(visible)-1,i+delta));tree.selection_set(str(i));tree.see(str(i))
            return "break"
        def dismiss():
            self.palette=None
            pop.destroy()
        def destroyed(event):
            if event.widget is pop and self.palette is pop:self.palette=None
        pop.bind("<Destroy>",destroyed,add="+")
        def invoke(*_):
            sel=tree.selection()
            if not sel:return "break"
            c=visible[int(sel[0])]
            dismiss()
            if self.can_open_commands():c.action()
            return "break"
        q.trace_add("write",refresh)
        pop.bind("<Down>",lambda _:navigate(1));pop.bind("<Up>",lambda _:navigate(-1))
        pop.bind("<Return>",invoke);pop.bind("<Escape>",lambda _:(dismiss(),"break")[1])
        tree.bind("<Double-1>",invoke);pop.protocol("WM_DELETE_WINDOW",dismiss)
        refresh()
        opened=False
        def finish_open(event=None):
            nonlocal opened
            if opened or self.palette is not pop or not pop.winfo_exists():return
            if event is not None and event.widget is not pop:return
            if not pop.winfo_viewable():return
            if sys.platform=="win32":
                from ctypes import wintypes as w
                u=ctypes.windll.user32
                u.GetAncestor.argtypes=[w.HWND,w.UINT];u.GetAncestor.restype=w.HWND
                u.SetWindowPos.argtypes=[w.HWND,w.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,w.UINT]
                u.SetWindowPos.restype=w.BOOL
                hwnd=u.GetAncestor(pop.winfo_id(),2) or pop.winfo_id()
                u.SetWindowPos(hwnd,None,x,y,0,0,0x0001|0x0004|0x0010)
            try:pop.grab_set()
            except tk.TclError:return
            opened=True
            entry.focus_set()
            # Keep native popup opacity unchanged. Layered Tk windows can
            # interact badly with Windows focus and grab processing.
        # A hidden/minimized parent can prevent Visibility events indefinitely.
        # Never enter a nested Tk event loop waiting for the OS to show a window.
        pop.bind("<Map>",finish_open,add="+")
        pop.bind("<Visibility>",finish_open,add="+")
        finish_open()
        return "break"


def open_overview(parent,fetch_matches,language,display_character,format_date,outcome,open_history,open_match,*,portraits=None):
    L=lambda s:translate(language,s)
    page=ttk.Frame(parent,padding=(20,20))
    ttk.Label(page,text=L("Обзор"),style="Heading.TLabel").pack(anchor="w")
    capture=ttk.Frame(page,style="Card.TFrame",padding=(16,14));capture.pack(fill="x",pady=(14,16))
    ttk.Label(capture,text="F9",style="Shortcut.TLabel").pack(side="left",padx=(0,14))
    instructions=ttk.Frame(capture,style="Surface.TFrame");instructions.pack(side="left",fill="x",expand=True)
    ttk.Label(instructions,text=L("Запись матча"),style="SurfaceHeading.TLabel").pack(anchor="w")
    ttk.Label(instructions,text=L("Нажми F9 на итоговом экране матча."),style="SurfaceMuted.TLabel",wraplength=550).pack(anchor="w",pady=(4,0))
    metrics=ttk.Frame(page);metrics.pack(fill="x",pady=(0,22))
    values=[]
    for i,label in enumerate(("Всего матчей","За 7 дней","Процент побегов","Процент убийств")):
        box=ttk.Frame(metrics,padding=(0,2,12,2));box.grid(row=0,column=i,sticky="nsew")
        metrics.columnconfigure(i,weight=1,uniform="overview")
        ttk.Label(box,text=L(label),style="Muted.TLabel",wraplength=140).pack(anchor="w")
        v=tk.StringVar(master=page,value="—");values.append(v)
        ttk.Label(box,textvariable=v,style="Metric.TLabel").pack(anchor="w",pady=(4,0))
    row=ttk.Frame(page);row.pack(fill="x",pady=(0,8))
    ttk.Label(row,text=L("Последние матчи"),style="Section.TLabel").pack(side="left")
    ttk.Button(row,text=L("Вся история"),style="Toolbar.TButton",command=open_history).pack(side="right")
    tf=ttk.Frame(page);tf.pack(fill="both",expand=True)
    tree=ttk.Treeview(tf,columns=("date","role","character","result"),show="headings",selectmode="browse",height=6)
    for c,label,w in (("date","Дата",152),("role","Моя роль",110),("character","Мой персонаж",210),("result","Мой итог",105)):
        tree.heading(c,text=L(label),anchor="w");tree.column(c,width=w,minwidth=70,anchor="w",stretch=c in ("date","character"))
    pictures=PortraitRows(tree,portraits)
    tree.tag_configure("killer",foreground=theme.KILLER);tree.tag_configure("survivor",foreground=theme.SURVIVOR)
    sc=ttk.Scrollbar(tf,orient="vertical",command=tree.yview);tree.configure(yscrollcommand=sc.set)
    sc.pack(side="right",fill="y");tree.pack(fill="both",expand=True)
    def edit(*_):
        sel=tree.selection()
        if sel:open_match(int(sel[0]),page)
    tree.bind("<Double-1>",edit);tree.bind("<Return>",edit)
    empty=tk.StringVar(master=page);ttk.Label(page,textvariable=empty,style="Muted.TLabel").pack(anchor="w",pady=(8,0))
    def refresh():
        matches=list(fetch_matches())
        stats=summarize(matches);recent=filter_matches(matches,7,datetime.now().astimezone())
        for var,val in zip(values,(number(stats.total),number(len(recent)),percent(stats.survivor.escape_rate,language),percent(stats.killer.kill_rate,language))):var.set(val)
        tree.delete(*tree.get_children());pictures.clear()
        for m in matches[:8]:
            tree.insert("","end",iid=str(m.id),image=pictures.image(m.role,m.character),values=(format_date(m.date),L({"survivor":"Выживший","killer":"Убийца"}.get(m.role,"Не определена")),display_character(m.character),L(outcome(m))),tags=(m.role,))
        empty.set("" if matches else L("Матчи не найдены."))
    page.refresh_overview=refresh;refresh();return page
