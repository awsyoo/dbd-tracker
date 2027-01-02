# Built-in perk signatures

Source: NightLight Default Icons 10.3.1 (locally supplied archive); name catalog:
DBD Toolbox 10.3.2b (2026-12-19). The legacy database contains 256-bit similarity hashes. The two expanded gzip
models contain 512-bit recognition hashes of multiple simulated sizes and offsets,
using normalized shape, fixed-frame features and fine contours. The current models contain 10,227 signatures covering all 339 catalog labels. Neither contains original images
or pixel vectors.
Raw labels for alternate artwork are retained for model compatibility. Verified DLC rename pairs are combined before scoring and export; unrelated competing candidates still require sufficient confidence. See [rename sources](../docs/perk-renames.md).
The downloaded ZIP and all PNG files remain outside this repository.

To update after a patch, obtain the **full** Default Icons archive (not just
the patch delta), update the name catalog and verified filename aliases as
needed, then run:

```sh
python scripts/build_perk_signatures.py path/to/default-icons.zip
python scripts/build_perk_models.py path/to/default-icons.zip
python -m unittest discover -s tests -v
```

The generator refuses incomplete coverage and does not extract the archive.
Test recognition against current scoreboard captures before publishing.

## Russian perk titles

`perk-names.ru.json` contains names only, not game artwork or perk descriptions.
The 327 current names were cross-checked against [DBD FOG](https://dbdfog.ru/perks/) on 25 December 2026.
English/Russian mapping cross-checked with the [DBD Perk Randomizer translation catalogue](https://github.com/flexeykinDev/dbd-perk-randomizer/blob/main/data/translations.ru.json) (November 2026 snapshot), the current DBD FOG catalogue, and [Terrifier character perks](https://deadbydaylight.com/game/characters/the-terrifier/).
Historical names were checked against the [bilingual Steam guide](https://steamcommunity.com/sharedfiles/filedetails/?id=3393442544), [5.3.0 localized patch notes](https://www.playground.ru/dead_by_daylight/news/spisok_izmenenij_obnovleniya_5_3_0_v_dead_by_daylight-1146946), and [BHVR's 6.5.0 Russian patch notes](https://forums.bhvr.com/dead-by-daylight/discussion/362009/spisok-izmeneniy-6-5-0-obnovlenie-mezhdu-glavami).
These are community/archival references, not a direct extraction from the installed game.
The same Russian historical title may have been used for two different perks (Deadlock and Iron Grasp). The complete current-and-former label disambiguates them; no statistics are merged.

## Project branding

The user-supplied banner is stored unchanged in `brand-banner.webp`. The separate chart-and-hook app icon is stored in `logo.png` and `logo.ico`; it does not include the game logo. DBD Tracker is an independent fan project. The MIT license covers the code, not third-party marks.

## Character names

See [character identity catalog and sources](../docs/character-names.md) for the bilingual `characters.json` mapping.

## Rights review

See [game rules and material inventory](../docs/release-readiness.md) for unresolved permissions. The MIT license is for original project code; it does not grant rights to third-party artwork, marks or source datasets.

### Independent catalog

`catalog.json` is the full versioned public metadata snapshot (schema 1). See [developer instructions](../docs/development.md#publish-catalog-metadata-independently). Legacy character and translation files and built-in signature labels are retained as the compatibility floor. The catalog contains names only and does not distribute artwork or new recognition models.

The daily catalog proposal workflow uses DBD-Toolbox's English metadata and DBD Perk Randomizer's Russian name metadata. `catalog-source-state.json` is only a maintainer-side record of observed public names, source IDs and alias changes; it is not distributed in the installer or downloaded by the application. See [scheduled catalog proposals](../docs/development.md#scheduled-catalog-proposals).

## Timeline icon source catalog

`timeline-icon-sources.json` contains exact HTTPS image references from the user's reviewed DBD Timeline Icons HTML, not image bytes. The later approved event overrides (health improvement, unhook, death/sacrifice) are in `dbd_tracker/timeline_icons.py`. The installer ships the references only. Import is explicit, with permission confirmation, and places PNGs in user-local storage.
