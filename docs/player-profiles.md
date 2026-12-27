# Player cards (0.9.8)

Open Players, select a visible nickname and open its profile. The Matches tab has participant-specific outcomes and perks, links to the selected match in History, and its timeline. In History, select a match and use Match players to open the exact recorded participant. The Characters & perks tab groups outcomes, characters, perks and complete builds by role. A complete build has four known slots, including explicit empty slots; partially recognized builds never count as complete. Perk shares are among matches with at least one known slot and may undercount actual usage.

## Identity

There is no stable account identifier in the current visible scoreboard data. A single nickname is a provisional profile, not a verified person. If two seats in one match share a nickname, all unassigned encounters with that nickname are kept separate. Select an encounter and use Set identity to assign a local label only when you have sufficient evidence. Identical labels for the same nickname link encounters; a label cannot unite two seats of one match. Labels are local and removed if the corresponding encounter is deleted or its nickname is changed. Characters, builds and Twitch login matches are not stable identity evidence.

## Timeline

As of 0.9.10, profiles do not load or aggregate timeline events. The match history still offers an explicit link to the saved timeline of a selected match. Timeline recording can be switched off independently without affecting other statistics.

## Encounter graph

The card includes a compact graph centered on the selected player. The eight strongest connections appear on the diagram; the complete list is below. Clicking a node opens its card. Selecting a connection allows opening the most recent shared match. For the interactive graph with all shared matches, search and period filters, choose Open full graph or the Encounter graph sidebar entry. See [Encounter graph](encounter-graph.md).

## Twitch

Positive, unique results of the existing opt-in lobby resolver are stored as nickname candidates for players actually recorded in local history. Previous ephemeral results are not recoverable. No new lookup happens when opening a profile. A candidate is not proof of account ownership; conflicting nicknames hide candidates. Multiple historical candidates are listed rather than picking one. No live status is inferred from old observations. Deleting the last encounter removes its stored candidate metadata.
