#!/usr/bin/env python3
"""
Beatport Helper for Mp3tag (Ubuntu / Wine)
==================================

A small local web service that lets Mp3tag tag sources read Beatport data
through Beatport's official catalog API (api.beatport.com/v4) instead of
scraping the beatport.com website (which is behind Cloudflare and answers
Mp3tag with 403).

* Python 3.12 standard library; libsecret-tools for credential storage.
* Your Beatport password and the API token live in the Linux Secret Service.
* Listens on 127.0.0.1 only (default port 9787), so nothing is exposed to
  your network.

Commands
--------
    beatport_helper.py login              sign in once, store credentials in Secret Service
    beatport_helper.py login --token      import an authorized catalog API token
    beatport_helper.py serve              run the local service (systemd socket activation does this)
    beatport_helper.py status             show login / token / service state
    beatport_helper.py test "query"       quick end-to-end search from the terminal
    beatport_helper.py logout             remove credentials and token from Secret Service

Endpoints used by the Mp3tag scripts
------------------------------------
    GET /search/releases?q=...      release search (list for the Mp3tag dialog)
    GET /search/tracks?q=...        track search
    GET /release/<id>               full release with all tracks
    GET /track/<id>                 one track plus its release info
    GET /lookup?url=<beatport url>  release or track by beatport.com URL
    GET /health                     liveness check
"""
from __future__ import annotations

import argparse
import getpass
import http.cookiejar
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import threading
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import warnings
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from bandcamp_helper import BandcampClient, BandcampError
from public_music import MusicError
from soundcloud_helper import SoundCloudClient
from traxsource_helper import (TraxsourceClient, TraxsourceAccessError, MAX_BROWSER_REQUEST,
                               browser_token_matches, import_browser_page)

VERSION = "1.2.0-ubuntu.6"

API_BASE = "https://api.beatport.com/v4"
SITE = "https://www.beatport.com"
DEFAULT_PORT = 9787
USER_AGENT = f"Mp3tagBeatportHelper/{VERSION} (Linux; personal tagging)"
HTTP_TIMEOUT = 30

KEYCHAIN_SERVICE = "Beatport Helper for Mp3tag"
KEYCHAIN_TOKEN_SERVICE = "Beatport Helper for Mp3tag (token)"

# Fixed per-user paths, shared by the CLI and systemd user service.
APP_DIR = os.path.expanduser("~/.config/beatport-helper")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
INSTALL_PATH = os.path.join(APP_DIR, "installation.json")
SECRET_TOOL = "/usr/bin/secret-tool"

SEARCH_PER_PAGE = 50
VA_THRESHOLD = 6          # more than this many release artists => "VA" (same rule as stevehero v6)
CACHE_TTL = 3600          # seconds

# --------------------------------------------------------------------------
# Small utilities
# --------------------------------------------------------------------------


def log(msg: str) -> None:
    sys.stderr.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    sys.stderr.flush()


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    os.makedirs(APP_DIR, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".config-", dir=APP_DIR)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2)
        os.replace(tmp, CONFIG_PATH)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def configured_port() -> int:
    try:
        with open(INSTALL_PATH, encoding="utf-8") as fh:
            return int(json.load(fh).get("port", DEFAULT_PORT))
    except (OSError, ValueError, TypeError):
        return DEFAULT_PORT


_SSL_CTX = None


def ssl_context() -> ssl.SSLContext:
    global _SSL_CTX
    if _SSL_CTX is None:
        _SSL_CTX = ssl.create_default_context()  # Ubuntu system trust store
    return _SSL_CTX


def urlopen(req, timeout=HTTP_TIMEOUT):
    return urllib.request.urlopen(req, timeout=timeout, context=ssl_context())


# --------------------------------------------------------------------------
# Linux Secret Service (libsecret-tools / GNOME Keyring)
# --------------------------------------------------------------------------


class SecretStore:
    """Store secrets through libsecret. Passwords and tokens go via stdin,
    never in argv, environment, or a plaintext credential file."""

    @staticmethod
    def _run(args: list[str], secret: str | None = None):
        try:
            return subprocess.run([SECRET_TOOL, *args], input=secret,
                                  capture_output=True, text=True, timeout=60,
                                  check=False)
        except FileNotFoundError as e:
            raise BeatportError("secret-tool not found; install libsecret-tools") from e
        except subprocess.TimeoutExpired as e:
            raise BeatportError("Secret Service timed out; unlock your desktop keyring") from e

    @staticmethod
    def _attrs(service: str, account: str) -> list[str]:
        return ["application", "beatport-helper", "service", service,
                "account", account]

    def get(self, service: str, account: str) -> str | None:
        result = self._run(["lookup", *self._attrs(service, account)])
        if result.returncode == 0:
            return result.stdout.rstrip("\n")
        if result.returncode == 1 and not result.stderr.strip():
            return None
        raise BeatportError("Secret Service lookup failed: " + result.stderr.strip())

    def set(self, service: str, account: str, secret: str) -> None:
        result = self._run(["store", "--label=" + service,
                            *self._attrs(service, account)], secret)
        if result.returncode:
            raise BeatportError("Secret Service write failed: " + result.stderr.strip())

    def delete(self, service: str, account: str) -> None:
        result = self._run(["clear", *self._attrs(service, account)])
        if result.returncode and not (result.returncode == 1 and not result.stderr.strip()):
            raise BeatportError("Secret Service clear failed: " + result.stderr.strip())


# --------------------------------------------------------------------------
# Beatport API client
# --------------------------------------------------------------------------


class BeatportError(Exception):
    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status


def normalized_token(data: dict) -> dict:
    """Validate OAuth fields without ever including their values in errors."""
    if not isinstance(data, dict):
        raise BeatportError("Token must be an OAuth JSON object")
    access = data.get("access_token")
    refresh = data.get("refresh_token", "") or ""
    # RFC 6750 bearer token characters; reject whitespace/header injection.
    if not isinstance(access, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", access):
        raise BeatportError("Missing or invalid access_token")
    if not isinstance(refresh, str) or any(c.isspace() or ord(c) < 32 for c in refresh):
        raise BeatportError("Invalid refresh_token")
    if str(data.get("token_type", "Bearer")).casefold() != "bearer":
        raise BeatportError("Only Bearer tokens are supported")
    try:
        expires = int(data.get("expires_in", 600))
        if not 1 <= expires <= 31536000:
            raise ValueError
    except (ValueError, TypeError, OverflowError) as e:
        raise BeatportError("Invalid expires_in (expected positive seconds)") from e
    return {"access_token": access, "refresh_token": refresh,
            "expires_at": time.time() + expires}


def login_error_message(error: urllib.error.HTTPError) -> str:
    """Classify only known rejection reasons; never print raw bodies/headers."""
    prefix = f"Beatport login failed (HTTP {error.code}) at /auth/login/"
    if error.code == 403:
        try:
            body = error.read(8192).decode("utf-8", "replace").casefold()
        except OSError:
            body = ""
        if (error.headers or {}).get("cf-mitigated", "").casefold() == "challenge" or "cf-chl-" in body:
            return prefix + ": web security challenge; sign in normally in your browser"
        if "incorrect username or password" in body or "invalid credentials" in body:
            return prefix + ": server rejected credentials (not necessarily a wrong password)"
        return prefix + ": access refused; check browser sign-in and API permissions"
    if error.code == 429:
        return prefix + ": rate limited; try again later"
    return prefix


def hidden_input(prompt: str) -> str:
    # getpass may otherwise echo a secret when there is no controlling terminal.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt)
        except getpass.GetPassWarning as e:
            raise BeatportError("A terminal with hidden input is required") from e


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802
        return None


class _SameOriginRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old = urllib.parse.urlsplit(req.full_url)
        new = urllib.parse.urlsplit(newurl)
        if (old.scheme, old.netloc) != (new.scheme, new.netloc):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def authenticated_urlopen(req, timeout=HTTP_TIMEOUT):
    opener = urllib.request.build_opener(_SameOriginRedirect(),
                                        urllib.request.HTTPSHandler(context=ssl_context()))
    return opener.open(req, timeout=timeout)


class BeatportClient:
    """Beatport API v4 client using the same login flow as Beatport's web
    player: username/password -> session -> OAuth authorization code ->
    access/refresh token. Tokens are kept in Secret Service."""

    def __init__(self, keychain: SecretStore | None = None, api_base: str = API_BASE):
        self.kc = keychain or SecretStore()
        self.api_base = api_base.rstrip("/")
        self.cfg = load_config()
        self._token: dict | None = None
        self._lock = threading.Lock()

    # ---- credentials -----------------------------------------------------

    @property
    def username(self) -> str | None:
        return self.cfg.get("username")

    def store_credentials(self, username: str, password: str) -> None:
        self.kc.set(KEYCHAIN_SERVICE, username, password)
        self.cfg["username"] = username
        self.cfg["auth_mode"] = "password"
        save_config(self.cfg)

    def forget(self) -> None:
        if self.username:
            self.kc.delete(KEYCHAIN_SERVICE, self.username)
            self.kc.delete(KEYCHAIN_TOKEN_SERVICE, self.username)
        self.cfg.pop("username", None)
        self.cfg.pop("auth_mode", None)
        self.cfg.pop("client_id", None)
        save_config(self.cfg)
        self._token = None

    def _password(self) -> str:
        if not self.username:
            raise BeatportError("Not logged in. Run: beatport_helper.py login")
        pw = self.kc.get(KEYCHAIN_SERVICE, self.username)
        if not pw:
            raise BeatportError("No password in Secret Service. Run: beatport_helper.py login")
        return pw

    # ---- token handling ----------------------------------------------------

    def _load_token(self) -> dict | None:
        if self._token is None and self.username:
            raw = self.kc.get(KEYCHAIN_TOKEN_SERVICE, self.username)
            if raw:
                try:
                    value = json.loads(raw)
                    self._token = value if isinstance(value, dict) else None
                except ValueError:
                    self._token = None
        return self._token

    def _save_token(self, data: dict) -> dict:
        tok = normalized_token(data)
        if self.username:
            self.kc.set(KEYCHAIN_TOKEN_SERVICE, self.username, json.dumps(tok))
        self._token = tok
        return tok

    def import_token(self, username: str, data: dict, client_id: str | None = None) -> None:
        """Use a user-authorized API token; validate catalog access before storing.

        A token from the API docs uses that OAuth client's ID for refresh; a
        separately approved client can be supplied explicitly. Never fall back
        to the password flow after a token-only login.
        """
        tok = normalized_token(data)
        if not username:
            raise BeatportError("A local account label is required")
        result = self._catalog_get("/catalog/search", tok["access_token"],
                                   q="house", type="tracks", per_page=1)
        # The catalog endpoint has returned both a typed list and a results list.
        items = result.get("tracks", result.get("results")) if isinstance(result, dict) else result
        if not isinstance(items, list):
            raise BeatportError("Token validation returned an unexpected catalog response")
        old_user = self.username
        # Save the new token only after authorization is confirmed; config never
        # contains passwords, access tokens or refresh tokens.
        self.kc.set(KEYCHAIN_TOKEN_SERVICE, username, json.dumps(tok))
        cfg = dict(self.cfg, username=username, auth_mode="token")
        cfg.pop("client_id", None)
        if client_id:
            cfg["client_id"] = client_id
        save_config(cfg)
        self.cfg = cfg
        self._token = tok
        self.kc.delete(KEYCHAIN_SERVICE, username)
        if old_user and old_user != username:
            self.kc.delete(KEYCHAIN_SERVICE, old_user)
            self.kc.delete(KEYCHAIN_TOKEN_SERVICE, old_user)

    def _client_id(self) -> str:
        cid = self.cfg.get("client_id")
        if cid:
            return cid
        cid = self._scrape_client_id()
        self.cfg["client_id"] = cid
        save_config(self.cfg)
        return cid

    def _scrape_client_id(self) -> str:
        """The public client id of Beatport's own API docs page."""
        html = self._raw_get(self.api_base + "/docs/")
        for src in re.findall(r"src=.([^\"'>]*\.js)", html):
            url = src if src.startswith("http") else "https://api.beatport.com" + src
            try:
                js = self._raw_get(url)
            except BeatportError:
                continue
            m = re.search(r"API_CLIENT_ID:\s*['\"]([^'\"]+)['\"]", js)
            if m:
                return m.group(1)
        raise BeatportError("Could not find Beatport API client id on the docs page")

    def _raw_get(self, url: str) -> str:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urlopen(req) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise BeatportError(f"HTTP {e.code} for {url}", e.code) from e
        except urllib.error.URLError as e:
            raise BeatportError(f"Network error for {url}: {e.reason}") from e

    def login(self, username: str | None = None, password: str | None = None,
              persist: bool = True) -> dict:
        """Full login; explicit credentials can be validated before storage."""
        username = username or self.username
        password = self._password() if password is None else password
        # A prior token-only login may have used a different OAuth client.
        # Do not send the password flow to that client or change saved config on failure.
        cid = self._scrape_client_id() if self.cfg.get("auth_mode") == "token" else self._client_id()
        redirect_uri = self.api_base + "/auth/o/post-message/"
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar), _NoRedirect(),
            urllib.request.HTTPSHandler(context=ssl_context()))
        hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}

        # 1) session login
        body = json.dumps({"username": username, "password": password}).encode()
        req = urllib.request.Request(
            self.api_base + "/auth/login/", data=body, method="POST",
            headers=dict(hdrs, **{"Content-Type": "application/json"}))
        try:
            with opener.open(req, timeout=HTTP_TIMEOUT) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise BeatportError(login_error_message(e), e.code) from e
        except urllib.error.URLError as e:
            raise BeatportError(f"Network error during login: {e.reason}") from e
        except ValueError as e:
            raise BeatportError("Beatport login returned invalid JSON") from e
        if not isinstance(data, dict) or "username" not in data:
            raise BeatportError("Beatport login failed: unexpected response")

        # 2) authorization code (comes back in the Location header of a redirect)
        q = urllib.parse.urlencode({"response_type": "code", "client_id": cid,
                                    "redirect_uri": redirect_uri})
        req = urllib.request.Request(self.api_base + "/auth/o/authorize/?" + q, headers=hdrs)
        location = None
        try:
            with opener.open(req, timeout=HTTP_TIMEOUT) as r:
                location = r.headers.get("Location")
        except urllib.error.HTTPError as e:
            location = e.headers.get("Location")
            if not location:
                raise BeatportError(f"Authorization step failed (HTTP {e.code})", e.code) from e
        if not location:
            raise BeatportError("Authorization step returned no redirect")
        code = urllib.parse.parse_qs(urllib.parse.urlparse(location).query).get("code")
        if not code:
            raise BeatportError("No authorization code in redirect")

        # 3) exchange code for token
        form = urllib.parse.urlencode({"code": code[0], "grant_type": "authorization_code",
                                       "redirect_uri": redirect_uri, "client_id": cid}).encode()
        req = urllib.request.Request(self.api_base + "/auth/o/token/", data=form,
                                     method="POST", headers=dict(hdrs, **{
                                         "Content-Type": "application/x-www-form-urlencoded"}))
        try:
            with opener.open(req, timeout=HTTP_TIMEOUT) as r:
                tok = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise BeatportError(f"Token exchange failed (HTTP {e.code})", e.code) from e
        except ValueError as e:
            raise BeatportError("Token exchange returned invalid JSON") from e
        normalized_token(tok)  # validate before updating any stored credentials
        self.cfg["client_id"] = cid
        log("Logged in to Beatport API")
        return self._save_token(tok) if persist else tok

    def _refresh(self, tok: dict) -> dict | None:
        if not tok.get("refresh_token"):
            return None
        try:
            cid = self._client_id()
            form = urllib.parse.urlencode({"grant_type": "refresh_token",
                                           "refresh_token": tok["refresh_token"],
                                           "client_id": cid}).encode()
            req = urllib.request.Request(
                self.api_base + "/auth/o/token/", data=form, method="POST",
                headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                         "Content-Type": "application/x-www-form-urlencoded"})
            with authenticated_urlopen(req) as r:
                data = json.loads(r.read().decode("utf-8"))
            if not isinstance(data, dict) or not data.get("access_token"):
                return None
            # Some OAuth providers do not rotate the refresh token on every refresh.
            if "refresh_token" not in data:
                data["refresh_token"] = tok["refresh_token"]
            new = self._save_token(data)
            log("Refreshed Beatport token")
            return new
        except urllib.error.HTTPError as e:
            log(f"Token refresh refused (HTTP {e.code})")
            return None
        except (BeatportError, ValueError, OSError):
            # Do not log OAuth response bodies or exception text containing secrets.
            log("Token refresh failed")
            return None

    def access_token(self, force_new: bool = False) -> str:
        with self._lock:
            tok = self._load_token()
            if not force_new and tok and tok.get("expires_at", 0) - 30 > time.time():
                return tok["access_token"]
            if tok:
                new = self._refresh(tok)
                if new:
                    return new["access_token"]
            if self.cfg.get("auth_mode") == "token":
                raise BeatportError("API token expired or could not be refreshed. "
                                    "Run beatport_helper.py login --token, then restart the service.", 401)
            return self.login()["access_token"]

    # ---- API calls -----------------------------------------------------------

    def _catalog_get(self, path: str, token: str, **params) -> dict | list:
        url = self.api_base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={
            "Authorization": "Bearer " + token,
            "User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with authenticated_urlopen(req) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise BeatportError(f"Beatport API HTTP {e.code} for {path}", e.code) from e
        except urllib.error.URLError as e:
            raise BeatportError(f"Network error for {path}: {e.reason}") from e
        except (ValueError, UnicodeError) as e:
            raise BeatportError(f"Beatport API returned invalid JSON for {path}") from e

    def get(self, path: str, **params) -> dict | list:
        for attempt in (1, 2):
            token = self.access_token(force_new=(attempt == 2))
            try:
                return self._catalog_get(path, token, **params)
            except BeatportError as e:
                if e.status == 401 and attempt == 1:
                    log("API answered 401, getting a new token")
                    continue
                raise
        raise BeatportError("unreachable")


# --------------------------------------------------------------------------
# Normalising Beatport JSON into flat records for Mp3tag
# --------------------------------------------------------------------------

# Camelot wheel: (pitch class, is_minor) -> camelot number
_PITCH = {"C": 0, "B#": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "FB": 4,
          "F": 5, "E#": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9,
          "A#": 10, "BB": 10, "B": 11, "CB": 11}
_CAMELOT_MAJOR = {0: 8, 7: 9, 2: 10, 9: 11, 4: 12, 11: 1, 6: 2, 1: 3, 8: 4, 3: 5, 10: 6, 5: 7}
_CAMELOT_MINOR = {9: 8, 4: 9, 11: 10, 6: 11, 1: 12, 8: 1, 3: 2, 10: 3, 5: 4, 0: 5, 7: 6, 2: 7}


def _clean(s) -> str:
    if s is None:
        return ""
    s = str(s).replace("\r", " ").replace("\n", " ").replace("\t", " ")
    return re.sub(r"\s{2,}", " ", s).strip()


def _names(people) -> list:
    return [_clean(p.get("name")) for p in (people or []) if isinstance(p, dict) and p.get("name")]


def _join_names(people) -> str:
    names = _names(people)
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " & " + names[-1]


_FEAT_IN_TITLE = re.compile(
    r"\s*[\(\[]\s*(?:feat\.?|ft\.?|featuring)\s+([^\)\]]+)[\)\]]"
    r"|\s+(?:feat\.?|ft\.?|featuring)\s+(.+)$", re.I)


def split_feat(title: str):
    """'Lights (feat. A & B)' -> ('Lights', ['A', 'B'])"""
    m = _FEAT_IN_TITLE.search(title or "")
    if not m:
        return title, []
    who = m.group(1) or m.group(2) or ""
    names = [n.strip() for n in re.split(r"\s*(?:,|&|\band\b)\s*", who, flags=re.I) if n.strip()]
    rest = (title[:m.start()] + title[m.end():]).strip()
    return re.sub(r"\s{2,}", " ", rest), names


def strip_label_from_catalog(catalog: str, label: str) -> str:
    """'PERLON037' / 'Perlon 037' / 'Perlon037' with label 'Perlon' -> '037'.
    Compares letters and digits only, ignoring case. Returns the catalog
    unchanged when it does not start with the label name (or nothing is left)."""
    if not catalog or not label:
        return catalog
    lab = re.sub(r"[\W_]+", "", label, flags=re.UNICODE).lower()
    if not lab:
        return catalog
    i = j = 0          # i: index in catalog, j: matched label chars
    while i < len(catalog) and j < len(lab):
        ch = catalog[i]
        if re.match(r"[\W_]", ch, re.UNICODE):
            i += 1
            continue
        if ch.lower() != lab[j]:
            return catalog
        i += 1
        j += 1
    if j < len(lab):
        return catalog
    rest = re.sub(r"^[\s\-_.:/#]+", "", catalog[i:])
    return rest or catalog


def _date(obj: dict) -> str:
    for k in ("new_release_date", "publish_date", "release_date", "encoded_date"):
        v = obj.get(k)
        if v:
            return str(v)[:10]
    return ""


def _sized(dynamic_uri: str, size: int) -> str:
    if not dynamic_uri:
        return ""
    return dynamic_uri.replace("{w}", str(size)).replace("{h}", str(size)).replace(
        "{x}", str(size)).replace("{y}", str(size))


def _image(obj: dict) -> dict:
    img = obj.get("image") or obj.get("release_image") or {}
    if isinstance(img, str):
        img = {"uri": img}
    uri = img.get("uri") or obj.get("release_image_uri") or obj.get("image_uri") or ""
    dyn = img.get("dynamic_uri") or obj.get("release_image_dynamic_uri") or ""
    return {
        "cover_url": uri,
        "cover_1400": _sized(dyn, 1400) or uri,
        "cover_thumb": _sized(dyn, 200) or uri,
    }


def key_fields(key) -> dict:
    out = {"key_camelot": "", "key_camelot_padded": "", "key_musical": "",
           "key_musical_short": "", "key_open": ""}
    if not isinstance(key, dict):
        return out
    name = _clean(key.get("name"))
    num = key.get("camelot_number")
    letter = key.get("camelot_letter")
    m = re.match(r"^\s*([A-Ga-g])\s*([#♯b♭]?)\s*(maj|min|major|minor)?", name, re.I)
    minor = None
    if m:
        root = m.group(1).upper() + {"♯": "#", "♭": "b"}.get(m.group(2), m.group(2))
        minor = bool(m.group(3)) and m.group(3).lower().startswith("min")
        pc = _PITCH.get(root.upper())
        if (not num or not letter) and pc is not None:
            num = (_CAMELOT_MINOR if minor else _CAMELOT_MAJOR)[pc]
            letter = "A" if minor else "B"
        out["key_musical"] = name.replace("♯", "#").replace("♭", "b")
        out["key_musical_short"] = root + ("m" if minor else "")
    if num and letter:
        num = int(num)
        letter = str(letter).upper()
        out["key_camelot"] = f"{num}{letter}"
        out["key_camelot_padded"] = f"{num:02d}{letter}"
        out["key_open"] = f"{((num - 8) % 12) + 1}{'m' if letter == 'A' else 'd'}"
    return out


def _length(t: dict) -> tuple[str, int]:
    ms = t.get("length_ms") or 0
    if ms:
        secs = int(round(int(ms) / 1000))
        return f"{secs // 60}:{secs % 60:02d}", int(ms)
    s = _clean(t.get("length"))
    m = re.match(r"^(\d+):(\d{1,2})(?::(\d{1,2}))?$", s)
    if m:
        if m.group(3):
            secs = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        else:
            secs = int(m.group(1)) * 60 + int(m.group(2))
        return f"{secs // 60}:{secs % 60:02d}", secs * 1000
    return s, 0


def _url(kind: str, obj: dict) -> str:
    if obj.get("id") is None:
        return ""
    return f"{SITE}/{kind}/{obj.get('slug') or '-'}/{obj['id']}"


def flat_release(r: dict, tracks: list[dict] | None = None) -> dict:
    artists = r.get("artists") or []
    label = r.get("label") or {}
    rtype = r.get("type")
    genres = []
    for t in tracks or []:
        g = t.get("genre_full") or ""
        if g and g not in genres:
            genres.append(g)
    if not genres:
        for g in (r.get("genre") if isinstance(r.get("genre"), list) else []):
            n = _clean(g.get("name") or g.get("genre_name"))
            if n and n not in genres:
                genres.append(n)
    count = r.get("track_count") or (len(tracks) if tracks else 0) or 0
    date = _date(r)
    remixers = _join_names(r.get("remixers"))
    out = {
        "id": str(r.get("id", "")),
        "name": _clean(r.get("name") or r.get("release_name")),
        "artists": _join_names(artists),
        "artists_comma": ", ".join(_names(artists)),
        "artist_count": len(artists),
        "is_va": "1" if len(artists) > VA_THRESHOLD else "0",
        "remixers": remixers,
        "remixers_comma": ", ".join(_names(r.get("remixers"))),
        "label": _clean(label.get("name") or label.get("label_name")),
        "label_id": str(label.get("id") or label.get("label_id") or ""),
        "label_url": _url("label", {"id": label.get("id") or label.get("label_id"),
                                     "slug": label.get("slug")}) if label else "",
        "catalog": _clean(r.get("catalog_number")),
        "catalog_nolabel": strip_label_from_catalog(_clean(r.get("catalog_number")),
                                                    _clean(label.get("name") or label.get("label_name"))),
        "upc": _clean(r.get("upc")),
        "date": date,
        "year": date[:4],
        "date_mmdd": date[5:7] + date[8:10] if len(date) == 10 else "",
        "date_ddmm": date[8:10] + date[5:7] if len(date) == 10 else "",
        "date_dmy": f"{date[8:10]}-{date[5:7]}-{date[:4]}" if len(date) == 10 else "",
        "type": _clean(rtype.get("name") if isinstance(rtype, dict) else rtype),
        "exclusive": "yes" if r.get("exclusive") else "no",
        "exclusive_icon": "✅" if r.get("exclusive") else "❎",
        "track_count": str(count),
        "track_count_padded": f"{int(count):02d}" if str(count).isdigit() else str(count),
        "genres": " ● ".join(genres),
        "url": _url("release", r),
    }
    out.update(_image(r))
    return out


def flat_track(t: dict, position: int | None = None, total: int | None = None) -> dict:
    name = _clean(t.get("name") or t.get("track_name"))
    mix = _clean(t.get("mix_name"))
    mix_inner = re.sub(r"^\(+(.*?)\)+$", r"\1", mix)
    title_full = f"{name} ({mix_inner})" if mix_inner else name
    title_no_orig = name if mix_inner.lower() == "original mix" or not mix_inner else title_full
    # "Artist A, Artist B" style: featured artists move from the title into ARTIST
    name_nofeat, feat_names = split_feat(name)
    title_nofeat_full = f"{name_nofeat} ({mix_inner})" if mix_inner else name_nofeat
    title_nofeat_no_orig = (name_nofeat if mix_inner.lower() == "original mix" or not mix_inner
                            else title_nofeat_full)
    all_artists = _names(t.get("artists"))
    for n in feat_names:
        if n.lower() not in (a.lower() for a in all_artists):
            all_artists.append(n)
    genre = t.get("genre") or {}
    if isinstance(genre, list):
        genre = genre[0] if genre else {}
    sub = t.get("sub_genre") or {}
    gname = _clean(genre.get("name") or genre.get("genre_name"))
    sname = _clean(sub.get("name")) if isinstance(sub, dict) else ""
    length, length_ms = _length(t)
    number = t.get("number") or position or ""
    release = t.get("release") or {}
    bpm = t.get("bpm")
    try:
        bpm_s = str(int(round(float(bpm)))) if bpm not in (None, "") else ""
    except (TypeError, ValueError):
        bpm_s = _clean(bpm)
    out = {
        "id": str(t.get("id", t.get("track_id", ""))),
        "number": str(number),
        "number_padded": f"{int(number):02d}" if str(number).isdigit() else str(number),
        "total": str(total or ""),
        "title": name,
        "mix": mix_inner,
        "title_full": title_full,
        "title_no_original": title_no_orig,
        "title_nofeat_full": title_nofeat_full,
        "title_nofeat_no_original": title_nofeat_no_orig,
        "artists": _join_names(t.get("artists")),
        "artists_comma": ", ".join(all_artists),
        "remixers": _join_names(t.get("remixers")),
        "remixers_comma": ", ".join(_names(t.get("remixers"))),
        "genre": gname,
        "sub_genre": sname,
        "genre_full": f"{gname} / {sname}" if gname and sname else gname,
        "isrc": _clean(t.get("isrc")),
        "bpm": bpm_s,
        "length": length,
        "length_ms": str(length_ms),
        "url": _url("track", t),
        "release_id": str(release.get("id", "")),
        "release_name": _clean(release.get("name")),
        "label": _clean((release.get("label") or {}).get("name")),
        "catalog": _clean(t.get("catalog_number") or release.get("catalog_number")),
        "date": _date(t) or _date(release),
        "exclusive_icon": "✅" if t.get("exclusive") else "❎",
    }
    out.update(key_fields(t.get("key")))
    out.update(_image(release) if release else {"cover_url": "", "cover_1400": "", "cover_thumb": ""})
    return out


# --------------------------------------------------------------------------
# Service logic (cache + endpoints)
# --------------------------------------------------------------------------

_JUNK = re.compile(
    r"(?i)\.(mp3|flac|aiff?|wav|m4a)$|\[[^\]]*\]|\((original|extended|club)\s+mix\)|"
    r"\b(feat|ft|featuring|pres|presents|vs)\b\.?|\b(various artists|v\.?a\.?)\b|"
    r"^\s*\d{1,3}\s*[-_.]\s*|www\.\S+|\S+\.(com|net|org)\b")


def clean_query(q: str) -> str:
    q = urllib.parse.unquote_plus(q or "")
    q = q.replace("_", " ")
    q = _JUNK.sub(" ", q)
    q = re.sub(r"[^\w\s'&]", " ", q, flags=re.UNICODE)
    return re.sub(r"\s+", " ", q).strip()


class Service:
    def __init__(self, client: BeatportClient):
        self.client = client
        self._cache: dict[str, tuple[float, object]] = {}
        self._cache_lock = threading.Lock()

    def _cached(self, key: str, fn):
        now = time.time()
        with self._cache_lock:
            hit = self._cache.get(key)
            if hit and now - hit[0] < CACHE_TTL:
                return hit[1]
        val = fn()
        with self._cache_lock:
            if len(self._cache) > 500:
                self._cache.clear()
            self._cache[key] = (now, val)
        return val

    def _track_full(self, tid) -> dict:
        return self._cached(f"t:{tid}", lambda: self.client.get(f"/catalog/tracks/{tid}/"))

    def _release_raw(self, rid) -> dict:
        return self._cached(f"r:{rid}", lambda: self.client.get(f"/catalog/releases/{rid}/"))

    def _release_track_ids(self, rid) -> list:
        def load():
            ids, page = [], 1
            while True:
                data = self.client.get(f"/catalog/releases/{rid}/tracks/", per_page=100, page=page)
                results = data.get("results", data) if isinstance(data, dict) else data
                ids.extend(t["id"] for t in results if isinstance(t, dict) and "id" in t)
                if not (isinstance(data, dict) and data.get("next")) or page > 20:
                    break
                page += 1
            return ids
        return self._cached(f"rt:{rid}", load)

    def release(self, rid: str) -> dict:
        r = self._release_raw(rid)
        ids = self._release_track_ids(rid)
        with ThreadPoolExecutor(max_workers=8) as pool:
            raw_tracks = list(pool.map(self._track_full, ids))
        if raw_tracks and all(t.get("number") for t in raw_tracks):
            raw_tracks.sort(key=lambda t: int(t["number"]))
        total = len(raw_tracks)
        tracks = []
        for i, t in enumerate(raw_tracks, 1):
            t = dict(t)
            t["number"] = i       # position within this release
            if not t.get("release"):
                t["release"] = r
            tracks.append(flat_track(t, i, total))
        rel = flat_release(r, tracks)
        return {"release": rel, "tracks": tracks}

    def track(self, tid: str) -> dict:
        t = self._track_full(tid)
        rel_raw = t.get("release") or {}
        if rel_raw.get("id"):
            try:
                rel_raw = self._release_raw(rel_raw["id"])
            except BeatportError:
                pass
        position = None
        if rel_raw.get("id"):
            try:
                ids = self._release_track_ids(rel_raw["id"])
                position = ids.index(t["id"]) + 1 if t.get("id") in ids else None
            except BeatportError:
                pass
        t = dict(t)
        t["release"] = rel_raw or t.get("release") or {}
        if position and not t.get("number"):
            t["number"] = position
        rel = flat_release(rel_raw)
        track = flat_track(t, position, rel_raw.get("track_count"))
        return {"release": rel, "tracks": [track]}

    def search(self, kind: str, q: str) -> dict:
        query = clean_query(q)
        if not query:
            return {"query": query, "results": []}
        data = self._cached(f"s:{kind}:{query.lower()}", lambda: self.client.get(
            "/catalog/search", q=query, type=kind, per_page=SEARCH_PER_PAGE))
        items = data.get(kind, data.get("results", [])) if isinstance(data, dict) else data
        rows = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            rows.append(flat_release(it) if kind == "releases" else flat_track(it))
        return {"query": query, "results": rows}

    def lookup(self, url: str) -> dict:
        url = urllib.parse.unquote(url or "")
        m = re.search(r"/(release|track)/(?:[^/]+/)?(\d+)", url)
        if not m:
            m2 = re.search(r"(\d{4,})", url)
            if not m2:
                raise BeatportError("No Beatport release or track id in: " + url, 400)
            return self.release(m2.group(1))
        return self.release(m.group(2)) if m.group(1) == "release" else self.track(m.group(2))


# --------------------------------------------------------------------------
# HTTP server
# --------------------------------------------------------------------------


def make_handler(service: Service, bandcamp=None, soundcloud=None, traxsource=None):
    bandcamp = bandcamp if bandcamp is not None else BandcampClient()
    soundcloud = soundcloud if soundcloud is not None else SoundCloudClient()
    traxsource = traxsource if traxsource is not None else TraxsourceClient()
    class Handler(BaseHTTPRequestHandler):
        server_version = "BeatportHelper/" + VERSION

        def log_message(self, fmt, *args):  # route to our logger
            log("%s %s" % (self.address_string(), fmt % args))

        def _send(self, code: int, payload) -> None:
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_metadata_html(self, body):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; sandbox")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _host_ok(self) -> bool:
            # Only answer requests addressed to this machine by IP or "localhost".
            # This blocks DNS-rebinding tricks where a web page in your browser
            # points its own domain name at 127.0.0.1.
            host = (self.headers.get("Host") or "").strip().lower()
            name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
            return name in ("127.0.0.1", "localhost")

        def do_POST(self):  # noqa: N802
            # Dedicated write endpoint; ordinary Mp3tag GET routes are unchanged.
            # Do not enable CORS for websites or accept credentials in the URL.
            if not self._host_ok() or self.client_address[0] != "127.0.0.1":
                return self._send(403, {"error": "forbidden host"})
            if self.path != "/traxsource/browser-import":
                return self._send(404, {"error": "unknown endpoint"})
            origin = self.headers.get("Origin")
            if origin and not re.fullmatch(r"moz-extension://[a-zA-Z0-9-]+", origin):
                return self._send(403, {"error": "forbidden origin"})
            # Firefox extension pages with host permissions can use privileged fetch;
            # ordinary site pages are not allowed to use this endpoint.
            if (self.headers.get("Sec-Fetch-Site") == "cross-site" and not origin
                    and not self.headers.get("Authorization")):
                return self._send(403, {"error": "forbidden origin"})
            try:
                if (len(self.headers.get_all("Authorization", [])) != 1 or
                        not browser_token_matches(self.headers.get("Authorization"))):
                    return self._send(403, {"error": "Traxsource browser import not paired or token invalid"})
                if (self.headers.get_content_type() != "application/json" or
                        self.headers.get("Transfer-Encoding") is not None or
                        len(self.headers.get_all("Content-Length", [])) != 1):
                    return self._send(400, {"error": "expected bounded JSON request"})
                length = self.headers.get("Content-Length", "")
                if not re.fullmatch(r"[0-9]{1,10}", length):
                    return self._send(400, {"error": "invalid content length"})
                n = int(length)
                if not 0 < n <= MAX_BROWSER_REQUEST:
                    return self._send(413, {"error": "browser import too large or empty"})
                raw = self.rfile.read(n)
                if len(raw) != n:
                    return self._send(400, {"error": "incomplete request"})
                payload = json.loads(raw.decode("utf-8"))
                if traxsource.store is None:
                    return self._send(503, {"error": "Traxsource import store unavailable"})
                result = import_browser_page(traxsource.store, payload)
                log("Traxsource browser import saved (" + result["kind"] + ")")
                return self._send(200, result)
            except MusicError as exc:
                return self._send(exc.status, {"error": str(exc)})
            except (ValueError, RecursionError, UnicodeError):
                return self._send(400, {"error": "invalid browser import data"})
            except (OSError, TimeoutError):
                return self._send(500, {"error": "local browser import failed"})

        def do_GET(self):  # noqa: N802
            if not self._host_ok():
                return self._send(403, {"error": "forbidden host"})
            # A browser page on another origin must not trigger authenticated lookups.
            origin = self.headers.get("Origin")
            allowed = {f"http://127.0.0.1:{self.server.server_port}",
                       f"http://localhost:{self.server.server_port}"}
            if (origin and origin not in allowed) or self.headers.get("Sec-Fetch-Site") == "cross-site":
                return self._send(403, {"error": "forbidden origin"})
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
            # Mp3tag may send '+' or %2B as word separators; treat both as spaces
            raw_q = parsed.query
            try:
                if path in ("/", "/health"):
                    return self._send(200, {"ok": True, "version": VERSION,
                                            "logged_in": bool(service.client.username)})
                if path == "/bandcamp/search":
                    return self._send(200, bandcamp.search(qs.get("q", [""])[0], self.server.server_port))
                if path == "/bandcamp/page":
                    url = qs.get("url", [""])[0]
                    return self._send_metadata_html(bandcamp.page(url))
                if path == "/soundcloud/search":
                    return self._send(200, soundcloud.search(qs.get("q", [""])[0], self.server.server_port))
                if path == "/soundcloud/page":
                    return self._send(200, soundcloud.page(qs.get("url", [""])[0]))
                m = re.fullmatch(r"/traxsource/search/(tracks|titles)", path)
                if m:
                    return self._send(200, traxsource.search(m.group(1), qs.get("q", [""])[0], self.server.server_port))
                m = re.fullmatch(r"/traxsource/(track|title)/([^/]+)", path)
                if m:
                    return self._send(200, traxsource.page(m.group(1), m.group(2)))
                m = re.fullmatch(r"/search/(releases|tracks)", path)
                if m:
                    q = qs.get("q", [""])[0]
                    if not q:
                        mq = re.search(r"(?:^|&)q=([^&]*)", raw_q)
                        q = mq.group(1) if mq else ""
                    q = q.replace("+", " ")
                    try:
                        return self._send(200, service.search(m.group(1), q))
                    except BeatportError as e:
                        # Show the problem as a row in Mp3tag's result list
                        log("search error: %s" % e)
                        err = {"name": "ERROR: " + str(e), "artists": "Beatport Helper",
                               "title_full": "ERROR: " + str(e), "url": ""}
                        return self._send(200, {"query": q, "results": [err], "error": str(e)})
                m = re.fullmatch(r"/release/(\d+)", path)
                if m:
                    return self._send(200, service.release(m.group(1)))
                m = re.fullmatch(r"/track/(\d+)", path)
                if m:
                    return self._send(200, service.track(m.group(1)))
                if path == "/lookup":
                    url = qs.get("url", [""])[0]
                    if not url:
                        mu = re.search(r"url=(.*)$", raw_q)
                        url = mu.group(1) if mu else ""
                    return self._send(200, service.lookup(url))
                return self._send(404, {"error": "unknown endpoint " + path})
            except TraxsourceAccessError as e:
                log("Traxsource access error: %s" % e)
                return self._send(e.status, {"error": str(e), "browser_url": e.browser_url,
                                             "retry_after_seconds": e.retry_after})
            except MusicError as e:
                log("Public catalog error: %s" % e)
                return self._send(e.status, {"error": str(e)})
            except BandcampError as e:
                log("Bandcamp error: %s" % e)
                return self._send(e.status, {"error": str(e)})
            except BeatportError as e:
                log("error: %s" % e)
                return self._send(502 if (e.status or 0) != 404 else 404, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                log("unexpected error: %r" % e)
                return self._send(500, {"error": "internal error: %r" % e})

    return Handler


class LocalHTTPServer(ThreadingHTTPServer):
    """Plain HTTP on loopback only; may inherit a listening systemd socket."""
    daemon_threads = False
    block_on_close = True

    def __init__(self, addr, handler, sock: socket.socket | None = None):
        super().__init__(addr, handler, bind_and_activate=sock is None)
        if sock is not None:
            self.socket.close()
            self.socket = sock
            self.server_address = sock.getsockname()
            self.server_name = "localhost"
            self.server_port = self.server_address[1]
        self.last_activity = time.monotonic()
        self.active = 0
        self.activity_lock = threading.Lock()

    def process_request(self, request, client_address):
        request.settimeout(30)
        with self.activity_lock:
            self.active += 1
            self.last_activity = time.monotonic()
        try:
            super().process_request(request, client_address)
        except BaseException:
            with self.activity_lock:
                self.active -= 1
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self.activity_lock:
                self.active -= 1
                self.last_activity = time.monotonic()


def systemd_socket(port: int) -> socket.socket | None:
    """Adopt exactly one IPv4 loopback listener from systemd (fd 3)."""
    pid = os.environ.pop("LISTEN_PID", "")
    count = os.environ.pop("LISTEN_FDS", "")
    os.environ.pop("LISTEN_FDNAMES", None)
    if pid != str(os.getpid()):
        return None
    if count != "1":
        raise RuntimeError("Expected exactly one systemd listening socket")
    sock = socket.socket(fileno=3)
    try:
        if (sock.family != socket.AF_INET or sock.type != socket.SOCK_STREAM
                or sock.getsockname() != ("127.0.0.1", port)
                or not sock.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)):
            raise RuntimeError("systemd socket is not the configured loopback listener")
        sock.set_inheritable(False)
        return sock
    except BaseException:
        sock.close()
        raise


def mp3tag_running() -> bool:
    """Recognize Mp3tag.exe under Wine, including custom prefixes."""
    try:
        entries = os.listdir("/proc")
    except OSError:
        return True
    for pid in entries:
        if not pid.isdigit():
            continue
        root = os.path.join("/proc", pid)
        try:
            if os.stat(root).st_uid != os.getuid():
                continue
            with open(os.path.join(root, "comm"), "rb") as fh:
                if fh.read().strip().lower() == b"mp3tag.exe":
                    return True
            with open(os.path.join(root, "cmdline"), "rb") as fh:
                args = fh.read().split(b"\0")
            # Wine may expose a Windows path rather than a Linux executable.
            if any(arg.replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower() == b"mp3tag.exe"
                   for arg in args[:3]):
                return True
        except OSError:
            continue
    return False


def _watch_mp3tag(httpd: LocalHTTPServer, grace: int = 45, every: int = 15) -> None:
    """Stop after Mp3tag exits and requests have drained; systemd keeps the port."""
    while True:
        time.sleep(every)
        with httpd.activity_lock:
            idle = httpd.active == 0 and time.monotonic() - httpd.last_activity >= grace
        if idle and not mp3tag_running():
            log("Mp3tag is not running; stopping helper until the next lookup")
            httpd.shutdown()
            return


def serve(port: int, client: BeatportClient | None = None, with_mp3tag: bool = False) -> None:
    service = Service(client or BeatportClient())
    sock = systemd_socket(port)
    with LocalHTTPServer(("127.0.0.1", port), make_handler(service), sock) as httpd:
        log(f"Beatport Helper {VERSION} " + ("socket-activated" if sock else "listening")
            + f" on http://127.0.0.1:{httpd.server_address[1]}")
        if with_mp3tag:
            threading.Thread(target=_watch_mp3tag, args=(httpd,), daemon=True).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def cmd_token_login(client: BeatportClient, user: str | None = None,
                    client_id: str | None = None) -> int:
    print("Use a catalog API token issued to you for authorized API access.")
    print("API docs: https://api.beatport.com/v4/docs/")
    print("Sign in normally in the browser. See README.md for the token import steps.")
    print("Do not paste passwords, cookies or tokens into chat or a shell command.")
    if not user:
        user = input("Local Beatport account label (username or email): ").strip()
    if not user:
        raise BeatportError("An account label is required")
    raw = hidden_input("API token JSON (one line) or access_token (hidden): ").strip()
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except ValueError as e:
            raise BeatportError("Invalid token JSON; use single-line JSON or paste access_token alone") from e
    else:
        if not raw:
            raise BeatportError("No API token entered")
        refresh = hidden_input("refresh_token (hidden; Enter if absent): ").strip()
        expires = input("Remaining lifetime in seconds [600]: ").strip() or "600"
        data = {"access_token": raw, "refresh_token": refresh, "expires_in": expires}
    client.import_token(user, data, client_id=client_id)
    print("Token login OK. Catalog access verified; token stored in Linux Secret Service.")
    print("No Beatport password is stored for this account in token mode.")
    return 0


def cmd_login(args) -> int:
    client = BeatportClient()
    if getattr(args, "token", False):
        return cmd_token_login(client, client_id=getattr(args, "client_id", None))
    print("Sign in with your Beatport account (the same login as beatport.com).")
    user = input("Beatport username or email: ").strip()
    pw = hidden_input("Beatport password (input hidden): ")
    if not user or not pw:
        print("Username and password are required.")
        return 1
    old_user = client.username
    try:
        raw_token = client.login(username=user, password=pw, persist=False)
    except BeatportError as e:
        print("Login failed: %s" % e)
        if e.status == 403 and "/auth/login/" in str(e):
            print("The direct password login was refused. Browser sign-in may still work.")
            if input("Import your authorized catalog API token instead? [Y/n]: ").strip().lower() not in ("n", "no"):
                return cmd_token_login(client, user=user)
        print("To install without authentication, use install.sh --skip-login; searches need a valid token.")
        return 1
    client.store_credentials(user, pw)
    client._save_token(raw_token)
    if old_user and old_user != user:
        client.kc.delete(KEYCHAIN_SERVICE, old_user)
        client.kc.delete(KEYCHAIN_TOKEN_SERVICE, old_user)
    print("Login OK. Password and token are stored in your Linux Secret Service.")
    return 0


def cmd_logout(_args) -> int:
    BeatportClient().forget()
    print("Removed Beatport credentials and token from Secret Service.")
    return 0


def cmd_status(args) -> int:
    client = BeatportClient()
    print("Helper version :", VERSION)
    print("Config file    :", CONFIG_PATH)
    print("Beatport user  :", client.username or "(not logged in)")
    print("Auth mode      :", client.cfg.get("auth_mode", "password") if client.username else "none")
    tok = client._load_token()
    if tok:
        left = int(tok.get("expires_at", 0) - time.time())
        print("Token          :", "valid for %d min" % (left // 60) if left > 0 else "expired (refresh or login required)")
    else:
        print("Token          : none yet")
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{args.port}/health", timeout=5) as r:
            print("Service        : answering on port %d (%s)" % (args.port, r.read().decode()))
            print("                 (it starts on demand and quits again when Mp3tag is closed)")
    except Exception:  # noqa: BLE001
        print("Service        : NOT running on port %d" % args.port)
        return 1
    return 0


def cmd_test(args) -> int:
    svc = Service(BeatportClient())
    try:
        res = svc.search("releases", args.query)
    except BeatportError as e:
        print("Search failed:", e)
        return 1
    print("Query:", res["query"])
    for row in res["results"][:10]:
        print(f"  {row['id']:>9}  {row['artists']} - {row['name']}  [{row['label']} {row['catalog']}] {row['date']}")
    if res["results"]:
        rid = res["results"][0]["id"]
        rel = svc.release(rid)
        print("\nFirst release in detail:", rel["release"]["artists"], "-", rel["release"]["name"])
        for t in rel["tracks"]:
            print(f"  {t['number_padded']}. {t['artists']} - {t['title_full']}  "
                  f"{t['bpm']} BPM  {t['key_camelot']} ({t['key_musical']})  {t['genre_full']}  {t['length']}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Beatport Helper for Mp3tag (Ubuntu / Wine)")
    p.add_argument("--port", type=int, default=int(os.environ.get("BEATPORT_HELPER_PORT", configured_port())))
    sub = p.add_subparsers(dest="cmd")
    sv = sub.add_parser("serve")
    sv.add_argument("--with-mp3tag", action="store_true",
                    help="quit when Mp3tag is closed (used with systemd socket activation)")
    auth = sub.add_parser("login")
    auth.add_argument("--token", action="store_true", help="import an authorized catalog API token")
    auth.add_argument("--client-id", help="OAuth client ID for your approved API token, if not from API docs")
    sub.add_parser("logout")
    sub.add_parser("status")
    t = sub.add_parser("test")
    t.add_argument("query")
    args = p.parse_args(argv)
    if getattr(args, "client_id", None) and not getattr(args, "token", False):
        p.error("--client-id requires login --token")
    if not 1024 <= args.port <= 65535:
        p.error("port must be between 1024 and 65535")
    try:
        if args.cmd in (None, "serve"):
            serve(args.port, with_mp3tag=getattr(args, "with_mp3tag", False))
            return 0
        return {"login": cmd_login, "logout": cmd_logout, "status": cmd_status,
                "test": cmd_test}[args.cmd](args)
    except (EOFError, KeyboardInterrupt):
        print("Authentication cancelled.", file=sys.stderr)
        return 1
    except (BeatportError, OSError, RuntimeError) as exc:
        print("Error:", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
