# DBD Tracker roadmap

[Русская версия](ROADMAP.ru.md) · [Released changes](CHANGELOG.en.md)

The project is in 1.0 preparation: existing features are supported and the focus is reliability, usability, documentation and release validation, not adding more live gameplay tools. This is a list of outstanding work, not a release-date commitment.

## Before 1.0

- [x] Consolidate the supported desktop UI, documented calibration and live overlays.


- [ ] Test clean installation, updates and recovery on different Windows 10/11 PCs, including two-monitor setups.
- [ ] Validate scoreboard recognition against independently collected, redacted gameplay captures: different resolutions, HUD scales, UI languages, lighting, perks and outcomes.
- [ ] Validate scheduled local backups, retention and restoration; manual ZIP transfer and pre-import backups are available.
- [ ] Add a shareable, anonymized diagnostic report and convenient in-app help and feedback links.
- [ ] Audit Git history for credentials/private data and review resolved dependency licenses and security risks.
- [ ] Obtain written clarification from Behaviour Interactive on live modules and recognition references; keep live features separate from the post-match tracker.
- [ ] Obtain permission for Hens Classic artwork and download/distribution; do not bundle the maps without authorization. Requests have been sent; approval is pending.
- [ ] Recruit independent beta testers, address reproducible issues and prepare a brief product demonstration.

## After validation

- [ ] Streamline catalog updates when the game patches.
- [ ] Evaluate local OBS statistics overlays with privacy controls.
- [ ] Improve optional post-match notes and match metadata, if reliable observations are available.
- [ ] Consider simpler Google Sheets setup based on user demand.

Map editors, 1v1 tools and additional live-game features are deferred until the core experience is stable and relevant permissions are clarified.

## Principles

Local-first, no game-memory access or input automation, optional capture, clear uncertainty, editable records, compatibility with existing data and respect for player privacy.
