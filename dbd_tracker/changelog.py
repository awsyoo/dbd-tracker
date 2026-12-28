"""Bundled, versioned release notes and local read state (no network)."""
from dataclasses import dataclass
from pathlib import Path
import os
import re
import tempfile

VERSION_RE = re.compile(r"\d{1,6}\.\d{1,6}\.\d{1,6}")
HEADING = re.compile(r"^## (\d{1,6}\.\d{1,6}\.\d{1,6})\s*$", re.M)
MAX_BYTES = 512 * 1024


def version_key(value):
    if not VERSION_RE.fullmatch(value):
        raise ValueError("Invalid version")
    return tuple(map(int, value.split(".")))


@dataclass(frozen=True)
class ReleaseNote:
    version: str
    language: str
    body: str


def parse_notes(text, language):
    headings = list(HEADING.finditer(text))
    result = {}
    for i, match in enumerate(headings):
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        body = text[match.end():end].strip()
        if body:
            result.setdefault(match[1], ReleaseNote(match[1], language, body))
    return result


def load_release_notes(root, version, language):
    result = {}
    for lang in ("en", "ru") if language == "ru" else ("ru", "en"):
        path = Path(root) / ("CHANGELOG.md" if lang == "ru" else "CHANGELOG.en.md")
        try:
            with path.open("rb") as file:
                raw = file.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                continue
            result.update(parse_notes(raw.decode("utf-8-sig"), lang))
        except (OSError, UnicodeError):
            continue
    return [result[v] for v in sorted(result, key=version_key, reverse=True)
            if version_key(v) <= version_key(version)]


class SeenRelease:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else None
        self.version = None
        if self.path is not None:
            try:
                with self.path.open("r", encoding="ascii") as file:
                    value = file.read(80).strip()
                version_key(value)
                self.version = value
            except (OSError, UnicodeError, ValueError):
                pass

    def unread(self, version):
        return self.version is None or version_key(version) > version_key(self.version)

    def mark_seen(self, version):
        if not self.unread(version):
            return
        self.version = version
        if self.path is None:
            return
        temp = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=self.path.parent,
                                             prefix=".changelog-", delete=False) as file:
                temp = Path(file.name)
                file.write(version + "\n")
            os.replace(temp, self.path)
        except OSError:
            pass
        finally:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass


def search_notes(notes, query):
    terms = query.casefold().split()
    return [note for note in notes if all(term in (note.version + " " + note.body).casefold() for term in terms)]
