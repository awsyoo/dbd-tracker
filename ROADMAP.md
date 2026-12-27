# DBD Tracker roadmap

Ideas agreed for future development. These are planned improvements, not promises or release dates.

## High priority

- [ ] Standalone Windows installer and executable, without installing Python or Git.
- [x] Modern dark desktop interface matching the project branding (0.4.6).
- [x] Unified workspace, persistent filters and searchable command menu (0.5.0).
- [x] Play sessions derived from saved match timestamps, configurable gap and role-specific streaks (0.9.20).
- [ ] Continue improving screenshot, nickname, outcome and perk recognition; 0.9.23 adds layout and fine-contour checks.
- [x] Browse, edit and delete saved matches from inside the application (0.4.7).
- [x] Built-in personal dashboards and charts, without requiring Google Sheets (0.4.8).
- [x] Character-specific performance and selection history in the desktop app (0.4.11).

## Next

- [ ] Simplify Google Sheets setup through an optional Google sign-in (OAuth), deferred while the app becomes the primary statistics interface.
- [x] Player profiles, encounter history and repeat-player search (0.4.9).
- [x] Expanded player cards, matchup graph and identity disambiguation (0.9.8).
- [x] Interactive encounter graph with time and connection-strength filters, search and shared-match navigation (0.9.9).
- [x] Weekday/hour activity heatmap, based on scoreboard save timestamps and independent of optional timeline capture (0.9.10).
- [x] Analyze perk and build usage and outcomes, with sample-size caveats (0.4.10).
- [x] Perk pair/triple usage and outcome comparisons with minimum sample sizes (0.9.19).
- [x] Map-specific statistics independent of optional timeline capture (0.9.19).
- [x] Live capture rates, process CPU and recognition performance diagnostics (0.9.19).
- [x] First-run setup wizard and optional demo (0.9.19).
- [x] Multi-select checkbox filters and searchable controls (0.9.21).
- [x] Compact unhook timer visuals and preview (0.9.24).
- [ ] Validate variable UI scales and HUD detection on a wider independent set of Windows gameplay captures.
- [ ] Local OBS overlay for streaks and session statistics, with privacy controls.
- [ ] Optional post-match generator and hook metadata; notes.
- [x] Personal survival statistics against individual killer characters, including anonymous opponents (0.9.20).
- [ ] Streamline verified catalog updates after game patches.

## Later

- [ ] Manual 1v1 timer and score tracking.
- [x] Experimental standalone clock map module, local import and OCR (0.6.0).
- [ ] Obtain permission for Hens Classic map distribution and validate OCR across game resolutions; provide bundled authorized pack.
- [ ] Shareable strategy maps and editor.
- [ ] Project website with screenshots, a quick-start guide and release downloads.

Local-first processing, privacy, manual review, compatibility with existing data, and no game-memory access remain core requirements.
