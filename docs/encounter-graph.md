# Encounter graph (0.9.9)

Open **Encounter graph** in the sidebar (Ctrl+9), or **Open full graph** from a player card.

- Drag the canvas to pan; use the wheel or +/- to zoom. Fit resets the viewport.
- Enter a nickname (or part of a local identity label) and select a result to focus its neighborhood. Enter focuses the first result.
- Select a node to highlight its connections. Double-click a node or use Player card to open its profile.
- Select a line or choose a connection in the player's list to inspect all distinct shared matches in the selected period. Open match navigates to the match history.
- Choose all time, 7/30/90 calendar days, or a custom inclusive date range, and set the minimum number of shared matches. Dates use local time. Higher minimums hide connections and players without qualifying connections. The all-time view includes named participants even if no other participant was identified.
- Overview resets selection; Player neighborhood centers the selected player. An explicit link from a card outside the active filters resets the period and minimum to show that player.

The graph counts pairs of other named participants in the same recorded match, regardless of their role or team. It excludes the local player (who would connect to every recorded player), unnamed/anonymous participants and bot-only entries. A visible nickname retained after a bot replacement is included if recorded as a player. The existing identity labels and collision rules apply to the entire history, even when filtering. A nickname is not a verified account ID. A shared appearance is not evidence of friendship, acquaintance or regular party membership.

The full graph is indexed in a background thread when the history changes, and date/strength filters reuse that index. The canvas renders at most 110 nodes and 400 edges at once, prioritizing the strongest connections, selected player and selected pair. The complete filtered graph remains available via search and paginated connection/shared-match lists. Counts near selected links are always displayed when their midpoints are visible; dense overviews reveal additional labels on zoom. History edits, deletions and identity changes rebuild the index. No new stored personal data, network requests, game memory access or database migration are required.
