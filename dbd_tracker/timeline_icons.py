"""One presentation catalog for saved and live events.

Licensed user-local PNGs are optional. The released app contains original,
generic line pictograms, not copied game textures or a network downloader.
"""
from dataclasses import dataclass
from pathlib import Path
from PIL import Image, ImageDraw, ImageTk, ImageOps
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
    "escape_score":EXIT,"kill_score":KILL,"bleedout_score":KILL,"sacrifice_score":KILL,
    "totem_cleansing":EVENTS["cleanse_totem"],"disconnect_score":EVENTS["disconnect"],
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

def original_icon(symbol,color,size):
    """Original, simple line symbols, deliberately distinct from DBD artwork."""
    im=Image.new("RGBA",(72,72))
    d=ImageDraw.Draw(im)
    def line(*points):d.line([(x*3,y*3) for x,y in points],fill=color,width=6,joint="curve")
    def box(x,y,w,h):d.rounded_rectangle((x*3,y*3,(x+w)*3,(y+h)*3),radius=5,outline=color,width=5)
    def circle(x,y,r):d.ellipse(((x-r)*3,(y-r)*3,(x+r)*3,(y+r)*3),outline=color,width=5)
    if symbol=="health":
        line((12,4),(12,20));line((4,12),(20,12))
    elif symbol=="injury":
        line((12,2),(6,11),(6,16),(9,20),(15,20),(18,16),(18,11),(12,2));line((9,12),(15,12))
    elif symbol=="person":
        circle(12,6,3);line((12,10),(12,16),(7,21));line((12,16),(17,21));line((5,12),(19,12))
    elif symbol=="down":
        circle(5,15,3);line((8,16),(18,16),(21,19));line((11,16),(14,11),(18,11))
    elif symbol=="carry":
        box(4,8,16,11);line((8,8),(8,4),(16,4),(16,8));line((12,12),(12,16))
    elif symbol in ("hook","unhook"):
        line((12,3),(12,15),(9,19),(5,17),(5,13))
        if symbol=="unhook":line((15,17),(20,12),(15,7))
        else:line((9,3),(15,3))
    elif symbol=="death":
        circle(12,12,9);line((8,8),(16,16));line((16,8),(8,16))
    elif symbol=="generator":
        box(4,6,16,14);line((13,8),(9,13),(14,13),(11,18));line((8,3),(16,3))
    elif symbol=="exit":
        line((10,3),(4,3),(4,21),(10,21));line((8,12),(21,12),(16,7));line((21,12),(16,17))
    elif symbol=="chase":
        for x in (3,10):line((x,5),(x+7,12),(x,19))
    elif symbol=="clock":
        circle(12,12,9);line((12,6),(12,12),(17,14))
    elif symbol=="hatch":
        box(3,7,18,13);line((6,11),(18,11));line((10,15),(14,15))
    elif symbol=="totem":
        circle(12,5,3);line((5,9),(19,9),(16,19),(8,19),(5,9));line((12,9),(12,19))
    elif symbol=="power":
        line((13,2),(5,13),(11,13),(10,22),(19,10),(13,10),(13,2))
    elif symbol=="ritual":
        circle(12,12,8);circle(12,12,3)
    elif symbol=="chest":
        box(3,7,18,13);line((3,12),(21,12));line((12,12),(12,16))
    elif symbol=="disconnect":
        line((5,4),(5,11),(9,15));line((19,4),(19,11),(15,15));line((8,21),(16,3))
    elif symbol=="play":line((6,4),(20,12),(6,20),(6,4))
    elif symbol=="stop":box(5,5,14,14)
    else:circle(12,12,9);line((12,10),(12,17));circle(12,6,0.5)
    return im.resize((size,size),Image.Resampling.LANCZOS)

def icon_image(event,directory=None,size=24):
    icon=icon_spec(event)
    if directory and icon.filename:
        path=Path(directory)/icon.filename
        try:
            if not path.is_symlink() and 0<path.stat().st_size<=2_000_000:
                with Image.open(path) as source:
                    if source.format=="PNG" and 0<source.width<=1024 and 0<source.height<=1024:
                        img=ImageOps.contain(source.convert("RGBA"),(size,size))
                        tile=Image.new("RGBA",(size,size))
                        tile.alpha_composite(img,((size-img.width)//2,(size-img.height)//2))
                        return tile
        except (OSError,ValueError,Image.DecompressionBombError):pass
    return original_icon(icon.symbol,icon.color,size)

class EventIcons:
    def __init__(self,master,directory=None,size=24):
        self.master,self.directory,self.size=master,directory,size
        self.cache={}
    def photo(self,event):
        key=icon_spec(event)
        if key not in self.cache:
            self.cache[key]=ImageTk.PhotoImage(icon_image(event,self.directory,self.size),master=self.master)
        return self.cache[key]
