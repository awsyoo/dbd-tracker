# Character identities and localization

Catalog snapshot: 25 December 2026. The source of truth is `assets/characters.json`, containing 55 survivor identities, 45 killer identities and 397 additional names/spellings.

Each record has a stable English identity, a role, a Russian display name, optional English display title, and known aliases. The catalog contains display names and text aliases only, not game artwork. Legendary outfits, character variants and alternate names map to the base roster identity before recording or grouping statistics. Aestri Yazar and Baermar Uraz share the same roster entry (The Troupe).

Examples: Henry Creel → The First, Baba Yaga → The Huntress, Alucard → Trevor Belmont, Glenn Rhee → Rick Grimes, Tiffany Valentine → The Good Guy.

Unknown or ambiguous names (e.g. the standalone Vecna/Векна) are preserved for review rather than guessed. Older records are resolved when producing reports; the underlying historical names are not overwritten. The interface language selects the output names, independently of the source name. This change does not replace the OCR engine or establish support for every localized in-game scoreboard.

## References

- [DBD FOG: survivor roster](https://dbdfog.ru/survivors/) and [killer roster](https://dbdfog.ru/killers/).
- [Javehunt: Russian killer names](https://www.javehunt.com/ru/killer-builds).
- [Official Stranger Things Chapter 2 listing](https://store.steampowered.com/app/4318580/Dead_by_Daylight_Stranger_Things_Chapter_2/?l=russian).
- [Dead by Daylight Wiki: Legendary Characters](https://deadbydaylight.wiki.gg/wiki/Category:Legendary_Characters) and [legendary character mapping](https://deadbydaylight.wiki.gg/wiki/Template:Legendary_Characters).
- [Official NieR:Automata collection](https://deadbydaylight.com/news/nier-automata-dbd/): 2B and A2 are variants of Feng Min and Yui Kimura respectively.

Sources are community and publisher references, not an extraction of localized client strings. Russian alias spellings include common transliterations and alternate names for recognition; not every individual skin's Russian scoreboard label has been verified in-game. Newly released or unknown aliases can be added to the JSON and tested without changing the database schema.
