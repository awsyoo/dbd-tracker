"""Shared portrait rendering with Tk interpreter-local PhotoImage ownership."""
from tkinter import ttk
from PIL import ImageTk
from dbd_tracker.character_artwork import portrait_tile


class PortraitRows:
    def __init__(self, tree, artwork, *, enable=True):
        self.tree,self.artwork=tree,artwork
        self.images={}
        if enable:self.enable()

    def enable(self):
        ttk.Style(self.tree).configure("Portrait.Treeview",rowheight=47)
        self.tree.configure(show="tree headings",style="Portrait.Treeview")
        self.tree.column("#0",width=62,minwidth=62,stretch=False,anchor="w")
        self.tree.heading("#0",text="")

    def clear(self):
        self.images.clear()

    def image(self, role, character):
        key=(role,character)
        if key not in self.images:
            self.images[key]=ImageTk.PhotoImage(portrait_tile(self.artwork,role,character),master=self.tree)
        return self.images[key]


class PortraitLabel(ttk.Label):
    def __init__(self,parent,artwork,width=38,height=40,**kwargs):
        super().__init__(parent,**kwargs)
        self.artwork,self.width,self.height=artwork,width,height
        self.photo=None

    def show(self,role,character):
        self.photo=ImageTk.PhotoImage(portrait_tile(self.artwork,role,character,self.width,self.height),master=self)
        self.configure(image=self.photo)
