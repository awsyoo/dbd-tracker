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

1. Download the regular [Default Icons](https://nightlight.gg/packs/default) ZIP for the current game patch.
2. In the tracker, select the perk reference button (`Эталоны перков`) and choose the ZIP or extracted folder.
3. Review the four perk slots per participant after capture. Correct uncertain matches in the review dialog. Unknown and empty slots are distinct.

The reference images and corrections stay on your PC. No game images are distributed in this repository. Recognition is best-effort and can require correction after game updates or with unusual UI scaling. Perk pick rates use fully recognized builds; partial builds contribute to a separate count.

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
