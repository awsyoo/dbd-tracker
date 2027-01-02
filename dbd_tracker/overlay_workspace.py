"""Styled overlay switcher, consistent with the desktop workspace."""
import tkinter as tk
from tkinter import ttk
from dbd_tracker import desktop_theme as theme
from dbd_tracker.desktop_shell import navigation_icon
from dbd_tracker.ui_motion import Motion, preference, blend, SECTION_SECONDS


class OverlayTabs(ttk.Frame):
    def __init__(self,parent,language,factories):
        super().__init__(parent)
        self.active=None
        self.pages={}
        self.buttons={}
        self.markers={}
        self.icons={}
        self.factories=dict(factories)
        self.motion=Motion(self,lambda:preference(self))
        tr=lambda ru,en:ru if language=="ru" else en
        self.bar=ttk.Frame(self,padding=(20,10,20,0))
        self.bar.pack(fill="x")
        labels={"maps":tr("Карты","Maps"),"timers":tr("Таймеры","Timers"),
                "streamers":tr("Стримеры","Streamers"),"layout":tr("Расположение","Layout"),
                "diagnostics":tr("Диагностика","Diagnostics")}
        glyphs={"maps":"overlays","timers":"history","streamers":"streamers","layout":"overlays","diagnostics":"history"}
        for key in labels:
            if key not in self.factories:continue
            cell=ttk.Frame(self.bar);cell.pack(side="left",padx=(0,6))
            self.icons[key]=(navigation_icon(glyphs[key],theme.MUTED,self),navigation_icon(glyphs[key],theme.TEXT,self))
            button=ttk.Button(cell,text=labels[key],image=self.icons[key][0],compound="left",
                              style="Tab.TButton",command=lambda k=key:self.show(k),width=14)
            button.pack(fill="x")
            marker=tk.Frame(cell,bg=theme.BG,height=2);marker.pack(fill="x",pady=(3,0))
            self.buttons[key]=button;self.markers[key]=marker
        ttk.Separator(self).pack(fill="x",padx=20)
        self.content=ttk.Frame(self)
        self.content.pack(fill="both",expand=True)
        self.show("maps")

    def show(self,key):
        if key==self.active:return
        self.motion.cancel("tab")
        if key not in self.pages:self.pages[key]=self.factories[key](self.content)
        if self.active:self.pages[self.active].pack_forget()
        self.active=key
        self.pages[key].pack(fill="both",expand=True)
        if hasattr(self.pages[key],"refresh_layout"):self.pages[key].refresh_layout()
        for name,button in self.buttons.items():
            active=name==key
            button.configure(style="TabActive.TButton" if active else "Tab.TButton",image=self.icons[name][int(active)])
            self.markers[name].configure(bg=theme.ACCENT if active else theme.BG)
        self.motion.animate("tab",lambda p:self.markers[key].configure(
            bg=blend(theme.SELECTION,theme.ACCENT,p)),SECTION_SECONDS)
