# 0.13.x game state candidate

The owner of game phase and session identity is GameStateEngine on the Tk
thread. Controllers receive immutable snapshots and typed events. Recognition
workers supply frame-derived timestamps and do not write state. The capture
generation and monotonically increasing sequence identify the original sample.
Menu, search, lobby, loading, match_start, match and results are independent of
capture availability and recognition/storage status.

Legacy detector adapters map rule strength to confidence (verified or ordinary
positive evidence), not a calibrated probability. Stage 3 will provide
detector-specific calibrated evidence.

Positive phase evidence requires two distinct frames, except a verified
scoreboard. Unknown/missing HUD and lost capture never imply a match boundary.
HUD after results may be spectating and is not accepted as a new match without
positive lobby/loading/menu evidence. The match UUID is allocated on loading
or the first verified active/results evidence. Observations from archived
sessions only enrich their own map. A verified retained F9 scoreboard with no
known interval receives an isolated archive ID, not the current match ID.
Session identity is retained in the existing match fingerprint field;
legacy entries are not migrated. Cross-restart reconciliation and durable
pending drafts are deferred to stage 4.

Testing and release gates:
- Unit tests: transitions, distinct-frame confirmations, stale generation,
  archived map, capture interruption, launch from mid-match/results, two
  equal scoreboards with different UUIDs, edits and duplicate UUID saves.
- Windows CI: full regression suite and installer smoke test.
- Real game: launch in each phase, lobby cancellation, Alt+Tab, minimized
  window, two consecutive equal results, F9 while OCR busy, watcher disabled,
  delayed banner OCR during next lobby, map and timers visibility, Twitch
  exit, timeline linkage and compatibility with a historical database.
- Stage 1 eight-hour capture soak and performance comparison still required.
- No stable release until game/Windows checks pass. Legacy standalone phase
  and timeline implementations remain as compatibility paths for older tests,
  but the GUI constructs managed controllers exclusively.
