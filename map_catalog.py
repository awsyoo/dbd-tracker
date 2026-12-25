"""Clock callout map identifiers only; images are imported locally, not bundled."""
from dataclasses import dataclass
import re
import unicodedata
from difflib import SequenceMatcher

SOURCE = "https://hens333.com/callouts/"

def normalize(value):
    value = unicodedata.normalize("NFKD", value.casefold()).replace("ё","е")
    return "".join(c for c in value if c.isalnum())

@dataclass(frozen=True)
class Map:
    id: str
    en: str
    ru: str
    realm: str
    aliases: tuple[str, ...] = ()
    old: bool = False

    def label(self, language):
        return self.ru if language == "ru" else self.en

    @property
    def names(self):
        return (self.id, self.en, self.ru, *self.aliases)

# List follows Hens' public callout index; localized in-game names are cross-
# checked against LucaFontanot/dbd-map-overlay's Russian name catalog.
_GROUPS = (
("Autohaven Wreckers", (
("Azarov's Resting Place","Место упокоения Азарова"),("Blood Lodge","Кровавая лачуга"),("Gas Heaven","Gas Heaven"),("Wreckers' Yard","Зона свалки"),("Wretched Shop","Магазин барахольщика"))),
("Backwater Swamp", (("Grim Pantry","Чудовищная кладовая"),("The Pale Rose","Бледная роза"))),
("Coldwind Farm", (("Fractured Cowshed","Разрушенный хлев"),("Rancid Abattoir","Заброшенная скотобойня"),("Rotten Fields","Сгнившие поля"),("The Thompson House","Дом Томпсонов"),("Torment Creek","Ручей страданий"))),
("Crotus Prenn Asylum", (("Disturbed Ward","Отделение для буйных"),("Father Campbell's Chapel","Часовня отца Кэмпбелла"))),
("Decimated Borgo", (("The Shattered Square","Разрушенная площадь"),("Forgotten Ruins","Забытые руины"))),
("Dvarka Deepwood", (("Toba Landing","Площадка Тоба"),("Nostromo Wreckage","Крушение «Ностромо»"))),
("Forsaken Boneyard", (("Eyrie of Crows","Воронье гнездовье"),("Dead Sands","Бесплодные пески"))),
("Gideon Meat Plant", (("The Game","Игра"),)),
("Grave of Glenvale", (("Dead Dawg Saloon","Салун «Мертвяк вусмерть»"),)),
("Hawkins National Laboratory", (("The Underground Complex","Подземный комплекс"),)),
("Léry's Memorial Institute", (("Treatment Theatre","Театр лечения"),)),
("MacMillan Estate", (("Coal Tower","Угольная башня"),("Groaning Storehouse","Стонущий склад"),("Ironworks of Misery","Завод страданий"),("Shelter Woods","Лесная опушка"),("Suffocation Pit","Удушающая яма"))),
("Ormond", (("Mount Ormond Resort","Курорт «Гора Ормонд»"),("Ormond Lake Mine","Шахта у озера Ормонд"))),
("Raccoon City", (("RPD East Wing","Восточное крыло полицейского участка Раккун-Сити"),("RPD West Wing","Западное крыло полицейского участка Раккун-Сити"))),
("Red Forest", (("Mother's Dwelling","Обитель матери"),("Temple of Purgation","Храм очищения"))),
("Silent Hill", (("Midwich Elementary School","Начальная школа Мидвича"),)),
("Sleepless District", (("Trickster's Delusion","Морок Трюкача"),)),
("Springwood Preschool", (("Badham Preschool","Детский сад Бэдхем"),)),
("The Subdivisions", (("Hartshorne Mall","Hartshorne Mall"),)),
("Yamaoka Estate", (("Family Residence","Семейная резиденция"),("Sanctum of Wrath","Прибежище гнева"))),
("Withered Isle", (("Garden of Joy","Сад счастья"),("Greenville Square","Площадь Гринвилла"),("Fallen Refuge","Павший приют"),("Freddy Fazbear's Pizza","Пиццерия Фредди Фазбера"))),
)
_ALIASES = {
    "RPD East Wing": ("Raccoon City Police Station East Wing", "Police Station East Wing"),
    "RPD West Wing": ("Raccoon City Police Station West Wing", "Police Station West Wing"),
    "Temple of Purgation": ("The Temple of Purgation",),
    "Rancid Abattoir": ("Rancid Abbatoir",),
    "Badham Preschool": ("Badham Preschool I", "Детский сад Бэдхем I"),
}
_OLD = {"Coal Tower":("II",), "Groaning Storehouse":("II",), "Ironworks of Misery":("II",),
        "Shelter Woods":("II",), "Suffocation Pit":("II",), "Mount Ormond Resort":("II","III"),
        "Badham Preschool":("II","III","IV","V"), "Family Residence":("II",), "Sanctum of Wrath":("II",)}
def _build():
    for realm, entries in _GROUPS:
        for en, ru in entries:
            yield Map(normalize(en), en, ru, realm, _ALIASES.get(en, ()))
            for suffix in _OLD.get(en, ()):
                yield Map(normalize(en+suffix), en+" "+suffix, ru+" "+suffix, realm, (), True)
MAPS=tuple(_build())
BY_ID={m.id:m for m in MAPS}

def match_map(text, *, fuzzy=True):
    """A complete map name is required; never assign a realm or ambiguous prefix."""
    key=normalize(text)
    if len(key)<4:return None
    exact=[m for m in MAPS if key in {normalize(v) for v in m.names}]
    if len(exact)==1:return exact[0]
    if exact or not fuzzy or len(key)<9:return None
    # Avoid mistaking numbered map variations for one another.
    # Explicit, unmatched layout numbers are never approximated.
    if re.search(r"(?i)\s+(?:[ivx]+|[0-9]+)\s*$", text):return None
    scores=[]
    for m in MAPS:
        if m.old:continue
        scores.append((max(SequenceMatcher(None,key,normalize(v)).ratio() for v in m.names),m))
    scores.sort(key=lambda pair:pair[0],reverse=True)
    best, runner=scores[:2]
    if best[0]>=0.91 and best[0]-runner[0]>=0.055:
        return best[1]
    return None

def match_filename(stem):
    # Common locally saved classic files, preserving numbered variants.
    cleaned=re.sub(r"(?i)(?:[ _.-]+(?:classic|callouts?|map|original))+$","",stem)
    return match_map(cleaned,fuzzy=False)
