# Match timeline

The recorder reads only small visible screen regions while DBD is in the foreground.
It does not access process memory, game files, hook or inject code, automate input,
save screenshots, or send timeline data to a service. Recording is opt-in by default for new configurations. Disable it in Settings or using the Record events switch in the live log. Disabling cancels recurring captures, discards stale work, releases the OCR engine after any current native call finishes, and interrupts the current session. Previously saved timelines remain available. The rest of the application does not aggregate timeline data.
A confirmed map banner starts the timeline before the player HUD appears, even with the map overlay disabled. If no map is confirmed, the recorder starts once the HUD and its objective icon are verified. The generator number can remain unknown. Standard 1v4 HUD only; save the shared Match HUD template in Calibration. An uncalibrated HUD is not analyzed. Only the approved regions and fixed notification/collapse areas are read. [Calibration guide](calibration.md). Use the game language in the Maps settings.

## Interface

Open **Live match log** (Ctrl+8) in the main workspace. An elapsed observation
clock updates independently of OCR. After a match, save the scoreboard with F9,
then choose **Timeline** from match history (Ctrl+3). Both are embedded pages.
Use the independent multi-select menus for lanes, groups and event types.
Technical and unknown notifications are hidden by default. Scroll to zoom, drag
to pan, choose a table row or marker to highlight the exact time, or fit the
selected event. Injury is displayed as points, not a duration band. Hook and carry can have durations; incomplete intervals are hatched. Older saved chase/action events remain viewable.
Score notices supply action labels, not bloodpoint amounts; redundant chase and
hook notifications are suppressed.

### Event pictograms

The live and saved logs share a pictogram catalog and always keep a descriptive text label. Both health improvements (downed to injured and injured to healthy) appear as Healed. Separate mending and duplicate all-generators-completed records are omitted from presentation, not deleted from storage. Exit gates powered remains visible. Nearby markers are clustered; clicking cycles through the cluster and selects the table row.

Settings → Appearance → Import agreed PNGs imports the exact catalog images to the local `data/timeline-icons` directory only after you confirm permission. You can also copy authorized PNGs there manually; restart the app. The approved URL manifest is `assets/timeline-icon-sources.json`. Both health improvements use `T_survivorActivity_iconHealing.png`, unhook uses `IconHelp_safeUnhook.png`, and death/sacrifice use `Atl_Hud_PB_Kill.png`. Missing files leave text labels and simple timestamp markers, not replacement artwork. Game artwork is not bundled.

## Visibility and uncertainty

- Survivor portraits and health states are visible to both roles. The central
  state glyph is evaluated independently of the permanent obsession outline;
  the current strict template does not attempt to infer chase or other uncalibrated action glyphs.
- The four attached activity regions recognize visible survivor HUD glyphs: repair, personal healing/mending, healing/mending another
  survivor, blessing/cleansing a totem, killer-power interaction, opening an
  exit gate, recovering while downed, invocation, unlocking a chest.
  The former separate mending event is not shown. A known killer role disables action recognition; if the role is unknown, a repeated visible glyph establishes survivor HUD evidence.
  The activity HUD is not a source of hidden information for the killer.
- Personal status effects, proficiency indicators, personal perk effects and
  survivor player intent are distinct visual systems; they are not inferred
  from the activity glyph. These are not currently tracked as new timeline events.
- Generator, exit and hatch icons are checked using the shared calibrated HUD.
  Numeric recognition combines local contrast OCR and confident descriptors.
  A visible exit icon does not establish that a gate has opened; the collapse
  bar confirms collapse, which can also result from closing the hatch.
- Escaped, sacrificed and dead are terminal observations. No unseen result or
  timestamp is fabricated. Nicknames match the final scoreboard only when
  unambiguous; an anonymous character may be matched by its unique public name
  without keeping a hidden nickname. Unmatched slots remain unnamed; a recent
  session reserved by F9 retains its events even if name recognition disagrees.

The capture is not an exact server clock. A brief event can be missed, and HUD
loss or a late start makes the session partial. Opening match details (Tab), settings, or temporarily losing focus does not end a session. The clock continues and recognition resumes when the HUD returns; events hidden by a menu cannot be recovered. Two observations usually confirm
a transition; a strong terminal glyph after a confirmed state and alongside other
terminal glyphs may be accepted on the final visible frame. OCR is rate limited
independently of the faster HUD scan schedule. Actual Windows latency depends on
hardware and OCR load.

## Development verification

Run `python -m unittest discover -s tests -v`. Tests cover state transitions,
terminal outcomes, action intervals, temporary HUD loss, a stationary obsession
outline, score suppression, and persistence. Validate using fresh gameplay
recordings with both roles; supplied reference images and clips are not
independent validation. Tests are not a guarantee of recognition on all game layouts.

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


## Capture performance (0.9.11)

Each recognition cycle captures the foreground game's client area once. Crops
(HUD, map banner, score notices, end screen) are taken from the same snapshot
and discarded at the end of the cycle. On Windows Pillow obtains a desktop
image before cropping to the requested bounds. Reusing the snapshot eliminates
repeated native grabs, but Windows may still copy pixels outside the game
window internally. Foreground selection no longer enumerates all windows.
Background captures are not enabled, and disabling the timeline still stops
its schedule independently of other overlays.

Feature extraction uses a precomputed circular mask and a single vectorized
histogram; reference arrays are reused. Thresholds are unchanged. OCR is
initialized only when needed; up to 24 exact image digests and corresponding
text results are held temporarily. Changed pixels are never treated as a cache
hit. No raw reference images or screenshots are added to the repository.

Live journal diagnostics summarize the last 120 successful scans: average
and P95 wall time, capture and OCR wall time, other stages, OCR initialization
time (included in OCR time, cumulative), worker thread CPU time (not total
application or game CPU usage), native grabs, crops, OCR calls and cache hits.
The most recent summary remains available after disabling capture; enabling
again starts a fresh sample. This is instrumentation, not a Windows FPS
benchmark. Other overlay modules may still perform their own captures.

Future option: Windows Desktop Duplication (DXGI) offers GPU-backed frames and
dirty-region metadata, but needs separate compatibility and performance tests.
It is not required by this version, which still uses Pillow and does not
require GPU inference. See [Pillow ImageGrab](https://pillow.readthedocs.io/en/stable/reference/ImageGrab.html),
[Desktop Duplication API](https://learn.microsoft.com/en-us/windows/win32/direct3ddxgi/desktop-dup-api)
and [ONNX Runtime threading](https://onnxruntime.ai/docs/performance/tune-performance/threading.html).


## Cross-module performance (0.9.12)

Background maps, timers, Twitch lobby recognition and timeline share one
foreground-only capture broker. Concurrent consumers can reuse one frame whose
capture started at most 130 ms earlier, but the same consumer never gets that
frame twice. Each consumer gets its own crop, validates the game and generation
before and after acquisition, and performs its own state confirmation. The
cache is one transient frame, pruned by the existing GUI pump. With a single
enabled consumer only its requested region is captured, without retaining a
full game image. F9 and the calibration UI remain independent.

Exact small regional features are cached by function, dimensions, mode and
pixel digest (64 entries per consumer). Large moving regions bypass hashing;
motion-based chase recognition is never cached. Identical timer profiles
compute their icons once while maintaining independent state per slot. No
confidence thresholds were changed.

Matching OCR language/model paths share a weakly held model instance. Inference
on each shared model is serialized; workers revalidate focus and cancellation
after waiting for the model. An inference already executing can finish, but
disabled workers cannot queue further inference. Disabling timeline still stops
its independent schedule and releases its ownership of the OCR model.

After three observations without recognizable HUD, timer sampling changes from
150 ms to 600 ms until HUD reappears (never during an armed or active timer).
Timeline sampling stays at 300 ms while recording; idle scans back off from
1 s to 1.5 s. Its callback is slower with no foreground game. Approximate timer
redraw interval is 80 ms rather than 40 ms. A fresh confirmed timeline
observation suppresses unnecessary Twitch lobby OCR while a match is ongoing;
if timeline is disabled or evidence becomes stale, the normal independent
lobby scan resumes. The journal's copied diagnostics include total native and
shared frame requests since startup and the bounded per-timeline performance
statistics, including feature hits.

A deterministic simulated minute with intervals 160 ms (timers), 300 ms
(timeline), 1.25 s (maps) and 3 s (Twitch) produced 375 native captures for
643 requests (268 reused), compared with 643 separate native captures. This is
a scheduling simulation, not real Windows frame rate, capture latency or
processor utilization. The actual benefit depends on enabled modules,
hardware, game resolution and inference duration. Desktop Duplication remains
a future option requiring Windows validation; no GPU or new dependency is
required here.

## Phase-aware scheduling and generator digits (0.9.13)

A separate foreground-only detector identifies menu, lobby, loading, active
match and results using visible HUD and button labels. Two agreeing observations
are required. Contradictory, missing or stale evidence restores the independent
module scans rather than assuming a phase. Automatic map recognition runs during
loading or gameplay, hook timers and timeline during gameplay, and Twitch
recognition in the lobby; unknown permits the original fallback checks. F9 is
independent. The detector does not depend on timeline recording being enabled.

During recording, state and chase observations target 200 ms, activities and
deep wounds 300 ms, objectives and hook stages 500 ms. These are minimum
intervals, not real-time guarantees; processing and scheduling add latency.
An unsampled group is distinct from an observed unknown and does not discard
its pending confirmations.

The generator numeral uses local-contrast correlation against generic
font-derived templates; uncertain classifications fall back to existing
recognition. A slightly taller crop avoids cutting off the bottom of the glyph.
The tuning set contained 63 isolated regions from user-provided gameplay:
45/47 visible digits accepted correctly, two abstentions, and 16/16 non-digit
regions rejected. No real numeral 2 was present, so its threshold is conservative.
This is an evaluation on the tuning samples, not an independent accuracy
benchmark. All 21 sampled full gameplay frames produced match evidence without
OCR. Real Windows CPU/FPS and other phase transitions still need field testing.

## Configurable capture caps (0.9.14)

Settings → Performance provides per-module maximum captures per second:
phase 1.2, maps 1.3, hook timers 6.7, Twitch 1, timeline 5 by default.
Sliders and numeric fields are synchronized; the saved limits apply on the
next eligible scan. Idle/error backoff, phase gating, worker availability and
shared frames may reduce the effective rate. F9 is not limited. The timeline
continues its independent HUD-group intervals within captured frames. Low rates
may miss short events or delay multi-frame confirmation.

Scoreboard validation used three existing gameplay scoreboards: the perk
classifier filled 58 of 60 slots instead of 54; the two ambiguous eye glyphs
remain unknown. Of 12 visible survivor outcomes, all 12 were recognized on
the original images and on copies with brightness reduced to 35%, compared
with no accepted outcomes at that brightness before the change. These samples
are not an independent benchmark. Full Windows OCR, GUI interaction and actual
CPU/FPS still require Windows testing. No screenshots are bundled.


## Adaptive image contrast (0.9.15)

The generator numeral ROI is aligned identically for both the shape classifier and OCR. An uncertain luminance match may be verified with minimum-channel intensity; a disagreeing alternative stays unknown. The old HOG digit fallback is no longer used. OCR only reads a numeral when the generator icon is established. Door/hatch/generator glyphs get a bounded auto-contrast fallback when raw contrast is insufficient. Collapse detection has a separate adaptive threshold for dim grey or warm bars.

The local text fallback subtracts blurred background from the minimum RGB channel. It runs on unresolved text in existing regions rather than on the full screen; no capture frequency changes or new OCR model are required. The phase/map confirmation and timeline observation rules remain in place.

Validation on 89 sampled frames from the supplied clips (67 with numerals, 21 with exit/hatch icons, one without objective HUD): raw shape digits 14 correct, 17 wrong, 36 unknown before; 65 correct, 0 wrong, 2 unknown after. At 25% synthetic brightness, 64 numerals were correct, 3 unknown, and all 88 visible objective icons were recognized. All five visible collapse bars were recognized at normal and 25% brightness with no false positives on the 84 other sampled frames. This is a tuning set, not independent accuracy or a Windows performance benchmark; real digit 2 and full RapidOCR validation remain to be tested.


## Small HUD and stable objective observations (0.9.16)

For a small HUD (portrait diameter below 85 pixels), the normal rounded crop remains primary. A near-matching but unresolved objective can use an interpolated fractional-coordinate crop from the same captured region. The alternative has to agree with the primary ranking on layout and objective family. An unresolved digit can also use the interpolated crop when both variants agree on identity. No extra screen capture is made. Hatch scores are evaluated only for plausible exit icons. A generator icon skips the unrelated collapse-bar scan.

On 89 previously supplied frames resampled to 1920×1080, correct numerals improved from 61/67 to 64/67, and objective icon results from 86/89 to 88/89 (including the correctly rejected frame without objectives). At 1280×720, correct numerals improved from 62/67 to 65/67, and icon results from 88/89 to 89/89. At original 2560×1440 the result remains 65/67 digits and 89/89 icon results. Errors in numeral identity remained zero. These are resized copies of the tuning set, not actual independent matches at those resolutions. Brightness 25% variants were also tested; the 720p digit result was 64/67. Windows CPU and actual OCR performance still require real-device validation.

The live journal keeps the most recent sampled objective data, hides it if the HUD becomes unavailable or the reading expires, and displays the recognition source and endgame indicators. Unsampled objective fields do not erase the last reading. Repeated hatch-open observations after a recording gap do not create duplicate events. Confirmations expire after three seconds, and a missing collapse observation does not establish completion of the last generator.

## HUD state and action disambiguation (0.9.17)

When hook or sacrifice is the top reference, a neutral-intensity silhouette checks for a curved hook versus a broad skull. The alternative must also have a strong matching reference. The chase detector checks paired side strokes, rejects a central circular power indicator, and uses bilateral brightness and temporal evidence for obsession arms. Stale per-slot history is cleared after an observation gap, invalid HUD or unavailable survivor. This remains heuristic, not a direct report of the game's internal chase flag.

An ambiguous survivor activity can be checked by removing the slowly varying background from the minimum RGB channel. Only agreeing silhouettes pass the fallback. All operations use the existing cropped HUD; no additional captures, external services or dependencies.

Validation on the 89 previously supplied frames: three hook/skull errors corrected, and two recovery and one repair observation restored. All other state and activity classifier outputs were unchanged on these frames. Selected chase examples rejected passive obsession and scenery; the bright obsession sequence correctly starts tracking after its passive frames. These are tuning examples, not a gold-labelled accuracy benchmark. Low-contrast chase cues, different HUD scales, and actual Windows CPU/FPS require further testing.

## Consistent survivor transitions (0.9.18)

Survivor state intervals share a single transition timestamp: the previous
interval ends where the next one starts. The first observed frame of the
confirmed next state supplies that timestamp, not the later confirmation frame.
A short unrecognized portrait does not discard pending evidence. The ordinary
two-observation rule still applies; up to two strong (confidence at least .90)
single-frame intermediate stages can be accepted when a compatible subsequent
state is confirmed within a short window. The event records that it was
confirmed by sequence and its time is approximate. A single flicker followed
by the same stable state is still rejected. Direct jumps that skip an expected
phase (such as downed to hooked) leave the affected interval incomplete instead
of inventing a carry event or its duration. A drop from the killer's grasp
to the ground is recorded separately from recovery or release while injured.

Longer than three seconds without a recognized portrait or valid HUD are
treated as observation gaps. An interval stops at its last confirmed state,
and the next observation starts a new, possibly incomplete interval. No
transition is inferred across the gap. Confirmed incapacitation ends any
incompatible chase or survivor activity at the same boundary when their
observations are still fresh; otherwise the interval ends at its last reading
and is marked incomplete. No new captures or database schema changes are
required. The existing database is not rewritten.


### Cross-checking observations (0.10.8)

The recorder rejects duplicate and out-of-order HUD frames. Weak state matches
need extra independent observations; a single terminal flash cannot finish an
active match. The final strong sacrifice may be recorded immediately only if
the other three outcomes were independently confirmed beforehand and the
survivor was confirmed hooked. A single observed pickup supported by a downed
state or a subsequent hook can still be retained. Missing intermediate phases
are marked approximate, not fabricated.

Chase and activity evidence must agree with a visible, compatible survivor
state. A confirmed deep-wound bar overrides a healthy portrait; a delayed
timer cannot contradict a more recent incapacitating state. Generator progress
cannot increase within the same match, even after a HUD gap. A lower confirmed
counter after reacquisition establishes the number of completed generators,
but not their exact completion times. Contradictory digit/powered-gate evidence
does not confirm either transition. These are conservative visual checks, not
game-server events; unusual mechanics and occlusion can still cause omissions.
