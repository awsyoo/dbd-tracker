# Privacy policy

Effective: 29 December 2026

DBD Tracker is a free, independent Windows application maintained by the GitHub project awsyoo/dbd-tracker. This policy describes the desktop application and its official GitHub Pages website. You do not need to create an account with DBD Tracker. We do not operate a central match-history service or include advertising, sales of personal data, or automatic analytics/crash-report uploads in the app.

## Data processed on your computer

When automatic recording or map tracking is enabled, the app periodically captures the visible foreground DBD window or its relevant region on your PC to detect the scoreboard or map banner. A detected scoreboard frame is temporarily retained in memory until it can be processed, even when the UI is busy. Pressing F9 also captures the game for local scoreboard analysis. Both automatic recording and map tracking can be disabled in Settings. Reliable results can be saved automatically; uncertain results are reviewed before saving. It stores your configured nickname, visible participant nicknames, local match timestamps, character names, roles, outcomes, scores, perks, maps and other recorded match information. Anonymous participants are counted without recording hidden nicknames as player identities. Local identity labels, recognition references and settings may also be stored.

Optional live modules analyze visible game HUD or lobby images. Map identification for match history may run independently of the map overlay and is enabled by default; the optional timeline is disabled by default. Timeline data can include HUD observations, visible names and event timestamps. In ordinary operation, screenshots are processed in memory and are not uploaded or retained as screenshot files. Images that you explicitly import (such as callout maps or optional perk thumbnails), local recognition references, and copies you create yourself may remain on your device.

Match history resides in a local SQLite database and generated CSV exports, ordinarily under %LOCALAPPDATA%/DBDTracker (older portable installations may use their own folder). Local files are not encrypted by the tracker. Protect your Windows account and backups.

A user-initiated ZIP transfer may contain saved nicknames, match data, linked timelines, local player labels, Twitch candidates and selected preferences. The archive is not encrypted. It excludes authentication tokens, API keys, Google Sheets connection details and images. Before import, a local ZIP backup is created in `data/backups`. Delete or protect these copies independently.

The local notification history retains up to 200 operation events, timestamps, read status, repeat counts and limited numeric/version metadata. It excludes raw error messages, names, paths and credentials, is not uploaded or included in ZIP transfer, and can be cleared in Notifications.

## Optional network services

- GitHub: the app checks for new releases at startup by default, and retrieves updates when requested. Disable automatic update checks in Settings if desired. The separate catalog check downloads only public name metadata from GitHub at startup and every six hours by default; it can be disabled independently in Settings → Catalogs. GitHub receives ordinary network request information such as IP address; match data is not sent for update checks.
- Google Sheets: if you configure a spreadsheet and request synchronization or enable automatic sync, the app sends match and player statistics, including visible nicknames, to your selected spreadsheet using your service-account credentials. Google handles its copy under its own policies and your sharing settings. The JSON key lives on your computer; Google authentication uses it to authenticate requests. The tracker does not send the key to its maintainer.
- Twitch lobby lookup: off by default. When enabled, visible non-anonymous nickname variants are sent to the chosen provider (DecAPI, Heatsync with DecAPI fallback, or official Twitch API) in a recognized lobby. The provider receives network request information. The connection test sends a public test channel. Matching channels are only candidates, not verified identities. Positive channel candidates and check timestamps may be stored locally for players already in your saved history. Optional experimental background capture, disabled by default, may capture the selected DBD window through Windows Graphics Capture even when another app is active; it does not capture the other app. Windows may display a system capture border. Lobby screenshots and a full live lobby log are not uploaded. Optional Twitch authorization uses the system browser and stores credentials in Windows Credential Manager when supported.
- Cyrillic recognition: enabling the optional Twitch lobby scanner can download a pinned, SHA-256-verified RapidOCR model from ModelScope if it is not already installed. The request downloads only model data (about 9 MB); no nicknames or screenshots are sent to the model host. Recognition runs on your computer.
- Callout maps: if you explicitly request the Classic download, it requests the map catalog and image files directly from Hens; no match information is sent. Import only materials you are permitted to use. No Hens artwork is bundled.
- Opening external links (including a Twitch stream or support website) uses your browser and the destination's privacy practices.

External services have their own policies: [GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement), [Google](https://policies.google.com/privacy), [Twitch](https://www.twitch.tv/p/en/legal/privacy-notice/), [DecAPI](https://docs.decapi.me/), [Heatsync](https://heatsync.org/) and [Hens](https://hens333.com/). We do not control their logging, retention or international transfers. Enabling external lookup or sync may transmit data outside your country.

## Website and support

The official website is hosted by GitHub Pages and contains a fictional interactive demo, not your actual match records. We do not add analytics scripts, advertising trackers, account forms or cookies to the site. GitHub as host may collect technical request information under its own privacy policy. Links to Releases, Issues and Discussions lead to GitHub services.

If you choose to share a diagnostic report, screenshot or issue, you control what you send. Diagnostic text may contain recognized HUD text and nicknames. Public GitHub issues and discussions are visible to others. Redact names, keys, tokens, personal paths and history before posting. Do not publish another player's private information.

Imported perk and character artwork is processed and stored in local thumbnail folders only. It is not transmitted, bundled in the installer, or included in data exports. If you choose Get default artwork, the tracker opens the NightLight page in your browser and checks only candidate ZIP names and file metadata in your Downloads folder for up to ten minutes, locally. It checks matching new archives for artwork entries; no local filenames or contents are sent to NightLight.

## Retention, correction and deletion

Local history is retained until you edit or delete it. Use Match history to correct or delete individual matches. Minimal deleted-match IDs and timestamps may remain to keep synchronization consistent; player identity labels and Twitch candidates are pruned when there are no corresponding saved encounters. CSV copies, backups and spreadsheets may retain earlier data separately.

To remove all local tracker data, close the app, back up what you want to retain, and delete its profile folder (including config, database, generated exports and imported references). Uninstalling alone intentionally preserves this profile. Disconnect Twitch in the app and revoke its authorization in Twitch if applicable; remove any remaining credentials from Windows Credential Manager. Remove your Google service-account key and revoke it in Google Cloud if no longer needed. Delete any separate backups and Google Sheets copies yourself.

As the app has no central match database, the maintainer cannot inspect or delete records on other users' computers. Users are responsible for managing their local records and any spreadsheets or reports they choose to share, and for respecting other players' privacy and applicable rules.

## Contact and changes

For general questions or privacy concerns, contact the maintainer through the [project's GitHub Issues](https://github.com/awsyoo/dbd-tracker/issues/new/choose). Ask for a private contact channel before disclosing any sensitive information. For security issues, use private vulnerability reporting if available. Never include personal data or credentials in a public ticket.

We will update this policy if processing changes. The effective date and history of revisions are available in the repository. This is an explanation of the project's actual data handling, not a promise of anonymity, official game approval or legal compliance in every jurisdiction.
