# Game rules and third-party material review

Reviewed 28 December 2026. This is a technical and documentation review, not legal clearance or approval from Behaviour Interactive (BHVR). A public URL, a lack of memory access or an open-source license does not grant permission to use game assets or provide gameplay assistance.

## Game rules

The [official EULA](https://deadbydaylight.com/eula/) restricts unauthorized third-party programs and use of game content. The [permanent-ban policy](https://support.deadbydaylight.com/hc/en-us/articles/4408586444308-What-actions-will-result-in-a-permanent-ban) prohibits tools providing unintended unfair advantages. The [fan-content guidelines](https://support.deadbydaylight.com/hc/en-us/articles/4437901307668-General-guidelines-on-fan-created-content) do not grant blanket permission, and third-party licensed content may require separate authorization.

| Feature | Assessment pending written clarification |
| --- | --- |
| F9 post-match OCR, local statistics, match history | Lower gameplay risk: records visible, completed-match data. Not an official approval. |
| Automatic map identification for history | Reads visible map name; no gameplay prompt required. |
| HUD timeline, used for post-match review | Lower relative risk when no live tactical assistance is displayed; still ask about screen polling during trials. |
| Clock callout overlay | Live tactical aid; ask BHVR separately and obtain artwork authorization. |
| Unhook / recovery and hook-stage timers | Highest concern: calculated live countdowns can affect decisions. Do not advertise them as safe or approved. |
| Twitch lobby lookup and repeat-encounter badges | Can affect lobby decisions; possible identity mismatch, stream-sniping and third-party data disclosure concerns. Never present matching channels as verified players or encourage stream-sniping. |

Ask [BHVR Player Support](https://support.deadbydaylight.com/hc/en-us/requests/new) for a feature-by-feature written policy clarification. If the support team cannot decide, ask it to route the request to the appropriate team. Until then, promote post-match analysis, keep live features optional and disabled by default where applicable, and do not claim ban immunity. If BHVR disallows a feature, disable or remove it from public distribution rather than trying to evade detection.

## Asset and license inventory

| Material | Findings / action |
| --- | --- |
| Original tracker code | MIT. This does not change third-party licenses. |
| App logo and icon | Project-specific hook/chart design. Keep documentation of provenance. |
| User-supplied brand banner | Contains a recognizable game-inspired tally motif; permission to use third-party branding in promotion is not established. Prefer the separate app icon for social previews pending clarification. |
| Hens Classic maps | The [source page](https://hens333.com/callouts/) credits Lethia and diesermerlin, based on work by Broosley and Evo and modified by Zexov. No blanket redistribution license identified. Do not bundle, mirror, relicense or advertise the artwork as included before all relevant rights holders give permission. The current importer fetches files only after explicit action and a permission warning. Prefer manual import of authorized user materials while permission is pending. Ask for permission to automate direct downloads separately from redistribution. |
| Timeline pictograms | Only the approved file names and exact source URLs are bundled. Optional source import requires explicit permission confirmation; files remain local. No third-party PNGs are redistributed. |
| Perk recognition models and signatures | Numerical hashes generated from NightLight Default Icons, not original icon images. The [NightLight documentation](https://docs.nightlight.gg/icon-packs/tutorial) describes its default pack as game image files, not open artwork. Hashes reduce reproduction risk, but permission for their creation and distribution is not established. Ask BHVR about numerical recognition features and NightLight about its pack conditions. Retain source/version attribution. |
| HUD signatures and timeline features | Numerical features derived from supplied gameplay captures, not raw screenshots. Same clarification needed from BHVR. |
| Character and perk names | Names and aliases only, not illustrations, descriptions or copied article prose. Community and game sources documented under assets/README.md and docs/character-names.md. Check source terms before importing larger datasets. The [DBD Wiki copyright page](https://deadbydaylight.wiki.gg/wiki/Dead_by_Daylight_Wiki:Copyrights) states CC BY-NC-SA 4.0 for content it may lawfully license; game content retains its original ownership. Do not treat the catalog as a license for all underlying content. |
| OCR engine/models | [rapidocr-onnxruntime 1.4.4](https://pypi.org/project/rapidocr-onnxruntime/1.4.4/) lists Apache-2.0. [RapidOCR](https://github.com/RapidAI/RapidOCR) attributes derived model weights to PaddleOCR rights holders. Verify exact bundled model files and accompanying notices from the release wheel; upstream current documentation alone is not proof for every older model file. |
| Dependencies, Python, Tcl/Tk | Build script collects installed license/notice files into the installer; audit exact resolved versions and transitive packages and files. Preserve upstream notices. PyInstaller's [licensing exception](https://pyinstaller.org/en/stable/license.html) permits bundled apps with their own license subject to dependencies. This is not a complete binary-level license audit. |
| Public demo and screenshots | Synthetic match data in website and real desktop screenshots generated from an isolated fictional database. No raw gameplay screenshots are included in the tracked tree. Review new promotional screenshots for names, unrelated third-party artwork and other private data. |

The current tracked repository inventory and packaging allowlist were checked. Historical Git objects, previously distributed installer contents, exact resolved dependency licenses and written ownership permissions still require separate verification. Do not represent this review as blanket clearance.

## Release gates

- Written BHVR clarification for each live module and numeric recognition references.
- Written authorization for automated Hens map downloads and any future redistribution, covering credited contributors.
- Clarify source/catalog/model rights and keep an asset and license inventory; do not apply MIT to third-party assets.
- Public bilingual privacy policy and accurate descriptions of optional network transfers.
- Sign public installers only through a verifiable signing provider; see [Windows code signing](windows-code-signing.md).
