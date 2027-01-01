"""Exact notification aliases, not an inference of hidden player state.

Source for English score-event identifiers: DBD Wiki / Score Events.
The raw OCR notification is always retained, including unknown future events.
Russian labels are tracker display names, not purported official game OCR aliases.
"""
CATALOG={
    "pallet drop":("pallet_drop","boldness","Сброс доски"),
    "chased":("chase_score",None,"Очки за погоню"),
    "repairs":("repair","objectives","Ремонт генератора"),
    "heal":("healing","altruism","Лечение"),
    "vault":("vault","boldness","Преодоление препятствия"),
    "assist":("assist","altruism","Помощь"),
    "hit":("hit","brutality","Нанёс удар"),
    "damage generator":("damage_generator","brutality","Повреждение генератора"),
    "destruction":("destruction","brutality","Разрушение объекта"),
    "catch":("catch","brutality","Прерывание взаимодействия"),
    "survivor found":("survivor_found","hunter","Выживший обнаружен"),
    "chase":("chase_score",None,"Очки за погоню"),
    "escaped":("escaped_score",None,"Очки за уход"),
    "great skill check":("great_skill_check",None,"Отличная проверка реакции"),
    "good skill check":("good_skill_check",None,"Хорошая проверка реакции"),
    "repair":("repair","objectives","Ремонт"),
    "generator repair":("repair","objectives","Ремонт генератора"),
    "hooked":("hook_score","sacrifice","Очки за крюк"),
    "sacrifice":("sacrifice_score","sacrifice","Очки за жертвоприношение"),
    "kill":("kill_score",None,"Очки за убийство"),
    "healing":("healing","altruism","Лечение"),
    "hook rescue":("hook_rescue","altruism","Спасение с крюка"),
    "safe hook rescue":("safe_hook_rescue","altruism","Безопасное спасение"),
    "killer stun":("killer_stun","boldness","Оглушение убийцы"),
    "killer blind":("killer_blind","boldness","Ослепление убийцы"),
    "hatch closed":("hatch_closed_score",None,"Закрытие люка (уведомление)"),
    "escape":("escape_score","survival","Очки за побег"),
    "caught!":("first_hook_score","sacrifice","Очки за первый крюк"),
    "entity summoned":("struggle_score","sacrifice","Очки за вторую стадию крюка"),
    "bleeding":("bleeding_score","deviousness","Очки за кровопотерю"),
    "gate open":("gate_open_score","deviousness","Открытие ворот"),
    "death":("bleedout_score","deviousness","Очки за смерть от кровопотери"),
    "quitter bonus":("disconnect_score",None,"Очки за отключение игрока"),
    "deep cut":("deep_cut","deviousness","Глубокая рана (Легион)"),
    "caffeinated combo":("caffeinated_combo","deviousness","Серия ударов (Легион)"),
    "frenzied":("frenzied","deviousness","Ярость (Легион)"),
    "totem cleansing":("totem_cleansing",None,"Очищение тотема"),
}

# Gameplay groups are independent of the game's bloodpoint categories.
GROUPS={
    "combat":("Бой и состояния","Combat & health"),
    "chase":("Погони","Chases"),
    "hooks":("Крюки и спасения","Hooks & rescues"),
    "objectives":("Генераторы и взаимодействия","Objectives & interactions"),
    "support":("Лечение и помощь","Healing & support"),
    "endgame":("Исходы и конец матча","Outcomes & endgame"),
    "power":("Способности убийц","Killer powers"),
    "players":("Игроки и боты","Players & bots"),
    "technical":("Запись и диагностика","Recording & diagnostics"),
    "unknown":("Прочие уведомления","Other notifications"),
}
SEMANTIC_GROUPS={
    "combat":("hit","catch","bleeding_score","killer_stun","killer_blind"),
    "chase":("survivor_found","chase_score","escaped_score"),
    "hooks":("hook_score","first_hook_score","struggle_score","hook_rescue","safe_hook_rescue"),
    "objectives":("damage_generator","destruction","pallet_drop","vault","repair","great_skill_check","good_skill_check","totem_cleansing"),
    "support":("healing","assist"),
    "endgame":("gate_open_score","hatch_closed_score","escape_score","sacrifice_score","kill_score","bleedout_score"),
    "power":("deep_cut","caffeinated_combo","frenzied"),
    "players":("disconnect_score",),
}
STATE_GROUPS={
    "combat":("injured","downed","carried","released","dropped","free","deep_wound","deep_wound_end"),
    "chase":("chase_start","chase_end","chase"),
    "hooks":("hooked","unhook","hook_stage"),
    "support":("healed","recovered","self_heal_start","self_heal_end","heal_other_start","heal_other_end","self_heal","heal_other","mend_self","mend_self_start","mend_self_end","recover_dying","recover_dying_start","recover_dying_end"),
    "objectives":("generator","generators_complete","repair_start","repair_end","repair","bless_totem","bless_totem_start","bless_totem_end","cleanse_totem","cleanse_totem_start","cleanse_totem_end","invocation","invocation_start","invocation_end","open_chest","open_chest_start","open_chest_end"),
    "endgame":("dead","escaped","sacrificed","exit_ready","gate_open","hatch_open","hatch_closed","open_exit","open_exit_start","open_exit_end"),
    "power":("killer_interaction","killer_interaction_start","killer_interaction_end"),
    "players":("bot_present","disconnect"),
    "technical":("start","end","interrupted","gap","resume"),
}
def _reverse(groups):
    return {key:group for group,keys in groups.items() for key in keys}
_SEMANTIC_GROUP=_reverse(SEMANTIC_GROUPS)
_STATE_GROUP=_reverse(STATE_GROUPS)
# Only exact known compact aliases, no fuzzy matching on unknown events.
_COMPACT={key.replace(" ",""):key for key in CATALOG}

def canonical_notification(key):
    key=" ".join(key.strip().casefold().split())
    return _COMPACT.get(key.replace(" ",""),key)

def notification_details(key):
    canonical=canonical_notification(key)
    found=CATALOG.get(canonical)
    if not found:return {"event":key,"score_category":None,"group":"unknown"}
    semantic,category,ru=found
    result={"event":key,"canonical_event":canonical,"semantic":semantic,"score_category":category,
            "display_ru":ru,"group":_SEMANTIC_GROUP.get(semantic,"unknown")}
    if semantic in ("first_hook_score","struggle_score","bleeding_score","caffeinated_combo","frenzied","chase_score"):
        result["supplementary"]=True
    if result["group"]=="power":result["killer"]="THE LEGION"
    return result

IGNORED_NOTIFICATIONS={"bleeding","gate open","chase","chased","escaped","hooked","caught!","entity summoned","sacrifice","hatch closed","deep cut","deep wound","mend","mending","глубокая рана","подлатывание"}

def ignored_event(event):
    return event["type"]=="recovered" or event["type"].startswith("recover_dying") or (event["type"]=="score" and canonical_notification(event["payload"].get("event","")) in IGNORED_NOTIFICATIONS)

def event_group(event):
    if event["type"]=="score":
        return notification_details(event["payload"].get("event",""))["group"]
    return _STATE_GROUP.get(event["type"].removesuffix("_interval"),"unknown")

def event_label(event,ru):
    """Score labels for current and older recordings; original OCR remains in raw_text."""
    if event["type"]!="score":return None
    p=event["payload"];details=notification_details(p.get("event",""))
    if "semantic" not in details:return p.get("event") or ("Прочее событие" if ru else "Other event")
    name=details["display_ru"] if ru else details["canonical_event"].upper()
    return name
