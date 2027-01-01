"""Independent map-banner matching against the bundled bilingual catalog."""
from collections import OrderedDict
from hashlib import blake2b
from threading import Lock
from dbd_tracker.map_catalog import BY_ID, MAPS, match_map, normalize

def _ocr_map(text, *, fuzzy=True):
    m=match_map(text,fuzzy=fuzzy)
    if m:return m
    # The RPD banner fades at the right edge, and WING may be read as
    # WIN or WLNG. Require the full station name and the whole direction;
    # never infer a wing from an incomplete direction or just the realm.
    key=normalize(text)
    for direction in ("east","west"):
        if key in {"raccooncitypolicestation"+direction+suffix
                   for suffix in ("","win","wln","wlng")}:
            return BY_ID["rpd"+direction+"wing"]
    return None

_MAP_WITH_REALM={}
for _map in MAPS:
    _realm=normalize(_map.realm)
    for _name in (_map.en,_map.ru,*_map.aliases):
        _label=normalize(_name)
        _MAP_WITH_REALM[_label+_realm]=_map
        _MAP_WITH_REALM[_realm+_label]=_map

def _map_text(text,*,fuzzy=True):
    """OCR sometimes joins the complete map and its region on one text line."""
    return _ocr_map(text,fuzzy=False) or _MAP_WITH_REALM.get(normalize(text)) or (_ocr_map(text) if fuzzy else None)

def map_candidates(lines,threshold=.80,*,fuzzy=True):
    # Join up to three adjacent fragments, but require an exact full map name.
    matches={m.id for text,confidence in lines
             if confidence>=threshold and (m:=_map_text(text,fuzzy=fuzzy)) is not None}
    for i in range(len(lines)):
        for width in (2,3):
            parts=lines[i:i+width]
            if len(parts)==width and min(c for _,c in parts)>=threshold and (m:=_map_text(" ".join(t for t,_ in parts),fuzzy=False)):
                matches.add(m.id)
    return matches

def detect_map(lines):
    matches=map_candidates(lines)
    return next(iter(matches)) if len(matches)==1 else None

def read_map_banner(read,image):
    from dbd_tracker.ocr_filters import local_text_contrast
    lines=read(image)
    matches=map_candidates(lines)
    # Only retry a visible text candidate, not every blank/gameplay frame.
    if not matches and lines:
        matches=map_candidates([(t,c) for t,c in read(local_text_contrast(image)) if c>=.88])
    return next(iter(matches)) if len(matches)==1 else None

def read_map_banner_evidence(read,image):
    """Recover fading text; confirm exact names with independent contrast or realm."""
    from dbd_tracker.ocr_filters import local_text_contrast
    raw=read(image)
    first=map_candidates(raw)
    if len(first)>1:return None,False
    known_realms={normalize(m.realm) for m in MAPS}
    if len(first)==1:
        map_id=next(iter(first));realm=normalize(BY_ID[map_id].realm)
        raw_realms={normalize(t) for t,c in raw if c>=.83 and normalize(t) in known_realms}
        if raw_realms-{realm}:return None,False
        raw_realm=any(c>=.83 and (normalize(t)==realm or
            (_map_text(t,fuzzy=False)==BY_ID[map_id] and realm in normalize(t))) for t,c in raw)
        if raw_realm and map_candidates(raw,threshold=.90,fuzzy=False)=={map_id}:
            # Two independent labels already agree: no second expensive OCR.
            return map_id,True
    enhanced=read(local_text_contrast(image))
    second=map_candidates(enhanced,threshold=.82)
    matches=first|second
    if len(matches)!=1:return None,False
    map_id=next(iter(matches))
    exact_raw=map_candidates(raw,threshold=.90,fuzzy=False)
    exact_enhanced=map_candidates(enhanced,threshold=.88,fuzzy=False)
    realm=normalize(BY_ID[map_id].realm)
    known_realms={normalize(m.realm) for m in MAPS}
    seen_realms={normalize(t) for t,c in raw+enhanced if c>=.83 and normalize(t) in known_realms}
    if seen_realms-{realm}:return None,False
    # Complete exact map plus its visible realm is evidence even on one
    # fading frame. Never promote low-confidence fuzzy/realm-only matches.
    realm_seen=any(c>=.83 and (normalize(t)==realm or
        (_map_text(t,fuzzy=False)==BY_ID[map_id] and realm in normalize(t))) for t,c in raw+enhanced)
    verified=(exact_raw=={map_id} and exact_enhanced=={map_id}) or (realm_seen and (exact_raw=={map_id} or exact_enhanced=={map_id}))
    return map_id,verified


def read_live_banner(read,image):
    """One OCR pass for a complete, high-confidence title.

    A bare exact title is only a candidate: the owner requires two distinct
    captures. A title with its matching realm retains strong verification.
    Ambiguous or faded text still uses the full contrast recovery path.
    """
    raw=read(image)
    matches=map_candidates(raw)
    exact=map_candidates(raw,threshold=.94,fuzzy=False)
    if len(matches)>1 or len(exact)>1:return None,False,False
    if len(exact)==1 and exact==matches:
        map_id=next(iter(exact));realm=normalize(BY_ID[map_id].realm)
        known={normalize(m.realm) for m in MAPS}
        seen={normalize(t) for t,c in raw if c>=.83 and normalize(t) in known}
        if seen-{realm}:return None,False,False
        realm_seen=any(c>=.83 and (normalize(t)==realm or
             (_map_text(t,fuzzy=False)==BY_ID[map_id] and realm in normalize(t))) for t,c in raw)
        return map_id,realm_seen,True
    # Do not repeat the initial OCR call when contrast recovery is needed.
    first=True
    def replay(im):
        nonlocal first
        if first:first=False;return raw
        return read(im)
    map_id,verified=read_map_banner_evidence(replay,image)
    return map_id,verified,False


class MapBannerDetector:
    """Reuse exact banner OCR across the retained reader and phase recognizer."""
    def __init__(self,max_entries=64):
        self.cache=OrderedDict();self.limit=max(1,max_entries);self.lock=Lock()
        self.hits=0;self.calls=0

    def read(self,read,image,language):
        return self._read(read,image,language,False)

    def read_live(self,read,image,language):
        return self._read(read,image,language,True)

    def _read(self,read,image,language,live):
        key=(language,live,image.mode,image.size,blake2b(image.tobytes(),digest_size=16).digest())
        with self.lock:
            if key in self.cache:
                self.hits+=1;self.cache.move_to_end(key);return self.cache[key]
            self.calls+=1
        # OCR admission is serialized by the shared live OCR pool. Never hold
        # a cache lock across native inference or retain the original pixels.
        result=read_live_banner(read,image) if live else read_map_banner_evidence(read,image)
        with self.lock:
            self.cache[key]=result;self.cache.move_to_end(key)
            while len(self.cache)>self.limit:self.cache.popitem(last=False)
        return result

    def stats(self):
        with self.lock:return {"inferences":self.calls,"hits":self.hits,"cached":len(self.cache)}

