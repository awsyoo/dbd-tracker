# Design references and feature opportunities

## Interface

- [Linear](https://linear.app/): quiet navigation, compact tables, shared spacing and fewer dividers. Adopt the principles, not the exact UI.
- [Raycast](https://www.raycast.com/): searchable actions, keyboard navigation and shortcuts. Ctrl+K searches both interface languages; Ctrl+1–6 switch sections.
- DBD Tracker: original project logo, graphite surfaces, restrained red selection, blue survivor and rose killer semantics. Preserve editable match review and strong recognition warnings.

## Feature comparison (25 December 2026)

Source: [FogOverlay](https://fogoverlay.com/), [NightLight](https://nightlight.gg/), [Dead by Daylight official statistics](https://stats.deadbydaylight.com/).

| Opportunity | Reference | Priority |
| --- | --- | --- |
| Sessions, streaks, customizable win conditions and personal records | FogOverlay | High |
| Local OBS browser-source overlay; privacy and perk masking | FogOverlay | Next |
| Map metadata, strategy maps, editable callouts, sharing | FogOverlay / NightLight | Next / later |
| Manual 1v1 timers and scoring | FogOverlay | Later |
| Notes, generator/hook counts, richer match metadata | NightLight | Next |
| Career statistics, play time, chase statistics | Official statistics | Investigate supported sources |
| Region/queue indicators and matchmaking blocking | FogOverlay | Not planned for implementation |

These are opportunities, not implemented features. Keep capture user-initiated, use local data or authorized documented sources, never read game memory, infer anonymous identities, intercept matchmaking traffic or bypass anti-cheat. Optional sharing should explicitly exclude personal data by default. Prioritize offline functionality and distinguish missing observations from zero.
