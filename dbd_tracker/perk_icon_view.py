"""Tk image ownership for perk tables and editable slot previews."""
import tkinter as tk
from tkinter import ttk
from PIL import ImageTk
from dbd_tracker.perk_icons import build_image, perk_tile


class PerkRows:
    """A native tree column supports one composite image per visible data row."""
    def __init__(self, tree, artwork, title, slots=4):
        self.tree, self.artwork, self.title = tree, artwork, title
        self.images = {}
        self.slots = slots
        ttk.Style(tree).configure("Perk.Treeview", rowheight=43)
        self.enable(slots)

    def enable(self, slots):
        self.slots = slots
        width = slots * 34 + (slots - 1) * 4 + 24
        self.tree.configure(show="tree headings", style="Perk.Treeview")
        self.tree.column("#0", width=width, minwidth=width, stretch=False, anchor="w")
        self.tree.heading("#0", text=self.title, anchor="w")

    def disable(self):
        self.tree.configure(show="headings", style="Treeview")

    def clear(self):
        self.images.clear()

    def image(self, role, values):
        key = (role, tuple(values))
        if key not in self.images:
            im = build_image(self.artwork, role, key[1])
            if im is None:
                return ""
            self.images[key] = ImageTk.PhotoImage(im, master=self.tree)
        return self.images[key]


class PerkSlot(ttk.Label):
    """Keeps the active photo alive in the widget's own Tcl interpreter."""
    def __init__(self, parent, artwork, size=36, **kwargs):
        super().__init__(parent, **kwargs)
        self.artwork, self.size = artwork, size
        self.photo = None

    def show(self, role, value):
        self.photo = ImageTk.PhotoImage(perk_tile(self.artwork, role, value, self.size), master=self)
        self.configure(image=self.photo)
