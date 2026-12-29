"""Public Twitch Helix lookups and desktop OAuth. No stream playback or private scopes."""
import base64
import hashlib
import json
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlencode, urlsplit, parse_qs


AUTH = "https://id.twitch.tv/oauth2"
HELIX = "https://api.twitch.tv/helix"
REDIRECT = "http://localhost:3000"
DEFAULT_CLIENT_ID = ""  # Register a public Twitch application before distributing a default.
LOGIN = re.compile(r"[a-z0-9_]{1,25}\Z")
CLIENT = re.compile(r"[a-zA-Z0-9]{10,80}\Z")


# Common decorations from lobby nicknames and OCR, including empty brackets.
MARKER = r"(?:twitch(?:\s*\.\s*tv)?|ttv|tv)"
SEPARATOR = r"[\s_:.|/\\()\[\]{}<>-]+"
TWITCH_URL = re.compile(r"(?:https?://)?(?:www\.)?twitch\.tv/([a-z0-9_]+)/?\Z")


def _decorated_name(nickname):
    return re.sub(r"^[^\w]+|[^\w]+$", "", nickname.strip().casefold())


def _marked_login(name):
    """Separate an explicit advertisement from the candidate's actual login."""
    stripped = re.sub(rf"^{MARKER}{SEPARATOR}|{SEPARATOR}{MARKER}$", "", name).strip()
    if stripped != name:return stripped.strip(" .:|/\\()[]{}<>-")
    stripped = re.sub(r"(?<=\w)(?:ttv|twitch|tv)$", "", name)
    if stripped == name and name.startswith("ttv") and len(name)>4:
        stripped=name[3:]
    return stripped if stripped != name else None


def candidates(nickname):
    """Only exact, plausible login alternatives; never guess unrelated channels."""
    raw=nickname.strip().casefold()
    name=_decorated_name(nickname)
    explicit=TWITCH_URL.fullmatch(name)
    if explicit:
        return (explicit[1],) if LOGIN.fullmatch(explicit[1]) else ()
    stripped=_marked_login(name)
    # If a marker is present, don't manufacture marker-containing logins
    # from spaces or punctuation. Preserve a genuinely valid full login.
    if stripped is not None:
        variants=[stripped]
        if LOGIN.fullmatch(name) and name!=stripped:variants.append(name)
    else:variants=[raw,name]
    result=[]
    for value in variants:
        for login in (value,re.sub(r"[\s.-]+","_",value),re.sub(r"[\s.-]+","",value)):
            if LOGIN.fullmatch(login) and login not in result:result.append(login)
    return tuple(result[:8])


def advertises(nickname):
    name=_decorated_name(nickname)
    return bool(TWITCH_URL.fullmatch(name) or
                re.search(rf"^{MARKER}{SEPARATOR}|{SEPARATOR}{MARKER}$|(?:ttv|twitch)$|^ttv",name))


def unverified_advertisement(nickname,state):
    """An explicit Twitch hint is not proof of channel ownership or a live stream."""
    return state in {"unsupported","no_channel","unknown","ambiguous","error","channel_unknown"} and advertises(nickname)


class AuthRequired(Exception):
    pass


class TwitchError(Exception):
    def __init__(self, message, retry=15):
        super().__init__(message)
        self.retry = retry


class WindowsVault:
    """Store tokens in Windows Credential Manager, not a JSON config or Git."""
    def __init__(self, client_id):
        self.account = client_id

    def _backend(self):
        from keyring.backends.Windows import WinVaultKeyring
        return WinVaultKeyring()

    def load(self):
        raw = self._backend().get_password("DBD Tracker Twitch", self.account)
        return json.loads(raw) if raw else None

    def save(self, value):
        self._backend().set_password("DBD Tracker Twitch", self.account, json.dumps(value))

    def clear(self):
        from keyring.errors import PasswordDeleteError
        try:
            self._backend().delete_password("DBD Tracker Twitch", self.account)
        except PasswordDeleteError:
            pass


class TwitchClient:
    def __init__(self, client_id, vault=None, session=None):
        if not CLIENT.fullmatch(client_id):
            raise AuthRequired("Twitch Client ID is required")
        self.client_id = client_id
        self.vault = vault or WindowsVault(client_id)
        if session is None:
            import requests
            session = requests.Session()
        self.http = session
        self.tokens = None
        self.validated_at = 0
        self.lock = threading.RLock()

    def _save(self, data):
        if not data.get("access_token") or not data.get("refresh_token"):
            raise TwitchError("Twitch returned incomplete credentials")
        self.vault.save(data)
        self.tokens = data
        self.validated_at = 0

    def authorize(self, open_browser, cancel):
        """PKCE + loopback callback with random state; no static secret or scopes."""
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        state = secrets.token_urlsafe(32)
        result = {}

        class Callback(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                parsed = urlsplit(self.path)
                query = parse_qs(parsed.query)
                if parsed.path != "/" or query.get("state") != [state]:
                    self.send_error(400)
                    return
                result.update({k: v[0] for k, v in query.items()})
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"Return to DBD Tracker. You can close this tab.")

        try:
            server = HTTPServer(("127.0.0.1", 3000), Callback)
        except OSError:
            raise TwitchError("Local port 3000 is busy. Close the other app and try again.") from None
        with server:
            server.timeout = .25
            open_browser(AUTH + "/authorize?" + urlencode({
                "client_id": self.client_id, "redirect_uri": REDIRECT,
                "response_type": "code", "scope": "", "state": state,
                "code_challenge": challenge, "code_challenge_method": "S256",
            }))
            deadline = time.monotonic() + 180
            while not result and not cancel.is_set() and time.monotonic() < deadline:
                server.handle_request()
        if cancel.is_set() or not result.get("code"):
            raise AuthRequired("Twitch authorization cancelled or expired")
        response = self.http.post(AUTH + "/token", data={
            "client_id": self.client_id, "grant_type": "authorization_code",
            "code": result["code"], "redirect_uri": REDIRECT, "code_verifier": verifier,
        }, timeout=8)
        if response.status_code != 200:
            raise AuthRequired("Twitch rejected the authorization")
        with self.lock:
            if not cancel.is_set():
                self._save(response.json())

    def disconnect(self):
        with self.lock:
            self.vault.clear()
            self.tokens = None
            self.validated_at = 0

    def _refresh(self):
        response = self.http.post(AUTH + "/token", data={
            "client_id": self.client_id, "grant_type": "refresh_token",
            "refresh_token": self.tokens["refresh_token"],
        }, timeout=8)
        if response.status_code in (400, 401):
            self.disconnect()
            raise AuthRequired("Reconnect Twitch")
        if response.status_code != 200:
            raise TwitchError("Twitch token refresh unavailable")
        self._save(response.json())

    def _token(self):
        if self.tokens is None:
            self.tokens = self.vault.load()
        if not self.tokens:
            raise AuthRequired("Connect Twitch first")
        if not self.validated_at or time.monotonic() - self.validated_at >= 3600:
            response = self.http.get(AUTH + "/validate", headers={
                "Authorization": "OAuth " + self.tokens["access_token"]}, timeout=5)
            if response.status_code == 401:
                self._refresh()
            elif response.status_code != 200:
                raise TwitchError("Twitch validation unavailable")
            elif response.json().get("client_id") != self.client_id:
                self.disconnect()
                raise AuthRequired("Reconnect Twitch")
            self.validated_at = time.monotonic()
        return self.tokens["access_token"]

    def get(self, endpoint, params):
        with self.lock:
            for attempt in range(2):
                response = self.http.get(HELIX + "/" + endpoint, params=params, headers={
                    "Client-Id": self.client_id, "Authorization": "Bearer " + self._token(),
                }, timeout=5)
                if response.status_code == 401 and attempt == 0:
                    self._refresh()
                    continue
                if response.status_code == 401:
                    self.disconnect()
                    raise AuthRequired("Reconnect Twitch")
                if response.status_code == 429:
                    try:
                        delay = max(2, float(response.headers.get("Ratelimit-Reset", 0)) - time.time())
                    except ValueError:
                        delay = 60
                    raise TwitchError("Twitch rate limit", min(300, delay))
                if response.status_code != 200:
                    raise TwitchError("Twitch API unavailable")
                return response.json()["data"]
        raise AuthRequired("Reconnect Twitch")


class Resolver:
    """Session-only cache. All active channels are refreshed in one request."""
    def __init__(self, client):
        self.client = client
        self.accounts = {}
        self.streams = {}
        self.rate_until = 0
        self.diagnostics = {}

    def forget(self,nicknames):
        for name in nicknames:
            for login in candidates(name):
                entry=self.accounts.pop(login,None)
                if entry and entry[1]:self.streams.pop(entry[1]["id"],None)

    def check(self, nicknames, now):
        self.diagnostics = {}
        if now < self.rate_until:
            raise TwitchError("Twitch retry pending", self.rate_until - now)
        variants = {name: candidates(name) for name in nicknames}
        requested = sorted({v for values in variants.values() for v in values
                            if v not in self.accounts or now - self.accounts[v][0] > 300})
        try:
            for offset in range(0, len(requested), 100):
                batch = requested[offset:offset+100]
                data = self.client.get("users", [("login", v) for v in batch])
                users = {u["login"].casefold(): u for u in data}
                for v in batch:
                    self.accounts[v] = (now, users.get(v))
            matched = {}
            for name, values in variants.items():
                users = {self.accounts[v][1]["id"]: self.accounts[v][1] for v in values
                         if self.accounts.get(v, (0, None))[1]}
                matched[name] = users
            ids = sorted({uid for users in matched.values() for uid in users
                          if uid not in self.streams or now - self.streams[uid][0] >= 10})
            for offset in range(0, len(ids), 100):
                batch = ids[offset:offset+100]
                data = self.client.get("streams", [("user_id", v) for v in batch] + [("first", 100)])
                live = {u["user_id"]: u for u in data}
                for uid in batch:
                    self.streams[uid] = (now, live.get(uid))
            output = {}
            for name, users in matched.items():
                if len(users) > 1:
                    output[name] = ("ambiguous", "")
                elif users:
                    uid, user = next(iter(users.items()))
                    stream = self.streams.get(uid, (0, None))[1]
                    if stream:
                        kind = "live_dbd" if stream.get("game_name", "").casefold() == "dead by daylight" else "live"
                    else:
                        kind = "offline"
                    output[name] = (kind, user["login"])
            self.diagnostics={name:output.get(name,("no_channel","")) for name in nicknames}
            # Bound cache, keep active values and recent entries only.
            self.accounts = {k: v for k, v in self.accounts.items() if now-v[0] <= 300}
            self.streams = {k: v for k, v in self.streams.items() if now-v[0] <= 60}
            return output
        except TwitchError as exc:
            self.rate_until = now + exc.retry
            raise
