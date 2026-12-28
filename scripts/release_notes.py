"""Compose bilingual, human-authored GitHub Release notes from version sections."""
from __future__ import annotations

import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/awsyoo/dbd-tracker"
VERSION_PATTERN = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
VERSION_HEADING = re.compile(r"^##[ \t]+([0-9]+\.[0-9]+\.[0-9]+)[ \t]*$", re.MULTILINE)


def section(markdown: str, version: str, source: str) -> str:
    """Extract an exact version heading, preserving bullets and subsections."""
    headings = list(VERSION_HEADING.finditer(markdown))
    indices = [i for i, match in enumerate(headings) if match.group(1) == version]
    if len(indices) != 1:
        raise ValueError(f"{source}: expected exactly one ## {version} heading")
    index = indices[0]
    end = headings[index + 1].start() if index + 1 < len(headings) else len(markdown)
    content = markdown[headings[index].end():end].strip()
    if not re.search(r"^[-*][ \t]+\S", content, re.MULTILINE):
        raise ValueError(f"{source}: version {version} requires at least one descriptive bullet")
    return content


def render(version: str, english: str, russian: str) -> str:
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError("Expected a stable version in X.Y.Z format")
    en = section(english, version, "CHANGELOG.en.md")
    ru = section(russian, version, "CHANGELOG.md")
    return (
        f"## What's new in {version}\n\n{en}\n\n"
        "**Installation:** download the Windows x64 Setup executable below. Existing local history is preserved. "
        f"[Installation and migration]({REPO_URL}/blob/main/docs/windows-installer.md). "
        "The installer is unsigned; use only the official release.\n\n"
        "---\n\n"
        f"## Что нового в версии {version}\n\n{ru}\n\n"
        "**Установка:** скачайте установщик Windows x64 ниже. Существующая локальная история сохраняется. "
        f"[Установка и перенос данных]({REPO_URL}/blob/main/docs/user-guide.ru.md#первый-запуск). "
        "Установщик не подписан; скачивайте его только из официального релиза.\n\n"
        f"[Website](https://awsyoo.github.io/dbd-tracker/) · [Сайт](https://awsyoo.github.io/dbd-tracker/ru/) · "
        f"[Changelog / История изменений]({REPO_URL}/blob/main/CHANGELOG.md) · "
        f"[Community / Сообщество]({REPO_URL}/discussions)\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        notes = render(
            args.version,
            (ROOT / "CHANGELOG.en.md").read_text(encoding="utf-8"),
            (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"),
        )
    except ValueError as error:
        parser.error(str(error))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(notes, encoding="utf-8")
    else:
        print(notes, end="")


if __name__ == "__main__":
    main()
