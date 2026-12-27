# Match timeline (experimental, 0.9.6)

The recorder reads only small visible screen regions while DBD is in the foreground.
It does not access process memory, game files, hook or inject code, automate input,
save screenshots, or send timeline data to a service. Recording is opt-in by default for new configurations. Disable it in Settings or using the Record events switch in the live log. Disabling cancels recurring captures, discards stale work, releases the OCR engine after any current native call finishes, and interrupts the current session. Previously saved timelines remain available. The rest of the application does not aggregate timeline data.
Standard 1v4 HUD only; calibrate portraits in the hook timer settings if the HUD
scale differs. Use the game language in the Maps settings.

## Interface

Open **Live match log** (Ctrl+8) in the main workspace. An elapsed observation
clock updates independently of OCR. After a match, save the scoreboard with F9,
then choose **Timeline** from match history (Ctrl+3). Both are embedded pages.
Use the independent multi-select menus for lanes, groups and event types.
Technical and unknown notifications are hidden by default. Scroll to zoom, drag
to pan, choose a table row or marker to highlight the exact time, or fit the
selected event. Injury is displayed as points, not a duration band. Chase, hook,
carry and confirmed actions can have durations; incomplete intervals are hatched.
Score notices supply action labels, not bloodpoint amounts; redundant chase and
hook notifications are suppressed.

## Visibility and uncertainty

- Survivor portraits and health states are visible to both roles. The central
  state glyph is evaluated independently of the permanent obsession outline;
  a chase needs bilateral movement evidence for obsession. Chase recognition
  remains experimental.
- The activity HUD is visible only from survivor gameplay. Ten explicit glyphs
  are recognized: repair, personal healing/mending, healing/mending another
  survivor, blessing/cleansing a totem, killer-power interaction, opening an
  exit gate, recovering while downed, invocation, unlocking a chest.
  Separate healing from mending only on confirmed evidence of a deep wound.
  The activity HUD is not a source of hidden information for the killer.
- Personal status effects, proficiency indicators, personal perk effects and
  survivor player intent are distinct visual systems; they are not inferred
  from the activity glyph. These are not currently tracked as new timeline events.
- Isolated generator, exit and hatch icons are checked using both HUD layouts.
  Numeric recognition combines local contrast OCR and confident descriptors.
  A visible exit icon does not establish that a gate has opened; the collapse
  bar confirms collapse, which can also result from closing the hatch.
- Escaped, sacrificed and dead are terminal observations. No unseen result or
  timestamp is fabricated. Nicknames match the final scoreboard only when
  unambiguous; an anonymous character may be matched by its unique public name
  without keeping a hidden nickname.

The capture is not an exact server clock. A brief event can be missed, and HUD
loss or a late start makes the session partial. Two observations usually confirm
a transition; a strong terminal glyph after a confirmed state and alongside other
terminal glyphs may be accepted on the final visible frame. OCR is rate limited
independently of the faster HUD scan schedule. Actual Windows latency depends on
hardware and OCR load.

## Development verification

Run `python -m unittest discover -s tests -v`. Tests cover state transitions,
terminal outcomes, action intervals, temporary HUD loss, a stationary obsession
outline, score suppression, and persistence. Validate using fresh gameplay
recordings with both roles; supplied reference images and clips are not
independent validation. The new glyphs are experimental.

`python scripts/replay_timeline.py match.mp4 --output diagnostics.json`
analyzes authorized local recordings. Use `--profile` for calibrated HUD
and `--lang ru --models PATH` for Russian OCR. Review diagnostics before sharing;
they can include visible nicknames. Only numerical features, not reference
images or videos, are stored in source control.

`scripts/build_timeline_hud.py` accepts a list of labeled local screenshots;
for a portrait specify `state`, `slot`, optional `profile`; for an isolated
glyph specify `state` (e.g. `activity_symbol_open_chest`, `objective_icon_exit`,
`counter_3`) and `box` ([left, top, right, bottom] pixel coordinates).

References: [DBD Wiki HUD](https://deadbydaylight.wiki.gg/wiki/Status_HUD),
[DBD Wiki Score Events](https://deadbydaylight.wiki.gg/wiki/Score_Events),
[Perfetto trace visualization](https://perfetto.dev/docs/visualization/perfetto-ui),
[Grafana state timeline](https://grafana.com/docs/grafana/latest/visualizations/panels-visualizations/visualizations/state-timeline/).
