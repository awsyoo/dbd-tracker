"""Explicit, local-only import of public Hens Classic images."""
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin
from io import BytesIO
from pathlib import PurePosixPath
import re
from dbd_tracker.map_catalog import SOURCE, match_map, MAPS

HOST = "hens333.com"
MAX_IMAGE = 25 * 1024 * 1024

def safe_url(value, prefix):
    url = urljoin(SOURCE, value)
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.netloc != HOST or
            not parts.path.startswith(prefix) or parts.query or parts.fragment or
            ".." in parts.path or "%" in parts.path):
        return None
    return url

class ClassicIndex(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.map_id = None
        self.images = {}
        self.ambiguous = set()
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            href = safe_url(attrs.get("href") or "", "/callouts/")
            name = PurePosixPath(urlsplit(href).path).name if href else ""
            match = match_map(name, fuzzy=False)
            self.map_id = match.id if match else None
        if tag != "img" or not self.map_id or attrs.get("data-style") != "classic":
            return
        url = safe_url(attrs.get("src") or "", "/_astro/")
        if not url:
            return
        name = PurePosixPath(urlsplit(url).path).name
        match = match_map(name.split(".", 1)[0], fuzzy=False)
        if not match or match.id != self.map_id or not re.fullmatch(r"[\w.-]+\.webp", name):
            return
        if self.map_id in self.images and self.images[self.map_id] != url:
            self.ambiguous.add(self.map_id)
        self.images[self.map_id] = url
    def handle_endtag(self, tag):
        if tag == "a":
            self.map_id = None

def parse_classic_index(html):
    parser = ClassicIndex()
    parser.feed(html)
    return {k:v for k,v in parser.images.items() if k not in parser.ambiguous}

def fetch(session, url, limit, content_types):
    # Do not follow redirects or bypass access restrictions.
    with session.get(url, timeout=(10, 25), stream=True, allow_redirects=False) as response:
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("Unexpected response from Hens")
        if response.headers.get("Content-Type", "").split(";")[0].lower() not in content_types:
            raise ValueError("Unexpected content type from Hens")
        data = bytearray()
        for chunk in response.iter_content(65536):
            data.extend(chunk)
            if len(data) > limit:
                raise ValueError("Download exceeds size limit")
        return bytes(data)

def download_missing(library, progress=lambda *_: None, stop=lambda: False):
    """Only called by an explicit user action. Returns (imported, failed)."""
    import requests
    missing = [m for m in MAPS if not library.available(m.id)]
    if not missing:
        return [], []
    added, failed = [], []
    with requests.Session() as session:
        session.headers["User-Agent"] = "DBD-Tracker/0.6 (local Classic map import)"
        urls = parse_classic_index(fetch(session, SOURCE, 3*1024*1024, {"text/html"}).decode("utf-8"))
        if not urls:
            raise ValueError("Classic map index not found; use manual import")
        for i, m in enumerate(missing):
            if stop():
                break
            progress(i+1, len(missing), m.en)
            try:
                if m.id not in urls:
                    raise ValueError("Classic map not found")
                data = fetch(session, urls[m.id], MAX_IMAGE, {"image/webp"})
                if not library.available(m.id):
                    library.import_bytes(m.id, data)
                    added.append(m.id)
            except (requests.RequestException, OSError, ValueError) as exc:
                failed.append((m.en, str(exc)))
                if isinstance(exc, requests.HTTPError) and exc.response is not None and exc.response.status_code in (401, 403, 429):
                    raise RuntimeError("Hens declined or limited downloads; use manual import later") from exc
    return added, failed
