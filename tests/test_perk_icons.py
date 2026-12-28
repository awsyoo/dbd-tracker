import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile
from PIL import Image, ImageDraw
from dbd_tracker.perk_icons import PerkArtwork, build_image, perk_tile, NOT_RECORDED
from dbd_tracker import tracker


def synthetic_png():
    im = Image.new("RGBA", (180, 160))
    ImageDraw.Draw(im).ellipse((36, 30, 144, 130), fill="white")
    f = io.BytesIO()
    im.save(f, format="PNG")
    return f.getvalue()


def artwork_at(folder):
    return PerkArtwork(folder, tracker.canonical_perk, tracker.perk_icon_name)


class PerkIconTests(unittest.TestCase):
    def test_local_import_canonical_alias_and_bounds(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            artwork = artwork_at(root/"local")
            self.assertIsNone(artwork.image("survivor", "Adrenaline"))
            archive = root/"pack.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("Perks/../../iconPerks_Adrenaline.png", synthetic_png())
                z.writestr("Perks/iconPerks_DecisiveStrike.png", synthetic_png())
                z.writestr("Perks/iconPerks_UnmappedName.png", synthetic_png())
                z.writestr("Perks/iconPerks_IronWill.png", b"not a png")
                z.writestr("Portraits/ignore.png", synthetic_png())
            count, skipped = artwork.import_pack(archive)
            self.assertEqual((count, skipped), (2, 2))
            self.assertEqual(artwork.path("survivor", "Decisive Strike"), artwork.path("survivor", "Will to Live"))
            self.assertIsNotNone(artwork.image("survivor", "Will to Live"))
            self.assertIsNone(artwork.image("killer", "Adrenaline"))
            self.assertEqual(len(list((root/"local").rglob("*.png"))), 2)
            for p in (root/"local").rglob("*.png"):
                with Image.open(p) as im:
                    self.assertLessEqual(max(im.size),96)
            self.assertFalse((root/"iconPerks_Adrenaline.png").exists())
            self.assertEqual(artwork.generation, 1)

    def test_distinct_states_and_composite(self):
        values = ("Adrenaline", None, "", NOT_RECORDED)
        images = [perk_tile(None,"survivor",v) for v in values]
        self.assertEqual(len({im.tobytes() for im in images}),4)
        self.assertEqual(build_image(None,"survivor",values).size,(148,34))
        self.assertIsNone(build_image(None,"survivor",()))
        self.assertEqual(build_image(None,"killer",("No Way Out",)).size,(34,34))

    def test_directory_import(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);pack=root/"source";pack.mkdir()
            (pack/"iconPerks_Adrenaline.png").write_bytes(synthetic_png())
            artwork=artwork_at(root/"local")
            self.assertEqual(artwork.import_pack(pack), (1,0))
            self.assertIsNotNone(artwork.image("survivor","Adrenaline"))

    @unittest.skipUnless(sys.platform=="win32" or os.environ.get("DISPLAY"),"Requires desktop")
    def test_tree_and_slot_own_images(self):
        import tkinter as tk
        from tkinter import ttk
        from dbd_tracker import desktop_theme as theme
        from dbd_tracker.perk_icon_view import PerkRows,PerkSlot
        root=tk.Tk()
        try:
            theme.apply_theme(root)
            tree=ttk.Treeview(root,columns=("name",),show="headings")
            tree.pack(fill="both",expand=True)
            images=PerkRows(tree,None,"",4)
            tree.insert("","end",iid="one",image=images.image("survivor",("Adrenaline",None,"","Iron Will")),values=("Build",))
            slot=PerkSlot(root,None);slot.pack();slot.show("survivor","Iron Will")
            root.update()
            self.assertTrue(tree.item("one","image"))
            self.assertTrue(slot.photo)
            images.disable()
            tree.delete("one");images.clear()
            images.enable(1)
            self.assertEqual(len(images.images),0)
        finally:
            root.destroy()


if __name__=="__main__":
    unittest.main()
