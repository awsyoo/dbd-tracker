# DBD Tracker

English · [Русский](README.ru.md)

A local match tracker for Dead by Daylight on Windows. Press F9 on the post-match scoreboard, review the recognized results and save. Track encounters, outcomes, characters, perks and builds in SQLite and CSV, with optional Google Sheets synchronization.

The tracker captures the visible game window on demand. It does not access game memory, modify the game, or automate gameplay. No Ollama or cloud OCR is required. The interface and spreadsheet labels are currently in Russian.

## Quick start

1. Install [Git for Windows](https://git-scm.com/download/win) and [Python 3.12 x64](https://www.python.org/downloads/).
2. Clone the repository:

   ```sh
   git clone https://github.com/awsyoo/dbd-tracker.git
   ```

3. Open the cloned folder and run `install.bat`.
4. If upgrading an older installation, close it and run `migrate.bat` **before** starting the new version. Select the old folder to copy your local data and credentials without deleting the originals.
5. Run `start.bat` and enter your in-game nickname.

After each match, open **MATCH SCOREBOARD**, press **F9**, review the results, and press Save (Ctrl+Enter). Anonymous players are included in match and perk statistics, but their nicknames are not recorded. Visible nicknames are retained even when a player is replaced by a bot.

## Perk recognition

A built-in multi-template database of compact similarity hashes covers all 339 perk names in the current catalog. No icon download or manual installation is required. After capture, review the four perk slots per participant. Type part of a perk name to filter the live list, then select with the mouse or arrow keys and Enter. Missing fields are highlighted in red and uncertain fields in amber; saving is never blocked. Will to Live (Decisive Strike) is treated as one perk in recognition and history. Other visually ambiguous perks require manual selection; empty and unknown slots are distinct.

The optional perk reference button (`Эталоны перков`) can import a local ZIP or extracted PNG folder, for example an updated [NightLight Default Icons](https://nightlight.gg/packs/default) pack. Local corrections stay on your PC and are preserved by updates. The repository contains only recognition hashes and names, not game images. Recognition is best-effort; unusual UI scaling and new or visually identical icons may require correction. Perk pick rates use fully recognized builds; partial builds contribute to a separate count.

## Google Sheets (optional)

1. Create a dedicated Google spreadsheet.
2. Enable the Google Sheets API in Google Cloud, create a service account and generate a JSON key.
3. Share only that spreadsheet with your service account email as an Editor.
4. Enter its URL and select the JSON key in the tracker settings.

Keep the JSON key outside the repository. Your match history, configuration, reference data and credentials are not intended for GitHub. Fresh installations use `%LOCALAPPDATA%\DBDTracker` for local data. Existing portable installations retain their data location.

## Updates and troubleshooting

Close the tracker, run `update.bat`, then `start.bat`. Updates pull source changes and install dependencies without replacing your local match history. For startup errors, use `start-debug.bat`.

To report a bug, open an issue with the app version and steps to reproduce. Do not attach unredacted screenshots, credentials, configuration or match history.

Run unit tests locally after installation:

```sh
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE). An independent fan project, not affiliated with Behaviour Interactive. Dead by Daylight and its artwork belong to their respective rights holders. Third-party assets are not covered by the code license.
