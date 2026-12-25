# Match timeline (experimental, 0.9.0)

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
