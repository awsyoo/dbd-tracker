# DBD Tracker user guide

[Project overview](../README.md) · [Privacy](../PRIVACY.md) · [Game rules and material review](release-readiness.md)

## Quick start

**Windows 10/11 (64-bit): no Python, Git or command line required.**

1. [Download the Windows installer](https://github.com/awsyoo/dbd-tracker/releases/latest) and select the file ending in `Windows-x64-Setup.exe`.
2. Run the installer, choose your language and optionally create a desktop shortcut.
3. Launch **DBD Tracker** from the Start menu and follow the first-run wizard.

Already use DBD Tracker? Close the previous instance before installing. Data stored in `%LOCALAPPDATA%\DBDTracker` is reused automatically. If your old version stored data next to its BAT files, choose that previous folder when the new app offers to import it. Originals are preserved. No Google Sheets setup is required again if its settings and local credentials were migrated.

The installer is not code-signed. Windows may show an unknown-publisher warning; download only from the official Releases page.

The first-run setup wizard offers language, nickname, balanced or lower-CPU capture profiles, and a demo match. Leave timeline recording off if you only want post-match statistics. Automatic map detection can be disabled independently of the timeline. Older matches retain an unknown map until edited.

### Calibration before the first match

[Align the six templates](calibration.md) for the scoreboard, lobby roles, shared match HUD and both map sources. Each module requires its own saved regions at the current resolution. TAB can reveal the map without ending the match or clearing the log; F9 prefills the confirmed map.

### Notifications

Open **Notifications** (bell) in the top bar to see match saves, history edits, ZIP transfers, synchronization, settings, errors and updates. Filter unread items or errors and warnings, mark one or all as read, or clear the list. Automatic update checks do not interrupt work with a dialog; select an update notification and choose Check for updates to confirm installation. The last 200 notifications are retained locally. Repeated errors within a minute are grouped. Nicknames, paths and raw exception messages are not stored.

### Navigate the desktop app

All core sections now share one window, and filters stay in place when switching between them. Open the searchable command menu with **Ctrl+K** (also available by mouse). **Ctrl+1–6** switch between Overview, My statistics, Match history, Players, Characters, and Perks & builds. **Ctrl+7** opens Overlays, **Ctrl+8** opens Live match log, and **Ctrl+9** opens Encounter graph. F9 records the scoreboard; the Test match and Settings buttons are in the sidebar. Exports, optional Google Sheets sync and updates are available from the command menu.

### Twitch streamer badges

In **Overlays → Streamers**, enable the module with the default DecAPI provider (no login), or connect official Twitch. It reads calibrated nickname regions in either lobby role, skips recognizable anonymous character names, and shows matching public Twitch channel status next to the visible nickname. Pending, no-channel, offline and live badges are shown beside the names; the Lobby activity panel explains the recognition and lookup status. No gameplay stream is opened. [Setup and limitations](streamers.md).

### HUD timers

Calibrate **Match HUD** once for both roles, then open **Overlays → Timers**; detection signatures are built in. Enable the independent Will to Live (Decisive Strike) and Endurance countdowns. An optional recovery countdown estimates up to 10 seconds after a survivor is healed from dying to injured. This estimates possible duration, not actual equipped perks. The purple ring shows the Will to Live estimate; the yellow shield ring shows Endurance. An independent hook-stage countdown estimates the current stage from the visible life bar when supported by the calibrated HUD, including inferred pauses. Buttons 1–4 preview the timers, and size and opacity are adjustable. No screenshots or game files are stored. See [setup and limitations](hook-timers.md).

### Clock map overlay

Open **Overlays** (Ctrl+7) to explicitly enable the separate clock callout module. Download missing Classic images directly from Hens for local use or import your own, set position, size and opacity, and test the window. Ctrl+Alt+M (fallback Ctrl+Alt+F11) toggles only the map. F10 toggles all overlays. The caption shows registered shortcuts. Artwork is not bundled pending permission. Calibrate both the intro and TAB map regions. See [setup and limitations](map-overlay.md).

**Overlay layout:** open **Overlays → Layout** to drag the map and adjust display settings. HUD and nickname recognition are calibrated in **Calibration**; Twitch badges stay centered above nickname regions. Use the built-in preview, load a screenshot or capture the foreground game once after three seconds. Save to apply; preview images are not stored.

Map detection for match history is independent of the callout overlay and the timeline, is enabled by default in Settings, and does not require map artwork. The detected map is prefilled in the F9 review; you can correct it there.

### Personal statistics

Open **My statistics** to see the local dashboard with survivor and killer results, scores, rolling 7/30/90-day filters, and interactive activity and performance charts. Unknown outcomes and disconnects do not count as losses. Kill rates use only matches with all four death/escape outcomes. The dashboard updates after changes to history. Best escape streak and best streak of 3+ kills use known results. My statistics also links to the following views:

- **Play sessions:** grouped by saved match timestamps, with a configurable idle gap. No match duration is inferred.
- **Against killers:** your escape rate and team results for each known opposing killer, including anonymous opponents.
- **Maps:** results by map and role; correct unknown or incorrect maps in match history.
- **Activity heatmap:** local weekday/hour counts, scores and outcomes; [details](activity-heatmap.md).

### Players

Open **Players** to search by nickname, sort by match count or dates, filter allies/opponents and find repeat encounters. Open a profile to view each match, its result, characters, scores and recorded perks. Open a match directly to correct its data. Profiles refresh after edits or deletions. Profiles support local identity labels to distinguish colliding nicknames. Identical nicknames are not proof of the same account. See [player cards](player-profiles.md). Open **Encounter graph** (Ctrl+9) to explore observed co-appearances, filter by time or minimum shared matches, and inspect connections. Co-appearance is not evidence of friendship or a permanent party. See [graph guide](encounter-graph.md). Anonymous players remain in match/perk statistics, not in this directory.

### Perks and builds

Open **Perks & builds** to compare individual perks or exact combinations, independent of slot order. Select survivor or killer, your own builds, other players, allies or opponents, and a time period. Compare pairs and triples as well as complete builds. Search in either game language and by former perk names. Confirmed picks include readable perks from partial builds; pick rates use only complete builds, including known empty slots. Outcome rates exclude disconnects and unknown outcomes (killer rates require all four survivor outcomes). Small result samples are marked in amber; recorded associations are not proof of a perk's effectiveness. Anonymous players are included.

To display actual perk artwork, click **Import artwork** in Perks & builds or Characters, then **Get default artwork** to open the NightLight page in your browser. Download the Default Icons ZIP to your Downloads folder; the tracker detects the new completed archive and imports it automatically. Alternatively select a ZIP or PNG folder you are permitted to use. Compact thumbnails appear in analytics, profiles and saved-match editing. Without a pack, known perks use initials; unknown and empty slots have distinct symbols. Import is optional and independent of OCR. Perk icons and character portraits are imported together, stored in `data/perk-icons` and `data/character-portraits`, and excluded from ZIP backups. Delete these folders while the app is closed to remove artwork. Existing users can re-import the same pack to add portraits. Disable interface animations in Settings → General; Windows reduced-motion and high-contrast settings are respected.

### Characters

Open **Characters** to compare survivor and killer selection frequency, encounters, average scores and known-outcome rates. Filter your own matches or other participants and select a time period. Search either game language or legendary outfit aliases. Character profiles show the filtered match history and exact builds; open a match directly to edit it. Multiple survivors using the same character in one match count as separate picks but one match. Anonymous participants are included; unknown characters remain a separate group. Unplayed catalog characters can be shown with a checkbox.

### Local match history

Open **Match history** to browse saved matches. Search by player nickname, character (either language), date or number; filter by role. Double-click or select Open and edit to correct the players, scores, outcomes and perks. Delete requires confirmation. The SQLite database is the source of truth; CSVs are refreshed locally. Google Sheets sync is manual by default; enable automatic sync in Settings if needed.

### Try without the game

Click **Test match** in the main window to explore the review screen and search perk selectors using synthetic example data. Test save never writes match history, syncs to Google Sheets, or learns perk references.

### Record your first match

After each match, open **MATCH SCOREBOARD** and keep it visible until capture. Automatic recording is enabled by default in Settings → General. Reliable results are saved automatically; uncertain results open the review dialog (Save / Ctrl+Enter). Unknown perks remain unknown and can be edited in history. If automatic detection fails, press **F9** to capture manually. The tracker reads only the 39 saved scoreboard fields at the calibrated resolution. Recalibrate after changing resolution or UI scale. Anonymous players are included in match and perk statistics, but their nicknames are not recorded. Visible nicknames are retained even when a player is replaced by a bot.

Example of the encounter summary (fictional data):

| Player | Matches | Relationship | First seen | Last seen |
| --- | ---: | --- | --- | --- |
| ExamplePlayer | 3 | Ally, opponent | 18.12.2026 20:15 | 24.12.2026 21:31 |
| ExampleKiller | 2 | Opponent | 20.12.2026 18:42 | 23.12.2026 19:06 |

## Data transfer

Open **Settings → Data → Export and import**. Select match history, timelines, player metadata, preferences and overlay layout as needed, then save a ZIP. On another computer, choose Import ZIP, inspect the contents and confirm. Matches are merged by fingerprint without overwriting existing records. Included preferences replace corresponding local values. A ZIP backup is created in `data/backups` before import. Statistics are recalculated. Archives may contain selected nicknames and history but exclude tokens, keys, Google Sheets connections, screenshots, maps and recognition references. Only timelines linked to saved matches are included. Uncompressed data is limited to 128 MB.

## Perk recognition

A built-in database of 10,227 multi-template similarity signatures covers all 339 catalog labels (327 unified names). Normalized glyph shape, position and fine contours help distinguish visually similar perks. No icon download or manual installation is required. After capture, review the four perk slots per participant. Type part of a perk name to filter the live list, then select with the mouse or arrow keys and Enter. Missing fields are highlighted in red and uncertain fields in amber; saving is never blocked. Renamed perks from Halloween, Hellraiser, Chucky and the historical Stranger Things removal are treated as a single identity with both names displayed, e.g. Will to Live (Decisive Strike). Old and new names are searchable, and historical statistics are merged on export. Visually ambiguous unrelated perks may require manual selection; empty and unknown slots are distinct.

The optional perk reference button (`Эталоны перков`) can import a local ZIP or extracted PNG folder, for example an updated [NightLight Default Icons](https://nightlight.gg/packs/default) pack. Local corrections stay on your PC and are preserved by updates. The repository contains only recognition hashes and names, not game images. Search by either English or Russian titles, including historical names, regardless of the selected language. The game-name catalogue is sourced from [DBD FOG](https://dbdfog.ru/perks/) and archived Russian naming references; see [assets/README.md](../assets/README.md). Recognition is best-effort; unusual UI scaling and new or visually identical icons may require correction. Perk pick rates use fully recognized builds; partial builds contribute to a separate count.

## Performance and optional live tracking

Use Settings → Performance to adjust each module's maximum capture rate with a slider or numeric input. F9 is independent of these settings. Choose the lower-CPU setup profile or lower rates and leave the timeline off on slower computers. Lower rates can miss short HUD events. The Diagnostics page shows actual capture frequency, memory, CPU and processing times, not a game FPS benchmark. Copied diagnostics include the active Python thread count; the page stops refreshing when hidden.

The live match log measures fast HUD scans separately from background OCR. Raising capture limits does not speed up text inference; injuries, hooks and chase indicators are confirmed independently. Late text results retain their capture time. The game HUD must be visible and calibrated for reliable state detection.

**Timeline:** recording HUD events is off by default. Enable it in Settings or Live match log (Ctrl+8). Recording starts when the map name is confirmed, even if its overlay is disabled, or when the gameplay HUD is verified. After saving with F9, open Timeline in match history. Filter multiple event categories using checkboxes, zoom the timeline and select events. Main statistics, sessions, player cards and heatmap do not require timeline data. See [timeline setup and limitations](timeline.md).

Optional overlays are independent of match recording. They use visible screen data only; their use is not approved by Behaviour Interactive. Read each module's limitations before enabling it.

## Google Sheets (optional)

1. Create a dedicated Google spreadsheet.
2. Enable the Google Sheets API in Google Cloud, create a service account and generate a JSON key.
3. Share only that spreadsheet with your service account email as an Editor.
4. Enter its URL and select the JSON key in the tracker settings.

Keep the JSON key outside the repository. Your match history, configuration, reference data and credentials are not intended for GitHub. Fresh installations use `%LOCALAPPDATA%\DBDTracker` for local data. Existing portable installations retain their data location.

## Updates and troubleshooting

The installed app checks for new stable GitHub releases at startup and when you choose **Updates**. Confirm to download the matching installer, verify its SHA-256 digest, close the app and install/restart. Alternatively, download the latest installer from Releases and run it again. Settings, match history and credentials are kept outside the installation directory. Uninstall normally from Windows Settings; your data is retained.

Source installations still support the clean Git clone update flow. If it fails, close the app and use `update.bat` followed by `start.bat`. Source startup errors can be diagnosed with `start-debug.bat`.

To report a bug, open an issue with the app version and steps to reproduce. Do not attach unredacted screenshots, credentials, configuration or match history.

[Developer guide](development.md)

## Catalog updates

Open **Settings → Catalogs** to see the active game patch and catalog revision, check manually or turn off automatic checks. The app checks the official project catalog on GitHub at startup and every six hours. Updated character names, costume aliases, perk titles and translations are downloaded as data only, validated and used on the next normal launch. No installer or login is needed. Offline or invalid updates leave the existing catalog intact. New perk names can be selected manually; automatic icon recognition requires separate visual references. Match history and existing identifiers are retained.


## Release history

Open the release-notes icon in the top bar to read and search bundled release history. A red dot indicates an unread installed version. Older notes without English translations are labeled as Russian originals.

### Timeline appearance

Settings → Appearance opens the optional local PNG folder. Import agreed PNGs retrieves the approved catalog only after confirming permission; alternatively copy authorized PNGs manually. Missing images leave descriptive labels. Both health improvements are shown as Healed; duplicate generator completion is hidden in favor of Exit gates powered. See [timeline](timeline.md) for supported filenames and limitations.
