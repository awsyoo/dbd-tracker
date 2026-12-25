# Match timeline (experimental, 0.9.2)

The recorder uses small visible screen regions only, when DBD is foreground.
It does not access process memory, read game files, inject code, automate input,
save screenshots, or send timeline data to a service. Disable it in Settings.
Standard 1v4 HUD only; calibrate portraits using the existing hook timer settings
if your HUD scale differs. Use the game language in the Maps settings.

After a match press F9 on MATCH SCOREBOARD and save as usual. Select the match in
History and choose Timeline (also available in the edit card). Scroll to zoom,
drag to pan, select a marker or journal row, and filter by lane/category/text.
The timeline may be partial, including when capture started late, the HUD was
lost, or recognition was interrupted. The clock is an observation clock, not an
exact server timestamp.

Supported in the first iteration: experimental hook/portrait observation,
generator digit changes, explicit OCR score messages, gap and end detection.
The event engine supports more states than the existing visual reference bank;
unrecognized states, hatch/gate/collapse, activity, and full score categories
are not yet reliable detectors. Identical visible score messages cannot always
be separated if they overlap without a readable change. Unknown player slots
remain unnamed unless an exact, unique nickname matches the final scoreboard.
Unlinked drafts remain in SQLite; no old match is backfilled.

## Development verification

Run `python -m unittest discover -s tests -v`. The timeline tests replay
synthetic observations covering confirmed transitions, interrupted intervals,
generator jumps, repeated notifications, and persistence. Windows capture still
needs in-game validation with both roles. New detectors should return explicit
observations with source and confidence and must not infer hidden information.


## References and replay

- [DBD Wiki: HUD](https://deadbydaylight.wiki.gg/wiki/Status_HUD) describes player states and survivor-only activity indicators.
- [DBD Wiki: Score Events](https://deadbydaylight.wiki.gg/wiki/Score_Events) supplies exact English score-event names. The catalog recognizes a subset; unknown labels are kept as raw OCR. Russian display labels are translations for the tracker, not verified in-game Russian OCR strings.
- The supplied NightLight default icon archive 10.3.1 has 36 status-effect files and one action icon; these are not interchangeable with live portrait HUD glyphs. No game icon bitmap is bundled for the timeline.

Use `python scripts/replay_timeline.py match.mp4 --output diagnostics.json` to analyze an authorized local recording without opening the game. Set `--profile` to the HUD profile JSON if needed and `--lang ru --models PATH` for Russian OCR. This only analyzes visible frames; the JSON may contain visible nicknames, and should not be shared without reviewing it.

For reference development, `scripts/build_timeline_hud.py` accepts labeled screenshots and writes numeric descriptors (not images). Use the same calibrated HUD layout, and validate against recordings not used for training. Currently the bundled reference bank contains hook and ordinary portrait features; other states are supported by the reducer but need labeled gameplay examples. The BOT badge detector is experimental and does not claim the exact time a player disconnected.

Requested material: one clip of killer gameplay covering injury, down, carry, hook, unhook and sacrifice; one survivor clip covering chase, actions and score notifications, and a hatch/gate/collapse clip if available. Original full 16:9 frame, no cropping, overlays optional but avoid covering HUD.
