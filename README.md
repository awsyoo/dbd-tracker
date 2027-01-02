<img src="assets/logo.png" alt="DBD Tracker logo" width="100" align="right">

# DBD Tracker

**Free, open-source Dead by Daylight match tracker for Windows.**

Record matches, analyze your performance, track repeat encounters and use live overlays. No account or cloud recognition required.

[![Windows tests](https://github.com/awsyoo/dbd-tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/awsyoo/dbd-tracker/actions/workflows/tests.yml)
[![Latest release](https://img.shields.io/github/v/release/awsyoo/dbd-tracker)](https://github.com/awsyoo/dbd-tracker/releases/latest)
[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**[Download for Windows](https://github.com/awsyoo/dbd-tracker/releases/latest)** · **[Website & interactive demo](https://awsyoo.github.io/dbd-tracker/)** · [Русский](README.ru.md)

## Main features

| Match tracking & analysis | Players & loadouts |
| :--- | :--- |
| **Scoreboard recognition**<br>Automatically record the visible final scoreboard after a match. Review uncertain fields; F9 remains available. | **Match history**<br>Search, filter, edit and delete saved matches in one desktop app. |
| **[Personal statistics](#personal-statistics)**<br>Separate survivor and killer results, escape and kill rates, streaks, maps, activity and sessions. | **[Players](docs/player-profiles.md)**<br>Repeat encounters, player profiles, observed shared matches and encounter graph. |
| **Perks & builds**<br>Compare loadouts, including anonymous participants, with optional local perk artwork and character portraits. | **Characters & matchups**<br>Explore character usage and your results against individual killers. |

## Quick start

Windows 10/11 (64-bit). No Python, Git or Google Sheets setup required.

1. [Download the latest release](https://github.com/awsyoo/dbd-tracker/releases/latest) and run the file ending in `Windows-x64-Setup.exe`.
2. Open DBD Tracker, choose your language and enter your in-game nickname.
3. Open **Calibration** and align the templates for the features you use ([instructions](docs/calibration.md)).
4. After a match, open **MATCH SCOREBOARD**. Reliable results are saved automatically; review uncertain fields. F9 remains available for manual capture.

Character and perk names, translations and aliases update independently of application releases ([catalog updates](docs/user-guide.md#catalog-updates)).

Use the release-notes icon in the top bar to read changes after updates, even offline.

Try **Test match** without opening the game. It uses example data and never writes to your history.

**Preparing for 1.0:** the listed features are supported. Recognition may require correction. The installer is unsigned; download only from official Releases. [Installation, upgrades and migration](docs/windows-installer.md).

## Calibration

Open **Calibration**, capture or import a game screenshot and align each of the six SVG templates. Recognition runs only in calibrated regions; missing or resolution-mismatched templates disable the affected recognition. One shared HUD calibration serves both roles. [Calibration guide](docs/calibration.md).

## Personal statistics

Escape rate, average kills, best streaks, map results, character performance, activity heatmap and play sessions are calculated locally. The app distinguishes unknown outcomes from losses. [User guide](docs/user-guide.md) · [Heatmap](docs/activity-heatmap.md) · [Encounter graph](docs/encounter-graph.md).

[Export and import ZIP](docs/user-guide.md#data-transfer) to move your local history and selected preferences to another PC.

## Live match tools

[Clock maps](docs/map-overlay.md) · [HUD timers](docs/hook-timers.md) · [Twitch lobby lookup](docs/streamers.md) · [Match timeline](docs/timeline.md).

Enable the modules separately. **TAB** reads the map without clearing the match log; **F9** uses the confirmed map. **Ctrl+Alt+M** (fallback **Ctrl+Alt+F11**) toggles only the map; **F10** toggles all overlays. These tools are independent of F9 tracking. Live overlays are not officially approved by Behaviour Interactive; gameplay-related permissions are being clarified. Timeline is off by default. Hens artwork is not bundled. [Limitations and rights review](docs/release-readiness.md).

## Privacy & documentation

Your match history stays on your PC by default. Google Sheets sync and Twitch lookup are optional; network-enabled features have separate data flows. Hidden nicknames are not retained as player identities. The app does not read game memory or automate gameplay.

- [User guide](docs/user-guide.md) · [Privacy policy](PRIVACY.md) · [Report a bug](https://github.com/awsyoo/dbd-tracker/issues/new/choose) · [Discussions](https://github.com/awsyoo/dbd-tracker/discussions)
- [Changelog (English)](CHANGELOG.en.md) · [Full changelog (Russian)](CHANGELOG.md) · [Roadmap](ROADMAP.md) · [Developer guide](docs/development.md)

DBD Tracker is an independent fan project, not affiliated with Behaviour Interactive. [MIT license](LICENSE) applies to the original code; third-party game content and marks remain with their owners.
