# Changelog (English)

Recent releases and future changes. The complete historical record is available in the [Russian changelog](CHANGELOG.md). New releases require matching version sections in both files.

## 0.20.3

- Refines section transitions with an animated accent line, heading and active navigation marker. Pages remain immediately interactive.
- Adds short color transitions for button hover, overlay workspace tabs, embedded panels and notification feedback.
- Effects cancel on rapid navigation and respect interface and Windows accessibility settings. In-game overlays, recognition and stored data are unchanged.

## 0.20.2

- Adds independent generator count placement to Match HUD calibration. Exit, hatch, portraits and activity regions retain their coordinates; existing calibration remains valid.
- Tests independent offset persistence and the new crop used by visual and OCR recognition.

## 0.20.1

- Restores four attached survivor activity regions in the shared SVG HUD without invalidating prior calibration.
- Restores visible survivor HUD role evidence and action start/end/duration recording. A confirmed killer role does not scan activity regions.
- Ground recovery is recorded again. Removes substitute pictograms; authorized users can import the exact approved PNG catalog. Only source references, not game artwork, are bundled.
- Adds end-to-end calibration, crop and recorder regression checks.

## 0.20.0

- Unified graphite palette with a violet accent, semantic status colors, readable text and focus states.
- Saved and live timelines share pictograms, text labels and optional local PNGs. Settings → Appearance opens the PNG folder. No game artwork is bundled.
- Health improvement is shown as Healed, unhook and death have dedicated icons; duplicate generator completion and separate mending are hidden from the presentation. Original records are preserved.
- Nearby timeline events are clustered, selection is synchronized with the table, and filtering retains the scroll position.
- Updated website styling, documentation and regression tests.

## 0.19.0

- Retires the separate Qt interface, dependencies, tests and installer shortcut. Tkinter is the supported desktop interface; old launch options open it for compatibility. Match history and saved calibrations are preserved.
- Applies readable dark input, numeric and dropdown styles, including selected, focused, read-only and disabled states, throughout the application.
- Ctrl+Alt+M toggles only the map, with Ctrl+Alt+F11 as a fallback if registration fails. The caption lists registered shortcuts, including F10 for all overlays.
- Updates the user guides, calibration documentation and bilingual website for the supported live modules and 1.0 preparation. Recognition, privacy and permission limitations remain documented.

## 0.18.5

- Confirms downed and carried glyphs using shape and contrast inside the calibrated portrait; improves red injury slashes and recovers partially clipped hook glyphs. Weak healthy readings cannot confirm a quick heal.
- TAB and temporary HUD loss no longer end an active match or clear its journal; last confirmed states and generator count are retained. Nicknames alone cannot end a match without a real result screen.
- F9 resolves the recognized map by session identity. Late confirmation enriches the retained draft without modifying another match or a manually selected map.
- Twitch badges are centered above the top edge of nickname regions. Exit and hatch regions can be moved individually without altering the saved portrait alignment.
- Evaluation on 12 annotated portraits from three gameplay frames and 972 derived variants: 945 correct readings and 27 unknown healthy portraits. These are not independent matches; scripts/evaluate_hud.py supports local evaluation of new annotated frames.

## 0.18.4

- Replaces repeated general text detection in calibrated lobbies with one recognition-only batch of horizontal text lines inside the saved nickname rectangles. Gives lobby OCR its own bounded admission lane.
- Displays provisional local roster entries immediately; external lookups still require independently confirmed phase and nickname observations. Missing or clipped slots no longer block the other readable players.
- The classic runtime continues to disable uncalibrated modules and does not revert to automated geometry searches. Existing SVG coordinates are unchanged.
- Verified locally against both supplied lobby screenshots and synthetic regressions. Live capture, external Twitch services and unavailable local Cyrillic recognition require separate validation.

## 0.18.3

- Each of the four lobby nickname rectangles is independently movable and resizable on both axes. Existing saved coordinates are preserved.
- Twitch distinguishes unavailable background capture, missing fresh frames and unconfirmed lobby recognition. Returning to the game resumes capture without treating stale nicknames as current.
- Lobby confirmation uses a fresh verified frame; a survivor lobby confirmed by the own nickname skips killer-region OCR. Screenshot recognition was tested locally; live capture and external Twitch lookup still require verification.

## 0.18.2

- Fixes downed and escaped HUD glyph recognition and initializes live names/current status thumbnails when joining a match mid-session.
- Reads nickname regions attached to the calibrated portraits; recognizes partially depleted endgame collapse bars. The exit glyph confirms the final generator without conflating a missing digit or hatch with completion.
- Matches complete map/realm labels with or without an article; accelerates automatic scoreboard verification with single-line score OCR.
- Each lobby nickname rectangle can be moved independently without invalidating existing calibration. Lobby OCR uses raw text first and contrast recovery if needed.
- Live validation of the intro, results and lobby remains necessary.

## 0.18.1

- Restores the legacy Tk interface as the default; Qt remains available with `--qt-ui` and its interface is unchanged.
- Six approved v1 SVGs in a dedicated Calibration page: independent translation and uniform scaling over screenshots, local crop previews, including all 39 scoreboard fields.
- Saves exact capture-size placements in `data/template-calibration.json`. Changed resolutions require recalibration; missing templates disable their recognition without legacy geometry guesses.
- Recognition is restricted to approved regions. The scoreboard and lobby SVGs omit headings/controls, so their confirmation relies on rows and nicknames; live game validation is still required. Fixed normalized notifications and collapse areas need no separate setup.

## 0.18.0

- One exact-resolution calibration profile supplies user-approved recognition regions. No automatic scale or location search in the production runtime; unconfigured features stay inactive.
- Calibration page with Ctrl+Alt+C frame capture, screenshot import, region testing and profile export/import. F9 remains match capture and F10 controls overlays.
- Separate intro/TAB map crops, one shared portrait profile, four name regions per lobby role and manually confirmed scoreboard fields with repeated-row preview.
- Retired hook-stage counting, hook countdown and deep-wound detection while preserving injury, hook/unhook, Will to Live, Endurance and prior historical records.
- Qt is now the default and only supported launch path for strict calibration. Map-intro sampling is bounded; TAB is an explicit retry source.

## 0.17.16

- Require a visible diagonal red injury overlay, not merely a portrait close to an injured reference. Copper hair and warm clothing cannot trigger a reference-only injury.
- Retain map-intro frames more frequently and add a separate in-match TAB recognition source. Both title regions can be calibrated independently from a local screenshot or a fresh game capture and tested with OCR before saving. TAB is observed without interception; conflicting or ambiguous titles remain unknown.
- Prioritize the standard scoreboard's row dividers and text alignment over coloured decorations, including cases with dim opponent rows and hidden killer perks. Unverified geometry remains review-only.
- Includes synthetic regression cases and desktop calibration tests. Actual gameplay screenshots and Qt rendering still require live validation.

## 0.17.15

- Add a small subdued hint above the map: Ctrl+Alt+M · Show / hide, localized to the interface language. The shortcut toggles only the in-game map presentation without clearing the recognized map, hiding timers or hiding Twitch. F10 still controls all overlays.
- Fall back to an appropriately labeled F10 hint if the map shortcut is taken and F10 is available; register F9, F10 and Ctrl+Alt+M independently. Tested hide/restore, placement on multiple monitors and Qt rendering; real in-game shortcut availability and positioning still require Windows gameplay validation.

## 0.17.14

- Preserve a confirmed hook through brief HUD animation. Four sustained weak but consistent healthy/injured readings with readable neighboring slots confirm release. Endurance and Decisive Strike timers start once; capture gaps and match changes cannot manufacture a release.
- Recognize the central red-and-white skull as death, distinguish pale healthy portraits and ignore external effects. Terminal death and sacrifice states cannot be overwritten by incidental readings.
- Use a reduced image and a fast exact-name path for map-banner OCR. Two independent agreeing frames can confirm the map regardless of processing order. The overlay can show the confirmed map during loading and the map is carried to the match result.
- Checked the supplied four-state screenshot, 127 frames of earlier footage and synthetic unhook/banner sequences. Live release, actual banner latency and native Windows positioning still require gameplay validation.

## 0.17.13

- Determine health from the central HUD icon. White killer-power rings and adjacent yellow bars cannot manufacture an injury. Deep wound is evaluated separately only for an injured portrait.
- Recognize the central hook symbol despite red lighting and animations; its geometry takes precedence over injury and sacrifice lookalikes. Brief pickup/carry flashes cannot create false events. A confirmed unhook starts both timers once.
- Show only the nickname, state and portrait in the live journal. Visible HUD thumbnails remain in match-scoped memory only; hide the internal bot takeover marker from journals while preserving correct player attribution. A single secondary HUD miss does not imply loss of gameplay.
- Verified the supplied footage for injury, downing, carrying and hooking. Unhook was checked with a synthetic continuation and regression tests; native overlays and other HUD variants still require live gameplay validation.

## 0.17.12

- Fix Twitch badge flicker: partial visual tracking updates only successfully located labels, preserving the other windows and independent per-player visual anchors.
- Confirm a nickname over at least two independent OCR frames. Visual reuse and previews cannot authorize a lookup. Cache the Twitch result for the player's entire visit; retry only failed or inconclusive requests.
- Add configurable nickname edit tolerance (0–3, default 1) in Twitch settings, applied only to established names and more strictly to short names. Never use fuzzy names to search for channels; character changes do not change player identity.
- Confirmed slot vacancy or repeated evidence of a new nickname ends the old visit; late responses cannot affect a replacement. Add regression tests. Native rendering and live roster changes still require in-game validation.

## 0.17.11

- Tighten READY/UNREADY and BACK OCR regions, with broader fallbacks for other languages and scales. CANCEL alone does not confirm a lobby; menu, search and loading evidence do not count as lobby.
- Independent lobby confirmation is no longer dropped when the phase detector reports unknown on the same frame.
- Identify roles using paired labels: the player's own name (configured or exact profile match) in survivor lobbies, the killer caption or at least two distant label pairs in killer lobbies. Emblem color alone is not proof of role. Do not send new uncertain names to Twitch if self identity is temporarily unreadable.
- Display the confirmed lobby role in both interfaces, and distinguish unknown phase from a confirmed non-lobby phase. Add regression tests.

## 0.17.10

- Fix killer lobby detection when the role caption is absent (custom games and countdowns), using independent floating-label evidence. Survivor lobbies still require reliable self-identity confirmation.
- Recover missed nickname lines under known character headers, retain a successful OCR search region, and normalize whitespace in known anonymous aliases. Anonymous players get neutral badges without Twitch requests.
- Independent visual tracking of both text lines updates badge positions up to five times per second without OCR. Late results cannot rewind a more recent position; changed identities require new confirmation.
- Add label-tracking performance statistics and regression tests. Verified on local custom-lobby footage; native rendering and public matchmaking still require live-game validation.

## 0.17.9

- Split visual phase detection from control OCR and provide an independent phase OCR admission lane. Fast HUD observations no longer wait for map or scoreboard OCR.
- Hide Twitch badges on the first reliable lobby departure signal or expired frame lease. Late results cannot re-show the badges in gameplay.
- Associate verified retained intro frames with the current session even when OCR finishes after HUD acquisition. Two independent verified map observations can establish loading before HUD; reject stale, unrelated and uncertain map evidence.
- Preserve reliable individual HUD slots, stabilize confirmed hook states and recover HUD profiles after loss. Timers consume confirmed transitions and never infer a release from an unknown state.
- Deduplicate identical score notifications; use already validated HUD frames for counter OCR, prioritize pending counter confirmation over names, improve OCR recovery and diagnostics.
- Added regression scenarios. Live OCR latency, physical overlay placement and actual in-game recognition accuracy still require Windows validation.

## 0.17.8

- Fixed the lobby OCR frame-freshness exception affecting killer and survivor lobbies using the shared recognition queue.
- OCR readers are recreated after an exception; the actual failure is logged in runtime.log instead of showing a misleading Russian-model hint.
- Cyrillic model downloads retry in the background with a bounded frequency; phase detection can use English while the Russian model is missing and switches once available.
- Regression tests cover both lobby types and exclusion of anonymous names from Twitch lookups. Real gameplay and physical overlay placement still require Windows validation.

## 0.17.7

- New PySide6 (Qt Widgets) interface: nine main workspaces, collapsible navigation, unified dark theme, Ctrl+K command search, Russian and English, system tray and Windows startup.
- Independent core and application services: capture, OCR, storage and all three overlay controllers are independent of the visible page. Twitch follows nickname positions; map and HUD offer separate layout controls.
- Paged history, recognition queue, original perk crops and candidates, protected corrections and undo, advanced analytics, encounter graph, activity heatmap, sessions, characters, data transfer and backups.
- Windows installer offers a separate DBD Tracker (Qt) shortcut; the legacy UI remains the default until live-game and full feature-parity checks are complete. Offline tests do not verify physical alignment, live recognition accuracy or 60 FPS.

## 0.16.6

- A shared manager owns native presentation, visibility, lifecycle, positioning and independent window recovery. F10 suspends presentation without resetting logical countdowns.
- Maps use the match state; selecting a manual scheme cannot change the confirmed match map. Banner OCR has its own admission lane; coherent HUD evidence can confirm gameplay before text recognition when scoreboard structure is absent.
- A single missing portrait no longer discards a recent confirmed anchor. Existing timers survive a temporary HUD or focus interruption. The perk window is explicitly approximate.
- Twitch badges follow recognized nickname positions, independently refresh players and reject responses from other lobby generations. Manual Twitch positioning has been removed.
- The editor supports map and both HUD role profiles, reset and an overlay diagnostics page, including HUD acceptance counters.
- Regression scenarios use synthetic observations; real-match recognition accuracy and the eight-hour continuous acceptance run still require verification.

## 0.15.6

- **0.15.0:** versioned local schema, pre-migration backup, stable historical IDs and nullable unknown scores/maps.
- **0.15.1:** durable F9 and automatic captures; screenshot and job are committed together, and interrupted recognition resumes without blocking on review dialogs.
- **0.15.2:** match UUIDs and independent capture UUIDs; only verified session identity associates recaptures. Ambiguous captures require review.
- **0.15.3:** per-field manual correction protection, audit history and undo, independent enrichment of missing fields.
- **0.15.4:** WAL, FIFO writer admission, indexes, paginated history, cached derived tables, independent persistent CSV and Google Sheets jobs.
- **0.15.5:** full SQLite backups, integrity checks, staged restore, adjustable capture and daily backup retention.
- **0.15.6:** migration, crash recovery, correction and 50,000-match regression tests.

## 0.14.6

- Local labelled image/video replay with separate tuning and validation splits, aggregate recognition accuracy, coverage, latency and confirmed-unhook metrics.
- Simulated missing/stale live frames interrupt validation; retained result screens do not expire.
- Concurrent scoreboard consumers share a single inference; a fast path handles blank and standard-layout frames.
- Explicit ONNX provider benchmark with output agreement; CPU remains the default. Real recordings and local reference images are not published.

## 0.14.5

- Retained ranked perk candidates and screenshot crop coordinates remove duplicate recognition in the review dialog. Similarities are not probabilities.
- Bounded role-specific exact-crop cache is invalidated on local learning; corrected and imported references use silhouette and contour agreement.
- Dedicated outcome classifier accepts locally labelled icon crops. Sacrifice is distinct from death in storage but both count toward deaths. Verified examples of new classes must be supplied locally; unknown icons are not guessed.

## 0.14.4

- Scoreboard recognition requires visual row structure, not the heading alone; a verified icon grid supports detection without a readable heading.
- Individual OCR failures no longer abort the other scoreboard fields or rows.
- Lobby OCR reuses unchanged positions while detecting character changes and periodically refreshing all labels.
- Synthetic regression coverage only; real-match recognition accuracy remains unmeasured.

## 0.14.3

- Shared banner detector and bounded exact-crop cache across phase recognition and the retained banner worker; no duplicate map scan from the managed overlay or timeline.
- Distinct captures can corroborate a map in either completion order. Early evidence is retained until the actual session boundary is confirmed. Conflicting unverified names and recognized contradictory realms are rejected; weak map evidence does not establish loading.
- Existing bilingual map-name catalog is used; real-frame accuracy and full localized realm coverage have not been verified.

## 0.14.2

- The game state engine confirms four portrait states once. Timers and timeline consume the same confirmed unhook event and timestamp.
- Duplicate frames, weak evidence, capture interruptions and layout changes cannot manufacture an unhook or a skipped intermediate event. Portrait sampling runs with timeline enabled even if timer overlays are disabled.
- Synthetic transition tests do not establish real-game accuracy or latency.

## 0.14.1

- One shared visual portrait classifier for timers, timeline and match phase recognition, including locally calibrated reference features and exact-input cache reuse between consumers.
- Deep wound is a separate flag; uncertain/invalid results remain unknown. Four positions use the existing calibrated HUD geometry.
- Transition confirmation moves to a single event source in 0.14.2. Accuracy on an independent set of real matches is not yet measured.

## 0.14.0

- Recognition pipeline foundation: client-relative regions, bounded crop reuse and opt-in image preparation, preserving source coordinates and capture stamps.
- Bounded priority OCR admission with stale-work cancellation; separate critical lanes for retained F9/scoreboard recognition and scoreboard detection. One shared OCR pool for non-critical consumers.
- Queue and region reuse diagnostics. Existing HUD, perk, map and lobby algorithms are preserved for the subsequent detector migration milestones.
- Development branch candidate, not a stable release. Real-game latency, accuracy and performance acceptance remain required.

## 0.13.5

- A single game-state engine with confirmed transitions, independent capture status, match UUIDs and ordered typed events.
- Maps, Twitch, timers, timeline, automatic recording and F9 share a match session. Capture timestamps and window epochs prevent late observations from changing a subsequent match.
- Preserves the existing database schema; known UUIDs are stored in the existing fingerprint field. Decision diagnostics and transition tests.
- Development candidate: real-game and regression tests gate a stable release. Existing recognition algorithms remain in place.

## 0.12.5

- One independent verified-window capture service with persistent Windows Graphics Capture, a bounded fresh-frame buffer, and shared delivery to maps, F9, auto-record, timers, timeline, Twitch and calibration views.
- Independent child watchdog and session recovery without restarting Tracker; window/geometry revalidation. Removed live desktop-grab paths.
- F9 priority, count and estimated-memory bounds for important snapshots, explicit refusal, capture settings, diagnostic metrics and the historical WGC probe. No game-memory access.
- Development candidate: foreground-only GDI / PrintWindow is manually selectable. Real Windows/game measurements and an eight-hour soak gate the default backend and stable release.

## 0.11.11

- Live map, HUD, Twitch and match phase detection continue during results review, saving and synchronization.
- Windows visible-window capture and OCR run in recoverable processes with bounded waits. A stalled worker is restarted on the next request; queues cannot block other consumers indefinitely.
- Google Sheets synchronization no longer blocks captured matches. UI event processing is bounded per tick. Added a local `data/runtime.log` with no screenshots or player names.

## 0.11.10

- Hook-release timers can find the four HUD portraits without manual calibration. Automatic acquisition requires recognized portraits and independent objective evidence; saved calibration remains available.
- Background match saving and delayed phase detection no longer prevent live HUD tracking. A confirmed release starts the correct slot's countdown, and the overlay is excluded from its own captures where supported by Windows.
- Added HUD acquisition and explicit F10-hidden status.

## 0.11.9

- Map banner capture runs independently of OCR about every 400 ms, retaining a bounded buffer of readable frames. Contrast processing also runs after an empty first read; an exact map name with its realm can confirm a brief banner.
- Map evidence is associated with the actual match capture time, including late recognition after another lobby. Review fills an unknown map without overriding manual selection; automatic saves can backfill a verified map later.
- F9 retains the original frame even while the UI is busy and prioritizes manual requests. An event processing error no longer stops subsequent capture processing.

## 0.11.8

- Twitch uses a separate OCR engine, without waiting for map or phase recognition. Detector input and extra passes are bounded, and stable labels can be revalidated visually without rerunning OCR.
- Partial results appear immediately; slow readings are revalidated against a fresh frame without additional OCR. An independent visual watcher checks for lobby exit about every 450 ms and removes badges on a confirmed screen change; positive loading and results evidence also disables them.
- Configured scanning frequency applies before lobby recognition as well.

## 0.11.7

- Experimental Twitch background capture is opt-in, including on upgrades. Native capture runs in a separate process with a timeout; window discovery no longer blocks the UI. Windows may show a capture border when enabled.
- Lobby badges appear before Twitch replies, survive temporary OCR misses and change on confirmed roster updates. Unreadable labels and hidden offline marks retain a neutral indicator.

## 0.11.6

- An independent scoreboard watcher retains the actual frame as soon as the MATCH SCOREBOARD heading is detected, including while the UI is busy. Processing resumes when the app is free, without requiring phase detection or the Continue button.
- Independent map-banner scanner and capture-time map association for F9 and automatic recording.
- A check-for-updates icon with a tooltip is now next to the version in the sidebar footer.

## 0.11.5

- Twitch selects the DBD window automatically, uses Windows window capture when unfocused, and waits for fresh frames if the game stops rendering. Badges appear only over the active game.
- Reliable labels appear before additional OCR passes, and public Twitch results update per player. Added recovery for faint survivor-lobby labels.

## 0.11.4

- Preserve verified map detection independently of newer HUD observations and transfer it to match review before resetting the overlay. Two high-confidence exact reads from different contrast variants can confirm a brief banner.
- Recognize the ordinary scoreboard skull as a death, including dimmed rows, using coarse numerical features measured from the supplied crop.

## 0.11.3

- Match review displays larger original perk crops; unknown perks trigger review instead of automatic saving without the evidence.
- Twitch lobby scanning continues, revalidates slow captures by visible labels, and checks confident names immediately while caching results for the visit.
- Independent scoreboard detection continues even with a HUD hint; failed automatic recognition retries with backoff.
- Timeline rejects ambiguous hook and sacrifice shapes. Timer releases require corroborating timeline evidence.

## 0.11.2

- Detect the final scoreboard using its exact heading even when Continue is unreadable; tolerate slow confirmation scans.
- Preserve the confirmed map through HUD interruptions and long matches, independent of map overlay visibility.
- Add a numerical ordinary-death HUD shape feature. The cause is not inferred; an actual Mori HUD capture is still needed for validation.
- Speed up lobby label detection and expose captured/processed/stale frames, processing time and waiting reasons.

## 0.11.1

- When the GitHub API is rate-limited, check the official release and verify installer integrity using release metadata.
- Twitch scans visible lobby controls without waiting for global phase confirmation. Faster initial OCR passes and clearer lobby status.

## 0.11.0

- Automatically record the visible final scoreboard without pressing F9. Reliable results are saved locally; uncertain results open for review. Enabled by default with a settings switch and per-scoreboard duplicate protection.

## 0.10.10

- Fix Twitch lookups for names with TTV, separators and decorative brackets such as Palych/TTV (). Prioritize explicit Twitch hints; show TV? for unverified hints and gray TV for verified offline channels.

## 0.10.9

- Hide Twitch and encounter badges when loading or gameplay starts, independently of the timeline. Stale recognition results cannot restore the overlay.

## 0.10.8

- Validate survivor state sequences and reject isolated hook, carry and terminal-status flashes. Weak matches require additional independent frames.
- Duplicate or stale frames cannot confirm events; delayed timers cannot override a newer hook.
- Check activity and chase evidence against survivor state; a visible deep wound cannot coexist with a healthy portrait.
- Generator count cannot increase after HUD loss; changes during gaps are marked with approximate timing.

## 0.10.7

- Reduce memory usage with shared read-only frames and small text crops instead of retaining whole screenshots.
- Reuse verified HUD observations for background OCR; calculate diagnostics on demand and avoid redundant live journal widget updates.
- Limit OpenCV internal threading to avoid competing background worker pools, without reducing configured capture rates.

## 0.10.6

- Suppress false injury/healing cycles by detecting diagonal injury slashes independently of portrait similarity; healing requires two seconds of continuous evidence.
- More robust deep-wound bar recognition in dark scenes. Mending requires confirmed bar disappearance on an injured survivor; missed frames do not count as mending.

- Twitch and encounter badges retain the last confirmed lobby roster during short OCR failures, without repeating completed checks.
- Bilingual nickname OCR with small-region rereads, word spacing and a verified background Cyrillic model download.
- Perk diamond geometry rejects square items and hexagonal offerings.
- Correct Windows timer transparency; a confirmed hook with an unreadable bar shows a waiting indicator.
- Merge short interrupted chases, omit recovery-from-dying events, and highlight key timeline events with colors and icons.

## 0.10.5

- Hook timer tolerates dimmer and slightly shifted sacrifice bars; isolated unreadable frames no longer reset its measurement.
- Configurable merging of adjacent chases for the same survivor (default: gaps shorter than 5 seconds), preserving raw events.
- Live journal portraits use locally imported artwork for known characters, with initials otherwise; name and status colors reflect health state.

## 0.10.4

- The live journal displays gameplay events and current states only; technical details remain in the copied diagnostics. Confirmed timer releases are recorded without duplicate events.
- Shared visual HUD classification and an additional digit check for a faint generator icon on an established HUD layout.

## 0.10.3

- Fast HUD processing is independent of OCR. Injuries, carrying, hooks, chases, activities and visual objectives no longer wait for text. One background text worker processes fresh samples without a screenshot backlog.
- Short partial HUD losses are tolerated. Late OCR cannot rewind state or leak into another match. The journal sorts by observation time and updates changed native rows only.
- Hook and recovery timers share additional HUD classification evidence and accept two strong consistent release frames; uncertain transitions still require three frames.
- Separate HUD and background OCR performance metrics; confirmed gameplay suppresses redundant lobby checks.

## 0.10.2

- Artwork import dialog opens Default Icons in the browser and automatically imports a new completed ZIP from Downloads. Manual ZIP and folder selection remain available.
- Perk and portrait imports run in a background thread; F9 remains available while waiting for the archive. The tracker itself does not request downloads from NightLight.

## 0.10.1

### Desktop responsiveness

- Replace expensive tiled Tk image backgrounds on buttons, inputs and cards with lightweight native drawing, retaining the dark palette and keyboard focus states.
- Character portraits, perk icons, native rounded window corners and existing features remain. Recognition, overlays and saved history are unchanged.
- Report the slowest tests in GitHub Actions.

## 0.10.0

### Character portraits and micro-interactions

- Character portraits in history, statistics, player and character profiles, sessions and killer matchups. Most-played characters respect the selected period.
- Import perk and portrait artwork from one local pack; initials appear without artwork. Legendary outfits resolve to the base character.
- Short transitions for the active navigation icon and new notifications, with an option to disable them and respect for the Windows animation setting. The command palette opens without blocking the event loop or changing native window opacity. Recognition and overlays are unchanged.

## 0.9.41

### Perk icons and visual builds

- Perk, pair, triple and build tables, player profiles and character profiles display compact rows of icons while retaining searchable names.
- Test matches and saved match editing update icons as perks are selected; F9 review keeps the actual screenshot crops.
- Import a local ZIP or PNG folder from Perks & builds → Import icons. Artwork stays on the computer; without a pack, tiles show initials, a question mark for unknown perks and a dash for empty slots. Recognition is unchanged.

## 0.9.40

### Release history inside the app

- A dedicated top-bar icon opens a searchable history of versions and release notes.
- A red dot marks unread changes after an update and disappears when you open the history. No interrupting popups.
- Notes are available offline in the interface language when translated, with a link to GitHub Releases.

## 0.9.39

- Independent character and perk catalog updates: startup and six-hour checks, manual check in Settings, local fallback and notifications. New names take effect on the next launch without reinstalling. New visual perk references are not downloaded.

## 0.9.38

- Added a notification center in the top bar with unread count, filters and clear/read controls for match saves, transfer, synchronization, settings and updates. Automatic update checks notify without a popup; installation is initiated on request. Local history coalesces repeated errors.

## 0.9.37

- Added ZIP data transfer with selectable match history, timelines, player metadata, app preferences and overlay layout. Import previews contents, merges without overwriting existing matches, creates a local pre-import backup and excludes keys, tokens and images.

## 0.9.36

- Refined the desktop interface with rounded buttons, navigation, text inputs and main statistics panels while retaining native keyboard controls and visible focus.
- Updated the website preview with matching visual styling and automated screenshots of the actual app.

## 0.9.35

- Map recognition for saved matches now works independently of the map overlay, imported artwork and timeline recording. The confirmed map is preserved when the HUD temporarily disappears.
- Added a unified overlay layout editor: drag and resize maps, calibrate the survivor and killer HUD separately, and position Twitch badges. Preview using a built-in example, a local image or one game capture. Settings remain local.

## 0.9.34

- Moved the hook timer to the right of the native hook progress bar. A compact seconds label replaces the ring and indicates inferred pauses without duplicating the game's own progress indicator.

## 0.9.33

- Removed the redundant hook stage number from the countdown; it displays remaining seconds or the pause indicator only.

## 0.9.32

- Added an optional hook-stage countdown based on visible progress changes. It estimates pauses and stage transitions, hides when uncertain, and does not require timeline recording or extra captures.

## 0.9.31

- Added an optional estimated Endurance countdown when a survivor transitions from dying to injured, reflecting the possible We're Gonna Live Forever effect. The Will to Live countdown does not restart.
- Timer recognition reuses existing HUD features without enabling the timeline or increasing capture frequency.

## 0.9.30

- Estimate the unhook transition from capture timestamps rather than starting only after the confirmation frames.
- Removed the default two-second delay and added a signed timing adjustment from −2 to +4 seconds; preserve custom settings.
- Capture frequency is unchanged. In-game timing differences still need real-match verification.
