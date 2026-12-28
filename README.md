<img src="assets/logo.png" alt="DBD Tracker logo" width="100" align="right">

# DBD Tracker

**Dead by Daylight match tracker for Windows.**

Free and open source. Build your personal match history, discover recurring opponents and see which perks, characters and builds actually appear in your games.

[![Windows tests](https://github.com/awsyoo/dbd-tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/awsyoo/dbd-tracker/actions/workflows/tests.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/awsyoo/dbd-tracker)](https://github.com/awsyoo/dbd-tracker/releases/latest)

**[Download for Windows](https://github.com/awsyoo/dbd-tracker/releases/latest)** · **[Website](https://awsyoo.github.io/dbd-tracker/)** · [Installation](#quick-start) · [Releases](https://github.com/awsyoo/dbd-tracker/releases) · [Community](https://github.com/awsyoo/dbd-tracker/discussions) · [Русский](README.ru.md) · [Privacy policy](PRIVACY.md)

**One key after each match:** open MATCH SCOREBOARD → press F9 → review → save.

## Main features

| Match tracking & analysis | Players & loadouts |
| :--- | :--- |
| **[Automatic scoreboard recognition](#record-your-first-match)**<br>Capture nicknames, characters, outcomes, scores and perks in one keypress. | **[Player profiles & repeat encounters](#players)**<br>See who you played with or against, how often and when. |
| **[Survivor & killer statistics](#personal-statistics)**<br>Escape rates, kills, best escape and 3+ kill streaks, scores and trends. | **[Perks & builds](#perks-and-builds)**<br>Compare your builds and other players' picks, including anonymous participants. |
| **[Match history](#local-match-history)**<br>Search, filter, edit and delete saved matches. | **[Characters](#characters) & [killer matchups](#personal-statistics)**<br>See character usage and your results against specific killers. |
| **[Activity & play sessions](#personal-statistics)**<br>Hourly heatmap, session summaries and map results. | **[Interactive encounter graph](docs/encounter-graph.md)**<br>Explore shared matches and connections between players. |

## Optional in-game tools

| Tool | What it does |
| :--- | :--- |
| **[Map callouts](docs/map-overlay.md)** | Clock overlays with adjustable position, size and opacity; experimental map detection. |
| **[Unhook timers](docs/hook-timers.md)** | Estimated Will to Live (Decisive Strike) and Endurance countdowns after unhooking or recovery from the dying state. |
| **[Twitch streamer badges](docs/streamers.md)** | Possible matching channels and live status beside visible lobby nicknames. |
| **[Match timeline](docs/timeline.md)** | Record visible HUD events and inspect them in a filterable timeline. |

These experimental modules are optional and have independent capture limits. Timeline recording is off by default. Map artwork is not bundled.

**Local by default.** No account, cloud OCR, Ollama or Google Sheets required. SQLite keeps your history on your PC; CSV export and Google Sheets sync are optional. The tracker does not read game memory or automate gameplay. Hidden nicknames are not retained.

> Early beta: recognition may require manual correction. English and Russian interfaces are available; perk and character names follow the selected language. Google Sheets headers remain in Russian for compatibility. Legendary outfits are grouped under the [base character](docs/character-names.md).

[Changelog](CHANGELOG.md) · [Roadmap](ROADMAP.md) · [Report a bug or suggest a feature](https://github.com/awsyoo/dbd-tracker/issues/new/choose) · [Game rules & material review](docs/release-readiness.md)

## Quick start

**Windows 10/11 (64-bit): no Python, Git or command line required.**

1. [Download the Windows installer](https://github.com/awsyoo/dbd-tracker/releases/latest) and select the file ending in `Windows-x64-Setup.exe`.
2. Run the installer, choose your language and optionally create a desktop shortcut.
3. Launch **DBD Tracker** from the Start menu and follow the first-run wizard.

Already use DBD Tracker? Close the previous instance before installing. Data stored in `%LOCALAPPDATA%\DBDTracker` is reused automatically. If your old version stored data next to its BAT files, choose that previous folder when the new app offers to import it. Originals are preserved. No Google Sheets setup is required again if its settings and local credentials were migrated.

The installer is not code-signed. Windows may show an unknown-publisher warning; download only from the official Releases page.

The first-run setup wizard offers language, nickname, balanced or lower-CPU capture profiles, and a demo match. Leave timeline recording off if you only want post-match statistics. Automatic map detection can be disabled independently of the timeline. Older matches retain an unknown map until edited.

### Navigate the desktop app

All core sections now share one window, and filters stay in place when switching between them. Open the searchable command menu with **Ctrl+K** (also available by mouse). **Ctrl+1–6** switch between Overview, My statistics, Match history, Players, Characters, and Perks & builds. **Ctrl+7** opens Overlays, **Ctrl+8** opens Live match log, and **Ctrl+9** opens Encounter graph. F9 records the scoreboard; the Test match and Settings buttons are in the sidebar. Exports, optional Google Sheets sync and updates are available from the command menu.

### Twitch streamer badges (experimental)

In **Overlays → Streamers**, enable the module with the default DecAPI provider (no login), or connect official Twitch. It reads floating names above survivors in a killer lobby, skips recognizable anonymous character names, and shows matching public Twitch channel status next to the visible nickname. Pending, no-channel, offline and live badges are shown beside the names; the Lobby activity panel explains the recognition and lookup status. No gameplay stream is opened. [Setup and limitations](docs/streamers.md).

### HUD timers (experimental)

In **Overlays → Timers**, align the four circles with your survivor portraits; detection signatures are built in. Enable the independent Will to Live (Decisive Strike) and Endurance countdowns. An optional recovery countdown estimates up to 10 seconds after a survivor is healed from dying to injured. This estimates possible duration, not actual equipped perks. The purple ring shows the Will to Live estimate; the yellow shield ring shows Endurance. An independent hook-stage countdown estimates the current stage from the visible life bar, including inferred pauses. Buttons 1–4 preview the timers, and size and opacity are adjustable. No screenshots or game files are stored. See [setup and limitations](docs/hook-timers.md).

### Clock map overlay (experimental)

Open **Overlays** (Ctrl+7) to explicitly enable the separate clock callout module. Download missing Classic images directly from Hens for local use or import your own, set position, size and opacity, and test the window. F10 hides or resumes it. Artwork is not bundled pending permission; automatic detection is experimental. See [setup and limitations](docs/map-overlay.md).

**Overlay layout:** open **Overlays → Layout** to drag the map, calibrate the four HUD portraits separately for killer and survivor, and adjust the position and size of Twitch badges relative to nicknames. Use the built-in preview, load a screenshot or capture the foreground game once after three seconds. Save to apply; preview images are not stored.

Map detection for match history is independent of the callout overlay and the timeline, is enabled by default in Settings, and does not require map artwork. The detected map is prefilled in the F9 review; you can correct it there.

### Personal statistics

Open **My statistics** to see the local dashboard with survivor and killer results, scores, rolling 7/30/90-day filters, and interactive activity and performance charts. Unknown outcomes and disconnects do not count as losses. Kill rates use only matches with all four death/escape outcomes. The dashboard updates after changes to history. Best escape streak and best streak of 3+ kills use known results. My statistics also links to the following views:

- **Play sessions:** grouped by saved match timestamps, with a configurable idle gap. No match duration is inferred.
- **Against killers:** your escape rate and team results for each known opposing killer, including anonymous opponents.
- **Maps:** results by map and role; correct unknown or incorrect maps in match history.
- **Activity heatmap:** local weekday/hour counts, scores and outcomes; [details](docs/activity-heatmap.md).

### Players

Open **Players** to search by nickname, sort by match count or dates, filter allies/opponents and find repeat encounters. Open a profile to view each match, its result, characters, scores and recorded perks. Open a match directly to correct its data. Profiles refresh after edits or deletions. Profiles support local identity labels to distinguish colliding nicknames. Identical nicknames are not proof of the same account. See [player cards](docs/player-profiles.md). Open **Encounter graph** (Ctrl+9) to explore observed co-appearances, filter by time or minimum shared matches, and inspect connections. Co-appearance is not evidence of friendship or a permanent party. See [graph guide](docs/encounter-graph.md). Anonymous players remain in match/perk statistics, not in this directory.

### Perks and builds

Open **Perks & builds** to compare individual perks or exact combinations, independent of slot order. Select survivor or killer, your own builds, other players, allies or opponents, and a time period. Compare pairs and triples as well as complete builds. Search in either game language and by former perk names. Confirmed picks include readable perks from partial builds; pick rates use only complete builds, including known empty slots. Outcome rates exclude disconnects and unknown outcomes (killer rates require all four survivor outcomes). Small result samples are marked in amber; recorded associations are not proof of a perk's effectiveness. Anonymous players are included.

### Characters

Open **Characters** to compare survivor and killer selection frequency, encounters, average scores and known-outcome rates. Filter your own matches or other participants and select a time period. Search either game language or legendary outfit aliases. Character profiles show the filtered match history and exact builds; open a match directly to edit it. Multiple survivors using the same character in one match count as separate picks but one match. Anonymous participants are included; unknown characters remain a separate group. Unplayed catalog characters can be shown with a checkbox.

### Local match history

Open **Match history** to browse saved matches. Search by player nickname, character (either language), date or number; filter by role. Double-click or select Open and edit to correct the players, scores, outcomes and perks. Delete requires confirmation. The SQLite database is the source of truth; CSVs are refreshed locally. Google Sheets sync is manual by default; enable automatic sync in Settings if needed.

### Try without the game

Click **Test match** in the main window to explore the review screen and search perk selectors using synthetic example data. Test save never writes match history, syncs to Google Sheets, or learns perk references.

### Record your first match

After each match, open **MATCH SCOREBOARD**, press **F9**, review the results, and press Save (Ctrl+Enter). The tracker locates the repeated scoreboard grid across different resolutions and UI scales; unfamiliar layouts may still need a corrected game UI scale or manual review. Anonymous players are included in match and perk statistics, but their nicknames are not recorded. Visible nicknames are retained even when a player is replaced by a bot.

Example of the encounter summary (fictional data):

| Player | Matches | Relationship | First seen | Last seen |
| --- | ---: | --- | --- | --- |
| ExamplePlayer | 3 | Ally, opponent | 18.12.2026 20:15 | 24.12.2026 21:31 |
| ExampleKiller | 2 | Opponent | 20.12.2026 18:42 | 23.12.2026 19:06 |

## Perk recognition

A built-in database of 10,227 multi-template similarity signatures covers all 339 catalog labels (327 unified names). Normalized glyph shape, position and fine contours help distinguish visually similar perks. No icon download or manual installation is required. After capture, review the four perk slots per participant. Type part of a perk name to filter the live list, then select with the mouse or arrow keys and Enter. Missing fields are highlighted in red and uncertain fields in amber; saving is never blocked. Renamed perks from Halloween, Hellraiser, Chucky and the historical Stranger Things removal are treated as a single identity with both names displayed, e.g. Will to Live (Decisive Strike). Old and new names are searchable, and historical statistics are merged on export. Visually ambiguous unrelated perks may require manual selection; empty and unknown slots are distinct.

The optional perk reference button (`Эталоны перков`) can import a local ZIP or extracted PNG folder, for example an updated [NightLight Default Icons](https://nightlight.gg/packs/default) pack. Local corrections stay on your PC and are preserved by updates. The repository contains only recognition hashes and names, not game images. Search by either English or Russian titles, including historical names, regardless of the selected language. The game-name catalogue is sourced from [DBD FOG](https://dbdfog.ru/perks/) and archived Russian naming references; see [assets/README.md](assets/README.md). Recognition is best-effort; unusual UI scaling and new or visually identical icons may require correction. Perk pick rates use fully recognized builds; partial builds contribute to a separate count.

## Performance and optional live tracking

Use Settings → Performance to adjust each module's maximum capture rate with a slider or numeric input. F9 is independent of these settings. Choose the lower-CPU setup profile or lower rates and leave the timeline off on slower computers. Lower rates can miss short HUD events. The Diagnostics page shows actual capture frequency, memory, CPU and processing times, not a game FPS benchmark. Copied diagnostics include the active Python thread count; the page stops refreshing when hidden.

**Timeline:** recording HUD events is experimental and off by default. Enable it in Settings or Live match log (Ctrl+8). Recording starts when the map name is confirmed, even if its overlay is disabled, or when the gameplay HUD is verified. After saving with F9, open Timeline in match history. Filter multiple event categories using checkboxes, zoom the timeline and select events. Main statistics, sessions, player cards and heatmap do not require timeline data. See [timeline setup and limitations](docs/timeline.md).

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

For developers: install [Git for Windows](https://git-scm.com/download/win) and [Python 3.12 x64](https://www.python.org/downloads/), clone the repository, run `install.bat` and `start.bat`. To build the standalone installer, install Inno Setup 6 and run `installer/build.bat`. See [installer documentation](docs/windows-installer.md).

Run unit tests from the source checkout:

```sh
python -m unittest discover -s tests -v
```

## Project structure

- `dbd_tracker/`: application source, recognition, analytics and desktop interface.
- `assets/`: bundled recognition references and branding.
- `scripts/`: update, migration and maintenance tools.
- `tests/`: automated tests and fixtures.
- `docs/`: detailed guides.

The root `tracker.py` is a compatibility launcher; `install.bat`, `start.bat` and `update.bat` work as before. Existing portable data remains in its original location.

## Help the project

- Try it for a few real matches and [report recognition errors or installation problems](https://github.com/awsyoo/dbd-tracker/issues/new/choose).
- Request features or contribute a fix through a pull request.
- Star the repository if it is useful to you.

Please read [Security](SECURITY.md) before sharing diagnostic data.

## License

[MIT](LICENSE). An independent fan project, not affiliated with Behaviour Interactive. Dead by Daylight and its artwork belong to their respective rights holders. Third-party assets are not covered by the code license.
