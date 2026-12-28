"""Optional, user-supplied perk artwork. No downloads or recognition changes."""
from collections import OrderedDict
from hashlib import sha256
from functools import lru_cache
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import os
import tempfile
import zipfile

from PIL import Image, ImageDraw, ImageFont, ImageOps
from dbd_tracker import desktop_theme as theme

MAX_FILE = 4_000_000
MAX_FILES = 12_000
MAX_TOTAL = 160_000_000
THUMBNAIL = 96
NOT_RECORDED = object()


def accepts_path(name):
    path = PurePosixPath(name.replace("\\", "/"))
    return path.suffix.lower() == ".png" and (
        "perks" in (p.casefold() for p in path.parts) or re.search(r"iconperks?", path.stem, re.I))


def perk_initials(name):
    words = re.findall(r"[A-Za-z0-9]+", name.split(" (", 1)[0])
    if not words:
        return "·"
    return (words[0][:2] if len(words) == 1 else words[0][0] + words[-1][0]).upper()


class PerkArtwork:
    accepts_path = staticmethod(accepts_path)
    def __init__(self, folder, canonical, resolve_filename):
        self.folder = Path(folder)
        self.canonical = canonical
        self.resolve_filename = resolve_filename
        self.generation = 0
        self._cache = OrderedDict()
        self._tiles = OrderedDict()

    def path(self, role, name):
        key = self.canonical(name, role)
        if not key or role not in ("survivor", "killer"):
            return None
        stem = sha256(key.encode("utf-8")).hexdigest()[:32]
        return self.folder / role / (stem + ".png")

    def import_pack(self, location):
        """Retain only small display thumbnails, never archive paths or game files."""
        location = Path(location)
        seen = set()
        imported = skipped = total = examined = 0

        def ingest(filename, size, read):
            nonlocal imported, skipped, total, examined
            if not self.accepts_path(filename):
                return
            examined += 1
            if examined > MAX_FILES or total + size > MAX_TOTAL:
                raise ValueError("Icon pack exceeds import limits")
            if not 0 < size <= MAX_FILE:
                skipped += 1
                return
            total += size
            match = self.resolve_filename(filename)
            path = self.path(*match) if match else None
            if path is None:
                skipped += 1
                return
            if path in seen:
                return
            try:
                raw = read()
                if len(raw) != size:
                    skipped += 1
                    return
                with Image.open(BytesIO(raw)) as im:
                    if im.format != "PNG" or not 1 <= im.width <= 2048 or not 1 <= im.height <= 2048:
                        skipped += 1
                        return
                    icon = im.convert("RGBA")
                    bbox = icon.getbbox()
                    if bbox is None:
                        skipped += 1
                        return
                    icon = ImageOps.contain(icon.crop(bbox), (THUMBNAIL, THUMBNAIL), Image.Resampling.LANCZOS)
            except (OSError, ValueError, zipfile.BadZipFile, Image.DecompressionBombError):
                skipped += 1
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = None
            try:
                with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as f:
                    tmp = Path(f.name)
                    icon.save(f, format="PNG")
                os.replace(tmp, path)
            finally:
                if tmp is not None:
                    tmp.unlink(missing_ok=True)
            imported += 1
            seen.add(path)

        try:
            if location.is_dir():
                for p in sorted(location.rglob("*")):
                    if p.is_file() and not p.is_symlink() and self.accepts_path(str(p.relative_to(location))):
                        ingest(str(p.relative_to(location)), p.stat().st_size, p.read_bytes)
            elif zipfile.is_zipfile(location):
                with zipfile.ZipFile(location) as archive:
                    for info in sorted(archive.infolist(), key=lambda i: i.filename.casefold()):
                        if not info.is_dir():
                            ingest(info.filename, info.file_size, lambda info=info: archive.read(info))
            else:
                raise ValueError("Choose a ZIP or folder containing PNG icons")
        finally:
            self.generation += 1
            self._cache.clear()
            self._tiles.clear()
        return imported, skipped

    def image(self, role, name):
        path = self.path(role, name)
        if path is None:
            return None
        if path in self._cache:
            self._cache.move_to_end(path)
            return self._cache[path]
        result = None
        try:
            with Image.open(path) as im:
                if im.format == "PNG" and im.width <= THUMBNAIL and im.height <= THUMBNAIL:
                    result = im.convert("RGBA")
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
        self._cache[path] = result
        if len(self._cache) > 512:
            self._cache.popitem(last=False)
        return result


@lru_cache(maxsize=8)
def _font(size):
    for filename in ("segoeuib.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(filename, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _render_tile(artwork, role, value, size=34):
    """Distinct local UI tile; monograms are not replicas of game icons."""
    scale = 3
    w = size * scale
    tile = Image.new("RGBA", (w, w))
    draw = ImageDraw.Draw(tile)
    icon = artwork.image(role, value) if artwork is not None and isinstance(value, str) and value else None
    if value is None:
        bg, border, fg, label = theme.MISSING_BG, theme.MISSING_BORDER, theme.MISSING_TEXT, "?"
    elif value is NOT_RECORDED:
        bg, border, fg, label = theme.BG, theme.LINE, theme.MUTED, "·"
    elif not value:
        bg, border, fg, label = theme.BG, theme.BORDER, theme.MUTED, "–"
    else:
        bg, border, fg, label = ("#343047", "#625575", "#E4D8F5", "") if icon else (
            theme.FIELD, theme.BORDER, theme.MUTED, perk_initials(value))
    draw.rounded_rectangle((1, 1, w-2, w-2), radius=6*scale, fill=bg, outline=border, width=scale)
    if icon is not None:
        im = ImageOps.contain(icon, (w-12*scale, w-12*scale), Image.Resampling.LANCZOS)
        tile.alpha_composite(im, ((w-im.width)//2, (w-im.height)//2))
    else:
        font = _font(int(size*.39*scale))
        # Basic ASCII works even with a restricted PIL default font.
        label = {"·":".", "–":"-"}.get(label,label)
        draw.text((w//2, w//2), label, fill=fg, font=font, anchor="mm")
    return tile.resize((size, size), Image.Resampling.LANCZOS)



def perk_tile(artwork, role, value, size=34):
    if artwork is None:
        return _render_tile(None, role, value, size)
    key = (role, value, size)
    cache = artwork._tiles
    if key not in cache:
        cache[key] = _render_tile(artwork, role, value, size)
        if len(cache) > 1024:
            cache.popitem(last=False)
    else:
        cache.move_to_end(key)
    return cache[key]


def build_image(artwork, role, values, size=34, gap=4):
    values = tuple(values)[:4]
    if not values:
        return None
    composite = Image.new("RGBA", (len(values)*size+(len(values)-1)*gap, size))
    for i, value in enumerate(values):
        composite.alpha_composite(perk_tile(artwork, role, value, size), (i*(size+gap), 0))
    return composite
