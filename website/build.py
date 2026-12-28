"""Build the static, bilingual GitHub Pages site using only the standard library."""
import argparse
import html
import json
import os
import re
import shutil
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "website"
REPO = "awsyoo/dbd-tracker"
RELEASES = f"https://github.com/{REPO}/releases/latest"


def fetch_release():
    """A failed release lookup must not prevent the website from deploying."""
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "dbd-tracker-pages"},
    )
    if os.environ.get("GH_TOKEN"):
        request.add_header("Authorization", f"Bearer {os.environ['GH_TOKEN']}")
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            data = json.load(response)
        version = str(data["tag_name"])
        if not re.fullmatch(r"v?\d+\.\d+\.\d+(?:[-.][a-zA-Z0-9.]+)?", version):
            return None
        for asset in data.get("assets", []):
            name = asset.get("name", "")
            url = asset.get("browser_download_url", "")
            if (name.endswith("Windows-x64-Setup.exe")
                    and url.startswith(f"https://github.com/{REPO}/releases/download/")):
                return {"version": version, "download": url}
        return {"version": version, "download": RELEASES}
    except (OSError, ValueError, KeyError) as error:
        print(f"Release lookup unavailable: {error}")
        return None


def policy_html(markdown):
    """Render the deliberately small policy Markdown subset, escaping all text."""
    def inline(value):
        segments = re.split(r"(\[[^\]\n]+\]\(https://[^)\s]+\))", value)
        result = []
        for segment in segments:
            match = re.fullmatch(r"\[([^\]\n]+)\]\((https://[^)\s]+)\)", segment)
            if match:
                label, url = match.groups()
                result.append(f'<a href="{html.escape(url, quote=True)}">{html.escape(label)}</a>')
            else:
                result.append(html.escape(segment))
        return "".join(result)

    result = []
    for block in markdown.strip().split("\n\n"):
        if block.startswith("# "):
            result.append(f"<h1>{inline(block[2:])}</h1>")
        elif block.startswith("## "):
            result.append(f"<h2>{inline(block[3:])}</h2>")
        elif all(line.startswith("- ") for line in block.splitlines()):
            result.append("<ul>" + "".join(f"<li>{inline(line[2:])}</li>" for line in block.splitlines()) + "</ul>")
        else:
            result.append(f"<p>{inline(block)}</p>")
    return "\n".join(result)


def build(destination, release=None):
    copy = json.loads((SOURCE / "copy.json").read_text(encoding="utf-8"))
    template = (SOURCE / "index.html").read_text(encoding="utf-8")
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("style.css", "app.js"):
        shutil.copyfile(SOURCE / name, destination / name)
    (destination / "assets").mkdir(exist_ok=True)
    for name in ("logo.png",):
        shutil.copyfile(ROOT / "assets" / name, destination / "assets" / name)
    screenshot = SOURCE / "desktop-statistics.webp"
    if screenshot.is_file():
        shutil.copyfile(screenshot, destination / "assets" / screenshot.name)
    else:
        template = re.sub(r'<section class="wrap actual-product".*?</section>\s*', '', template, flags=re.S)
    builds = SOURCE / "desktop-builds.webp"
    if builds.is_file():
        shutil.copyfile(builds, destination / "assets" / builds.name)
    else:
        template = re.sub(r'<!-- builds-preview -->.*?<!-- /builds-preview -->', '', template, flags=re.S)
    for index, lang in enumerate(("en", "ru")):
        ru = lang == "ru"
        values = {key: pair[index] for key, pair in copy.items()}
        values.update(lang=lang, base="../" if ru else "./", path="ru/" if ru else "",
                      other="../" if ru else "./ru/", otherlang="en" if ru else "ru",
                      otherlabel="EN" if ru else "RU",
                      readme=f"https://github.com/{REPO}/blob/main/README{'.ru' if ru else ''}.md",
                      statsanchor="моя-статистика" if ru else "personal-statistics",
                      download=release["download"] if release else RELEASES,
                      release=(release["version"] if release else ("Последняя версия" if ru else "Latest release")))
        page = re.sub(r"\{\{(\w+)\}\}", lambda match: html.escape(values[match[1]], quote=True), template)
        folder = destination / "ru" if ru else destination
        folder.mkdir(exist_ok=True)
        (folder / "index.html").write_text(page, encoding="utf-8")
        values["privacyother"] = "../privacy.html" if ru else "./ru/privacy.html"
        policy = policy_html((ROOT / ("PRIVACY.ru.md" if ru else "PRIVACY.md")).read_text(encoding="utf-8"))
        privacy_template = (SOURCE / "privacy.html").read_text(encoding="utf-8")
        privacy_page = re.sub(r"\{\{(\w+)\}\}", lambda m: policy if m[1] == "policy" else html.escape(values[m[1]], quote=True), privacy_template)
        (folder / "privacy.html").write_text(privacy_page, encoding="utf-8")
    (destination / ".nojekyll").touch()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    build(args.output, None if args.offline else fetch_release())
