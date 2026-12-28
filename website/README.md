# DBD Tracker website
The public site uses one HTML template, localized copy, CSS design tokens, and a small vanilla JavaScript module. No dependencies, analytics scripts, cookies, remote fonts or game artwork are needed.
 
Design direction: an editorial match log. Alternatives considered were a cinematic horror landing page (atmospheric but distracting) and a generic SaaS dashboard (functional but less specific to the game). The chosen palette uses graphite, warm white, restrained red and accessible role colors. The demo uses fictional match data and is explicitly labeled as a web reconstruction of product features.

Build locally:
```sh
python website/build.py --offline --output _site
```
Open `_site/index.html` or `_site/ru/index.html`. Omit `--offline` to retrieve the latest installer details from GitHub. The build falls back to the releases page if the API is unavailable. Enable GitHub Pages with GitHub Actions as the source in repository settings. The Website workflow publishes changes to website files and refreshes after successful Tests workflows. The site does not alter the desktop app or its data.
