"""Exact notification aliases, not an inference of hidden player state.

Source for English score-event identifiers: DBD Wiki / Score Events.
The raw OCR notification is always retained, including unknown future events.
Russian labels are tracker display names, not purported official game OCR aliases.
"""
CATALOG={
    "hit":("hit","brutality","Попадание"),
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
    "totem cleansing":("totem_cleansing",None,"Очищение тотема"),
}

def notification_details(key):
    found=CATALOG.get(" ".join(key.strip().casefold().split()))
    if not found:return {"event":key,"score_category":None}
    return {"event":key,"semantic":found[0],"score_category":found[1],"display_ru":found[2]}
