"""Local player profiles: nickname hypotheses, explicit identity labels and observed metrics."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
import unicodedata


def nickname_key(value):
    return unicodedata.normalize("NFC", value.strip()).casefold()


def date_key(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, TypeError, OSError, OverflowError):
        return float("-inf")


@dataclass(frozen=True)
class Player:
    key: str
    nick: str
    encounters: tuple
    matches: int
    ally_matches: int
    opponent_matches: int
    first: str
    last: str
    identity: str = ""
    ambiguous: bool = False

    @property
    def relation(self):
        if self.ally_matches and self.opponent_matches:
            return "both"
        if self.ally_matches:
            return "ally"
        if self.opponent_matches:
            return "opponent"
        return "unknown"

    @property
    def label(self):
        if self.identity:
            return f"{self.nick} · {self.identity}"
        if self.ambiguous:
            first=self.encounters[0]
            return f"{self.nick} · #{first.match_id}/{first.slot}"
        return self.nick


def build_players(encounters):
    by_name=defaultdict(list)
    for e in encounters:
        if e.status=="player" and nickname_key(e.nick):
            by_name[nickname_key(e.nick)].append(e)
    players=[]
    for name, entries in by_name.items():
        # Two seats within a match prove that the nickname cannot uniquely
        # identify the account. Do not arbitrarily attach other matches.
        collision=any(n>1 for n in Counter(e.match_id for e in entries).values())
        explicit=any(getattr(e,"identity","").strip() for e in entries)
        groups=defaultdict(list)
        for e in entries:
            label=getattr(e,"identity","").strip()
            if label:
                key=(name,"manual",nickname_key(label))
            elif collision or explicit:
                key=(name,"seat",e.match_id,e.slot)
            else:
                key=(name,)
            groups[key].append(e)
        for key, group in groups.items():
            # Even a conflicting explicit label must not merge two seats.
            if any(n>1 for n in Counter(e.match_id for e in group).values()):
                for e in group:
                    players.append(_player((name,"seat",e.match_id,e.slot),[e],True))
            else:
                players.append(_player(key,group,collision or explicit))
    return players


def _player(key, entries, ambiguous):
    entries.sort(key=lambda e:(date_key(e.date),e.match_id,-e.slot),reverse=True)
    ids={e.match_id for e in entries}
    ally={e.match_id for e in entries if e.relation=="ally"}
    enemy={e.match_id for e in entries if e.relation=="opponent"}
    dated=[e.date for e in entries if date_key(e.date)!=float("-inf")]
    identity=getattr(entries[0],"identity","").strip() if len(key)>1 and key[1]=="manual" else ""
    return Player("\x1f".join(map(str,key)),entries[0].nick.strip(),tuple(entries),len(ids),
                  len(ally),len(enemy),dated[-1] if dated else "",dated[0] if dated else "",identity,ambiguous)


def filter_players(players, query="", relation="", repeats=False, sort="matches", descending=True):
    q=nickname_key(query)
    def include(p):
        return (q in nickname_key(p.label) and (not repeats or p.matches>1)
                and (not relation or p.relation==relation
                     or (p.relation=="both" and relation in ("ally","opponent"))))
    keys={"nick":lambda p:nickname_key(p.label),"matches":lambda p:p.matches,
          "relation":lambda p:p.relation,"first":lambda p:date_key(p.first),
          "last":lambda p:date_key(p.last)}
    result=sorted((p for p in players if include(p)),key=lambda p:p.key)
    return sorted(result,key=keys[sort],reverse=descending)


def encounter_outcome(e, match):
    if e.role=="survivor":
        return e.outcome if e.outcome in ("dead","sacrificed","escaped","left") else "unknown"
    if e.role=="killer" and match:
        if match.complete:return f"{match.dead}K"
        if match.known:return "partial"
    return "unknown"


def profile_stats(player, matches, decode_perks):
    chars,perks,builds,outcomes=Counter(),Counter(),Counter(),Counter()
    role_counts,complete_builds,known_perks=Counter(),Counter(),Counter()
    for e in player.encounters:
        role_counts[e.role]+=1
        outcomes[e.role,encounter_outcome(e,matches.get(e.match_id))]+=1
        if e.character:chars[e.role,e.character]+=1
        values=decode_perks(e.perks_json,e.role)
        if values and any(v is not None for v in values):
            known_perks[e.role]+=1
        for v in set(values):
            if v:perks[e.role,v]+=1
        if len(values)==4 and None not in values:
            complete_builds[e.role]+=1
            builds[e.role,tuple(sorted(values,key=str.casefold))]+=1
    return dict(characters=chars,perks=perks,builds=builds,outcomes=outcomes,
                role_counts=role_counts,complete_builds=complete_builds,known_perks=known_perks)


def player_timeline(player, load, duplicate_seats=()):
    """Only uniquely mapped named survivor seats; no attribution of global events."""
    counts,durations=Counter(),Counter()
    observed=partial=0
    for e in player.encounters:
        if e.role!="survivor" or (e.match_id,e.slot) in duplicate_seats:continue
        data=load(e.match_id)
        if not data:continue
        mapping=data.get("participants",{})
        matched=[str(k) for k,v in mapping.items()
                 if v.get("slot")==e.slot and nickname_key(v.get("nickname") or "")==nickname_key(e.nick)]
        if len(matched)!=1:continue
        # A manually edited duplicate can invalidate an old name mapping.
        same=[v for v in mapping.values() if nickname_key(v.get("nickname") or "")==nickname_key(e.nick)]
        if len(same)!=1:continue
        observed+=1;partial+=bool(data.get("partial"))
        events=[event for event in data.get("events",()) if str(event.get("participant_id"))==matched[0]]
        # A replacement bot's observed activity is not the original player's.
        takeover=min((ev.get("timestamp_ms",0) for ev in events if ev["type"]=="bot_present"),default=None)
        for event in events:
            kind=event["type"];payload=event.get("payload",{})
            end=event.get("timestamp_ms",0)+(event.get("duration_ms") or 0)
            if takeover is not None and kind!="bot_present" and end>=takeover:continue
            if (kind.endswith("_interval") and payload.get("complete") is True
                    and isinstance(event.get("duration_ms"),int) and event["duration_ms"]>=0
                    and kind!="injured_interval"):
                durations[kind]+=event["duration_ms"]
            elif kind in ("injured","healed","downed","recovered","carried","released","hooked","unhook","hook_stage","deep_wound","deep_wound_end","chase_start","escaped","sacrificed","dead","bot_present") and not payload.get("initial"):
                counts[kind]+=1
    return dict(observed=observed,partial=partial,counts=counts,durations=durations)


def co_players(player, players):
    """Edges count shared matches, not friendships or account-level relationships."""
    own={e.match_id for e in player.encounters}
    result=[]
    for other in players:
        if other.key==player.key:continue
        shared=own.intersection(e.match_id for e in other.encounters)
        if shared:result.append((other,tuple(sorted(shared,reverse=True))))
    return sorted(result,key=lambda pair:(-len(pair[1]),nickname_key(pair[0].label),pair[0].key))
