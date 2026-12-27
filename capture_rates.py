"""Per-module capture limits, independent of game/UI refresh and F9."""
import math
from dataclasses import dataclass

@dataclass(frozen=True)
class Rate:
    default: float
    minimum: float
    maximum: float
    ru: str
    en: str

RATES={
    "phase":Rate(1.2,.5,4,"Этап игры","Game phase"),
    "maps":Rate(1.3,.2,4,"Карты","Maps"),
    "timers":Rate(6.7,1,12,"Таймеры","Hook timers"),
    "streamers":Rate(1,.2,4,"Стримеры Twitch","Twitch streamers"),
    "timeline":Rate(5,.5,10,"Хронология","Timeline"),
}

def parse_rate(value, spec):
    if isinstance(value,bool):raise ValueError("Invalid capture rate")
    value=float(str(value).strip().replace(",","."))
    if not math.isfinite(value) or not spec.minimum<=value<=spec.maximum:
        raise ValueError("Invalid capture rate")
    return round(value,1)

def normalize_rates(value=None):
    """Old/malformed settings safely use individual defaults."""
    value=value if isinstance(value,dict) else {}
    out={}
    for key,spec in RATES.items():
        try:out[key]=parse_rate(value.get(key,spec.default),spec)
        except (ValueError,TypeError):out[key]=spec.default
    return out

def interval(config,key):
    return 1/normalize_rates(config.get("capture_fps"))[key]

def poll_delay(normal_ms,last_scan,seconds,now):
    """Wake before the next due capture without spinning on an overdue worker."""
    remaining=last_scan+seconds-now
    return min(normal_ms,max(5,math.ceil(remaining*1000))) if remaining>0 else normal_ms
