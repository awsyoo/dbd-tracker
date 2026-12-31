# Recognition pipeline (0.14.x)

## 0.14.0 foundation

The approved baseline is stage 2 (0.13.5). CaptureService remains the only
source of game frames. GameStateEngine remains the only writer of game
phase/match identity. No detector may write SQLite, change overlay visibility
or start/finish a session directly.

- `recognition/regions.py`: fractional client regions converted to absolute
  screen rectangles; preserves negative monitor origins and validates bounds.
  Existing calibrated layouts remain in use until detector migration.
- `recognition/preprocessing.py`: prepare one current frame, reuse deterministic
  crops by original frame identity and transform options; raw independent
  images and normalized images are never substituted for the retained F9
  snapshot. Crop-only legacy full-frame borrowers keep their existing contract.
  Default cache: 32 regions, estimated 8 MiB, plus at most one borrowed full
  image; older in-flight consumers can temporarily retain their own view.
- `recognition/scheduler.py`: admission, not another capture or thread pool.
  Live OCR waits in a bounded queue of six pending jobs; high priority can
  displace queued lower priority work; latest keyed requests replace obsolete
  waiting requests; check cancellation before/during wait and before returning
  results. Running native OCR is not forcibly interrupted, and its existing
  subprocess timeout/recovery remains active. The queue wait is three seconds
  by default. No callback runs while holding the admission lock.
- `recognition/ocr.py`: one shared live pool by model path/language. Phase,
  maps and generator/end refinement are medium priority, lobby and timeline
  names are normal, score text is background. Each individual OCR call, not an
  entire multi-slot scan, enters the queue. Live OCR guards apply input age
  ceilings: 3 s for generator/end refinement, 20 s maximum for mixed phase/map,
  name and lobby scans (lobby still revalidates labels on fresh frames).
  The stage-2 state validator applies its stricter phase limit. Twitch network
  work remains outside.
- `recognition/pipeline.py`: distinct live OCR, scoreboard watcher, retained
  results and visual lanes. F9 still pins and admits through the existing
  memory-bounded ScoreboardInbox before recognition; no freshness timeout or
  replacement for already accepted retained frames. Title detection has its
  own OCR model/lane, retained scoreboard reader has an independent lane.
  The stamped analyze_live API rejects duplicate or older detector frames and
  discards running results superseded by a newer sequence/generation. Its
  caller must still validate the delivered stamp on the state-engine thread.
  It is available for the detector migrations;
  existing timer/timeline visual workers remain independent for this milestone
  so OCR cannot introduce a HUD wait.
- Diagnostics on the capture settings page show the live OCR pending/cancelled
  counts and reused regions. Counters contain no image or OCR text.

The scheduling policy is a starting configuration, not a measured optimum.
A single active live inference caps process contention; this can delay lobby
refinement behind phase/map work. Real-game latency and CPU/GPU comparison
can justify separately tuned lanes. No GPU provider or model is enabled
without benchmarks. Existing 0.13 validation remains in GameStateEngine;
detector-specific evidence/validation is a later migration, not duplicated here.

## 0.14.1 shared portrait classifier

The production composition passes one PortraitDetector instance to timers,
timeline and phase probing. It reuses the existing numerical shape
descriptors and explicit skull/hook/slash checks; calibrated references from
the timer settings are shared and invalidate the cache on change. The cache
contains only immutable readings and exact-content digests, not images; up
to 192 entries and single-flight reuse for identical concurrent crops.
Four slots use the existing calibrated profile geometry. A deep-wound bar
is a separate tri-state flag; positive evidence also rules out a healthy
portrait. Unrecognized/invalid observations remain unknown; scores are
evidence strengths, not calibrated probabilities. Disconnect is not guessed
from missing HUD; explicit BOT/identity evidence is a later migration.
Legacy standalone paths are preserved for regression/compatibility tests.
Real-game benchmark data is required before claiming accuracy gains.

## 0.14.2: confirmed gameplay transitions

The existing fast HUD sampling worker submits one four-slot observation batch
to GameStateEngine, even when timer overlays are disabled but timeline is on.
It verifies the HUD layout and never decides the transition in managed mode.
The owner rejects duplicate, stale, foreign-session and obsolete-epoch frames.
The validator maintains four confirmed states, independent candidate evidence,
and continuity. Strong mobile/hook transitions require distinct frames;
terminal matches require three strong readings and cannot revert in the same
match. A missing or weak portrait, changed layout, or capture outage breaks
continuity; an observed new state may be recorded without claiming an unhook.
No intermediate stage is inferred. Hooks released after positive, continuous
observations produce one timestamped transition in PortraitsConfirmed, consumed
by timers and timeline in independent subscribers. The timeline's remaining
HUD activity, generator and score logic is unchanged. Standalone legacy
confirmation paths remain for compatibility tests, not managed desktop use.
Thresholds and latency targets must be validated with real local recordings.

## 0.14.3: map banner and phase evidence

The independent map detector uses the bundled EN/RU map names, exact and
fuzzy matching, and rejects contradictory recognized realm labels. It caches
the exact crop digest, locale and result, not the source image. The retained
banner sampler holds a bounded local set of distinct captures (including
two identical-looking frames) and drains it independently of the current HUD.
The managed map overlay and timeline consume confirmed match metadata rather
than performing additional banner OCR. Phase probing shares the same detector;
a weak map match alone no longer establishes the loading phase.
The core retains early observations until their exact capture sequence belongs
to a confirmed session and accepts agreeing independent frames in quality or
completion order, with a bounded evidence window and conflict rejection.
Existing scoreboard/F9 match binding reads that confirmed session map.
Known limitation: the local catalog's realm labels and actual game banner
variations require independent real-match validation, especially Russian
realms. A full structural scoreboard migration is the next milestone.

## Acceptance gates

- Run `python -m unittest discover -s tests -v` against the exact branch.
- Regression: pinned F9 across a capture loss, manual inbox capacity, auto
  detection while live OCR is busy, generation changes, bounded scheduler,
  cancelled stale inference, priority and queue eviction, original crops,
  negative monitor origin, no cross-frame cache reuse.
- Windows Actions: complete unit and installer/smoke jobs; no merge or stable
  release until reviewed and real-game checks pass.
- Measure real frames at multiple resolutions/HUD scales and languages. Keep
  any raw screenshots or recordings (including nicknames) local; synthetic
  fixtures may be committed. Stage 0.14.1+ must not infer a hook release from
  missing HUD evidence or invent intermediate events.
- Until the independent real-game validation set exists, no numerical accuracy
  or latency targets are claimed met.

Subsequent milestones: 0.14.1 portrait states; 0.14.2 validated transitions and
events; 0.14.3 maps/phase; 0.14.4 lobby/scoreboard/nicknames; 0.14.5 perk/outcome
matching and original-crop review; 0.14.6 replay, benchmark and tuning.
