"""Local character portraits, tied to canonical character identities and roles."""
from pathlib import PurePosixPath
import re
from PIL import Image, ImageDraw, ImageOps
from dbd_tracker.perk_icons import PerkArtwork, _font, perk_initials
from dbd_tracker import desktop_theme as theme

PORTRAIT_NAME = re.compile(r"(?:T_UI_)?([KS])([0-9]{2,3})_(.+)_Portrait\.png", re.I)
# Explicit technical names from the local Default Icons catalogue. K34/K37
# verified against the character IDs of The Good Guy and The Dark Lord.
TECHNICAL_NAMES = {
    ("K34", "theyerkes"): "THE GOOD GUY",
    ("K37", "thedracula"): "THE DARK LORD",
    ("S12", "detectivedavidtapp"): "DAVID TAPP",
    ("S54", "aurora"): "AURORA STARDOTTER",
}


def portrait_match(filename):
    return PORTRAIT_NAME.fullmatch(PurePosixPath(filename.replace("\\", "/")).name)


class CharacterArtwork(PerkArtwork):
    def __init__(self, folder, catalog, canonical_character):
        self.catalog = catalog
        self.canonical_character = canonical_character
        super().__init__(folder, self._canonical, self.resolve)

    @staticmethod
    def accepts_path(name):
        return portrait_match(name) is not None

    def _canonical(self, name, role):
        if not isinstance(name, str) or not name:
            return None
        base = self.canonical_character(name)
        return base if self.catalog.get(base, {}).get("role") == role else None

    def resolve(self, filename):
        match = portrait_match(filename)
        if not match:
            return None
        prefix, number, name = match.groups()
        role = "killer" if prefix.upper() == "K" else "survivor"
        alias = TECHNICAL_NAMES.get((prefix.upper() + number, name.casefold()), name)
        base = self._canonical(alias, role)
        return (role, base) if base else None


def portrait_tile(artwork, role, character, width=38, height=40):
    canonical = artwork._canonical(character, role) if artwork else character
    key = (role, canonical, width, height)
    if artwork and key in artwork._tiles:
        artwork._tiles.move_to_end(key)
        return artwork._tiles[key]
    im = artwork.image(role, canonical) if artwork and canonical else None
    scale = 3
    w, h = width * scale, height * scale
    result = Image.new("RGBA", (w, h))
    draw = ImageDraw.Draw(result)
    bg, border, fg = {
        "killer": ("#35262B", "#735058", theme.KILLER),
        "survivor": ("#27333B", "#4A646E", theme.SURVIVOR),
    }.get(role, (theme.FIELD, theme.BORDER, theme.MUTED))
    draw.rounded_rectangle((1, 1, w-2, h-2), radius=7*scale, fill=bg, outline=border, width=scale)
    if im is not None:
        fit = ImageOps.contain(im, (w-4*scale, h-4*scale), Image.Resampling.LANCZOS)
        result.alpha_composite(fit, ((w-fit.width)//2, (h-fit.height)//2))
    else:
        # Generic typography, not a recreation of a character's portrait.
        text = perk_initials(canonical.removeprefix("THE ")) if canonical else "?"
        draw.text((w//2,h//2),text,fill=fg,font=_font(int(width*.35*scale)),anchor="mm")
    result=result.resize((width,height),Image.Resampling.LANCZOS)
    if artwork:
        artwork._tiles[key]=result
        if len(artwork._tiles)>512:artwork._tiles.popitem(last=False)
    return result


def favorite_characters(matches, canonical):
    """Most frequently used known character per role; deterministic tie-break."""
    from collections import Counter
    counts = {"killer": Counter(), "survivor": Counter()}
    for m in matches:
        key = canonical(m.character, m.role) if m.role in counts else None
        if key:counts[m.role][key] += 1
    return {role: min(c.items(), key=lambda pair:(-pair[1],pair[0])) for role,c in counts.items() if c}
