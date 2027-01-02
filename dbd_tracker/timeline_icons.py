"""One presentation catalog for saved and live events.

Only the agreed filenames are used. Missing PNGs have no substitute artwork.
The installer contains source references, not copied game textures.
"""
from dataclasses import dataclass
from pathlib import Path
from PIL import Image, ImageTk, ImageOps
import json
from io import BytesIO
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from dbd_tracker import desktop_theme as theme
from dbd_tracker.timeline_catalog import notification_details

@dataclass(frozen=True)
class IconSpec:
    filename: str | None
    symbol: str
    color: str

def spec(filename, symbol, color=theme.TEXT):
    return IconSpec(filename, symbol, color)

def activity(name, symbol, color=theme.OK):
    return spec("T_survivorActivity_"+name+".png",symbol,color)

HEAL=activity("iconHealing","health")
KILL=spec("Atl_Hud_PB_Kill.png","death",theme.KILLER)
GEN=activity("iconGenerator","generator")
EXIT=spec("IconHelp_exitGates.png","exit",theme.OK)
HOOK=spec("IconHelpLoading_hook.png","hook",theme.ACCENT)
UNHOOK=spec("IconHelp_safeUnhook.png","unhook",theme.OK)
DOWN=spec("IconHelp_dying.png","down",theme.KILLER)
CARRY=spec("IconHelp_carrySurvivor.png","carry",theme.UNCERTAIN_TEXT)
CHASE=spec("IconHelp_chase.png","chase",theme.UNCERTAIN_TEXT)
HATCH=spec("IconHelp_hatch.png","hatch")
UNKNOWN=spec(None,"info",theme.MUTED)
EVENTS={
    "injured":spec("IconHelp_injured.png","injury",theme.KILLER),
    "healed":HEAL,"recovered":HEAL,"free":spec("IconHelp_healthy.png","person",theme.OK),
    "downed":DOWN,"dropped":DOWN,"carried":CARRY,"released":CARRY,
    "hooked":HOOK,"unhook":UNHOOK,"hook_stage":spec("IconHelp_hookStruggle.png","hook",theme.ACCENT),
    "dead":KILL,"sacrificed":KILL,"escaped":EXIT,"generator":GEN,"generators_complete":GEN,
    "exit_ready":EXIT,"gate_open":spec("IconHelp_endGame.png","clock",theme.KILLER),
    "hatch_open":HATCH,"hatch_closed":HATCH,"disconnect":spec(None,"disconnect",theme.MUTED),
    "deep_wound":spec("IconStatusEffects_deepWound.png","injury",theme.UNCERTAIN_TEXT),
    "deep_wound_end":HEAL,"chase":CHASE,"repair":GEN,"self_heal":activity("iconHealingSelf","health"),
    "heal_other":HEAL,"bless_totem":activity("iconTotemsBlessing","totem"),
    "cleanse_totem":activity("iconTotems","totem",theme.TEXT),
    "killer_interaction":activity("iconKiller","power",theme.UNCERTAIN_TEXT),
    "open_exit":activity("iconGates","exit"),"invocation":activity("Invocation","ritual"),
    "open_chest":activity("iconChests","chest"),"mend_self":HEAL,
    "recover_dying":activity("iconRecovery","health"),
    "start":spec(None,"play",theme.OK),"end":spec(None,"stop"),
    "interrupted":spec(None,"stop",theme.UNCERTAIN_TEXT),"gap":spec(None,"disconnect",theme.UNCERTAIN_TEXT),
    "resume":spec(None,"play",theme.OK),"bot_present":spec(None,"person",theme.MUTED),
}
SCORE={
    "repair":GEN,"healing":HEAL,"hook_rescue":UNHOOK,"safe_hook_rescue":UNHOOK,
    "hook_score":HOOK,"first_hook_score":HOOK,"struggle_score":HOOK,
    "escape_score":spec("DailyRitualIcon_survival.png","exit",theme.OK),"kill_score":KILL,"bleedout_score":KILL,"sacrifice_score":KILL,
    "totem_cleansing":EVENTS["cleanse_totem"],"disconnect_score":EVENTS["disconnect"],
    **{k:spec("DailyRitualIcon_objectives.png","generator") for k in ("good_skill_check","great_skill_check")},
}

def icon_spec(event):
    kind=event.get("type","")
    if kind=="score":
        detail=notification_details(event.get("payload",{}).get("event",""))
        if detail.get("semantic") in SCORE:return SCORE[detail["semantic"]]
        category=detail.get("score_category")
        if category in {"objectives","survival","altruism","boldness","brutality","deviousness","hunter","sacrifice"}:
            return spec("DailyRitualIcon_"+category+".png",
                        {"objectives":"generator","survival":"exit","altruism":"health","boldness":"chase","brutality":"injury","deviousness":"power","hunter":"chase","sacrifice":"hook"}[category])
        return UNKNOWN
    if kind in EVENTS:return EVENTS[kind]
    for suffix in ("_interval","_start","_end"):
        if kind.endswith(suffix):return EVENTS.get(kind[:-len(suffix)],UNKNOWN)
    return UNKNOWN

SOURCE_FILE=Path(__file__).resolve().parents[1]/"assets"/"timeline-icon-sources.json"
MAX_PNG=2_000_000

def sources():
    return json.loads(SOURCE_FILE.read_text(encoding="utf-8"))

def png_image(data):
    if not 0<len(data)<=MAX_PNG:raise ValueError("PNG size")
    with Image.open(BytesIO(data)) as source:
        if source.format!="PNG" or not (0<source.width<=1024 and 0<source.height<=1024):
            raise ValueError("Invalid PNG")
        return source.convert("RGBA")

def icon_image(event,directory=None,size=24):
    icon=icon_spec(event)
    if directory and icon.filename:
        path=Path(directory)/icon.filename
        try:
            if not path.is_symlink() and 0<path.stat().st_size<=MAX_PNG:
                img=ImageOps.contain(png_image(path.read_bytes()),(size,size))
                tile=Image.new("RGBA",(size,size))
                tile.alpha_composite(img,((size-img.width)//2,(size-img.height)//2))
                return tile
        except (OSError,ValueError,Image.DecompressionBombError):pass
    return None

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def import_approved_icons(directory,*,cancel=lambda:False):
    """Explicit consent only; fixed source URLs, no uploads, no bundled images."""
    from dbd_tracker.map_overlay import atomic_bytes
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    if directory.is_symlink():raise ValueError("Symlink icon directory")
    opener=build_opener(NoRedirect())
    imported=[];failed=[]
    for name,url in sources().items():
        if cancel():break
        path=directory/name
        if path.is_symlink():
            failed.append(name);continue
        try:
            if path.is_file() and path.stat().st_size<=MAX_PNG:
                png_image(path.read_bytes());continue
        except (OSError,ValueError,Image.DecompressionBombError):pass
        parts=urlsplit(url)
        if (parts.scheme!="https" or parts.netloc!="deadbydaylight.wiki.gg"
                or not parts.path.startswith("/images/") or Path(name).name!=name
                or not name.endswith(".png")):
            failed.append(name);continue
        try:
            with opener.open(Request(url,headers={"User-Agent":"DBDTracker/0.20.1 (user requested icon import)"}),timeout=10) as response:
                data=response.read(MAX_PNG+1)
            png_image(data)
            if cancel():break
            atomic_bytes(path,data)
            imported.append(name)
        except (OSError,ValueError,Image.DecompressionBombError):
            failed.append(name)
    return imported,failed

class EventIcons:
    def __init__(self,master,directory=None,size=24):
        self.master,self.directory,self.size=master,directory,size
        self.cache={}
    def photo(self,event):
        key=icon_spec(event)
        if key not in self.cache:
            image=icon_image(event,self.directory,self.size)
            self.cache[key]=ImageTk.PhotoImage(image,master=self.master) if image is not None else ""
        return self.cache[key]
