#!/usr/bin/env python3
"""
Beatport Helper for Mp3tag (macOS)
==================================

A small local web service that lets Mp3tag tag sources read Beatport data
through Beatport's official catalog API (api.beatport.com/v4) instead of
scraping the beatport.com website (which is behind Cloudflare and answers
Mp3tag with 403).

* Python 3.9+ standard library only, no extra packages.
* Your Beatport password and the API token live in the macOS Keychain.
* Listens on 127.0.0.1 only (default port 9787), so nothing is exposed to
  your network.

Commands
--------
    beatport_helper.py login              sign in once, store credentials in Keychain
    beatport_helper.py serve              run the local service (launchd does this)
    beatport_helper.py status             show login / token / service state
    beatport_helper.py test "query"       quick end-to-end search from the terminal
    beatport_helper.py logout             remove credentials and token from Keychain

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
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "1.2.0"

API_BASE = "https://api.beatport.com/v4"
SITE = "https://www.beatport.com"
DEFAULT_PORT = 9787
USER_AGENT = f"Mp3tagBeatportHelper/{VERSION} (macOS; personal tagging)"
HTTP_TIMEOUT = 30

KEYCHAIN_SERVICE = "Beatport Helper for Mp3tag"
KEYCHAIN_TOKEN_SERVICE = "Beatport Helper for Mp3tag (token)"

APP_DIR = os.path.expanduser("~/Library/Application Support/BeatportHelper")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
# install.sh exports macOS's trusted root certificates here, so HTTPS works
# even with a python.org Python that has no certificate bundle of its own.
CA_FILE = os.path.join(APP_DIR, "cacert.pem")
# Mp3tag for Mac upgrades http:// web-source requests to https://, so the
# helper also speaks TLS on the same port, with a certificate for 127.0.0.1
# that install.sh creates and adds to your login keychain as trusted.
TLS_CERT = os.path.join(APP_DIR, "localhost-cert.pem")
TLS_KEY = os.path.join(APP_DIR, "localhost-key.pem")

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
    os.makedirs(APP_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2)
    os.replace(tmp, CONFIG_PATH)


_SSL_CTX = None


def ssl_context() -> ssl.SSLContext:
    global _SSL_CTX
    if _SSL_CTX is None:
        ctx = ssl.create_default_context()
        if os.path.exists(CA_FILE):
            try:
                ctx.load_verify_locations(CA_FILE)
            except (OSError, ssl.SSLError):
                pass
        _SSL_CTX = ctx
    return _SSL_CTX


def urlopen(req, timeout=HTTP_TIMEOUT):
    return urllib.request.urlopen(req, timeout=timeout, context=ssl_context())


# --------------------------------------------------------------------------
# Keychain (via /usr/bin/security, so no extra packages are needed)
# --------------------------------------------------------------------------


class Keychain:
    """Tiny wrapper around the macOS `security` tool.

    Tests replace this with an in-memory store.
    """

    def get(self, service: str, account: str) -> str | None:
        try:
            out = subprocess.run(
                ["/usr/bin/security", "find-generic-password",
                 "-s", service, "-a", account, "-w"],
                capture_output=True, text=True, check=False,
            )
        except FileNotFoundError:
            return None
        if out.returncode != 0:
            return None
        return out.stdout.rstrip("\n")

    def set(self, service: str, account: str, secret: str) -> None:
        out = subprocess.run(
            ["/usr/bin/security", "add-generic-password", "-U",
             "-s", service, "-a", account, "-w", secret],
            capture_output=True, text=True, check=False,
        )
        if out.returncode != 0:
            raise RuntimeError("Keychain write failed: " + out.stderr.strip())

    def delete(self, service: str, account: str) -> None:
        subprocess.run(
            ["/usr/bin/security", "delete-generic-password",
             "-s", service, "-a", account],
            capture_output=True, text=True, check=False,
        )


# --------------------------------------------------------------------------
# Beatport API client
# --------------------------------------------------------------------------


class BeatportError(Exception):
    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802
        return None


class BeatportClient:
    """Beatport API v4 client using the same login flow as Beatport's web
    player: username/password -> session -> OAuth authorization code ->
    access/refresh token. Tokens are kept in the Keychain."""

    def __init__(self, keychain: Keychain | None = None, api_base: str = API_BASE):
        self.kc = keychain or Keychain()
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
        save_config(self.cfg)

    def forget(self) -> None:
        if self.username:
            self.kc.delete(KEYCHAIN_SERVICE, self.username)
            self.kc.delete(KEYCHAIN_TOKEN_SERVICE, self.username)
        self.cfg.pop("username", None)
        save_config(self.cfg)
        self._token = None

    def _password(self) -> str:
        if not self.username:
            raise BeatportError("Not logged in. Run: beatport_helper.py login")
        pw = self.kc.get(KEYCHAIN_SERVICE, self.username)
        if not pw:
            raise BeatportError("No password in Keychain. Run: beatport_helper.py login")
        return pw

    # ---- token handling ----------------------------------------------------

    def _load_token(self) -> dict | None:
        if self._token is None and self.username:
            raw = self.kc.get(KEYCHAIN_TOKEN_SERVICE, self.username)
            if raw:
                try:
                    self._token = json.loads(raw)
                except ValueError:
                    self._token = None
        return self._token

    def _save_token(self, data: dict) -> dict:
        tok = {
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token", ""),
            "expires_at": time.time() + int(data.get("expires_in", 600)),
        }
        self._token = tok
        if self.username:
            self.kc.set(KEYCHAIN_TOKEN_SERVICE, self.username, json.dumps(tok))
        return tok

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

    def login(self) -> dict:
        """Full username/password login. Returns the token dict."""
        password = self._password()
        cid = self._client_id()
        redirect_uri = self.api_base + "/auth/o/post-message/"
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar), _NoRedirect(),
            urllib.request.HTTPSHandler(context=ssl_context()))
        hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}

        # 1) session login
        body = json.dumps({"username": self.username, "password": password}).encode()
        req = urllib.request.Request(
            self.api_base + "/auth/login/", data=body, method="POST",
            headers=dict(hdrs, **{"Content-Type": "application/json"}))
        try:
            with opener.open(req, timeout=HTTP_TIMEOUT) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            raise BeatportError(f"Beatport login failed (HTTP {e.code}): {detail}", e.code) from e
        except urllib.error.URLError as e:
            raise BeatportError(f"Network error during login: {e.reason}") from e
        if "username" not in data:
            raise BeatportError(f"Beatport login failed: {data}")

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
        q = urllib.parse.urlencode({"code": code[0], "grant_type": "authorization_code",
                                    "redirect_uri": redirect_uri, "client_id": cid})
        req = urllib.request.Request(self.api_base + "/auth/o/token/?" + q, data=b"",
                                     method="POST", headers=hdrs)
        try:
            with opener.open(req, timeout=HTTP_TIMEOUT) as r:
                tok = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise BeatportError(f"Token exchange failed (HTTP {e.code})", e.code) from e
        log("Logged in to Beatport API as " + str(self.username))
        return self._save_token(tok)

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
            with urlopen(req) as r:
                data = json.loads(r.read().decode("utf-8"))
            if "access_token" not in data:
                return None
            log("Refreshed Beatport token")
            return self._save_token(data)
        except Exception as e:  # noqa: BLE001 - any failure -> full login
            log(f"Token refresh failed ({e}); doing a full login")
            return None

    def access_token(self, force_new: bool = False) -> str:
        with self._lock:
            tok = None if force_new else self._load_token()
            if tok and tok.get("expires_at", 0) - 60 > time.time():
                return tok["access_token"]
            if tok and not force_new:
                new = self._refresh(tok)
                if new:
                    return new["access_token"]
            return self.login()["access_token"]

    # ---- API calls -----------------------------------------------------------

    def get(self, path: str, **params) -> dict | list:
        url = self.api_base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        for attempt in (1, 2):
            token = self.access_token(force_new=(attempt == 2))
            req = urllib.request.Request(url, headers={
                "Authorization": "Bearer " + token,
                "User-Agent": USER_AGENT, "Accept": "application/json"})
            try:
                with urlopen(req) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code == 401 and attempt == 1:
                    log("API answered 401, getting a new token")
                    continue
                raise BeatportError(f"Beatport API HTTP {e.code} for {path}", e.code) from e
            except urllib.error.URLError as e:
                raise BeatportError(f"Network error for {path}: {e.reason}") from e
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


def make_handler(service: Service):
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

        def _host_ok(self) -> bool:
            # Only answer requests addressed to this machine by IP or "localhost".
            # This blocks DNS-rebinding tricks where a web page in your browser
            # points its own domain name at 127.0.0.1.
            host = (self.headers.get("Host") or "").strip().lower()
            name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
            return name in ("127.0.0.1", "localhost", "")

        def do_GET(self):  # noqa: N802
            if not self._host_ok():
                return self._send(403, {"error": "forbidden host"})
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
            # Mp3tag may send '+' or %2B as word separators; treat both as spaces
            raw_q = parsed.query
            try:
                if path in ("/", "/health"):
                    return self._send(200, {"ok": True, "version": VERSION,
                                            "logged_in": bool(service.client.username)})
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
            except BeatportError as e:
                log("error: %s" % e)
                return self._send(502 if (e.status or 0) != 404 else 404, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                log("unexpected error: %r" % e)
                return self._send(500, {"error": "internal error: %r" % e})

    return Handler


class DualProtocolServer(ThreadingHTTPServer):
    """Serves plain HTTP and HTTPS on the same port: a connection whose first
    byte is a TLS handshake (0x16) is wrapped in TLS, anything else is HTTP."""

    daemon_threads = True

    def __init__(self, addr, handler, tls_ctx: ssl.SSLContext | None, sock: socket.socket | None = None):
        super().__init__(addr, handler, bind_and_activate=sock is None)
        if sock is not None:            # socket handed over by launchd (already listening)
            self.socket.close()
            self.socket = sock
            self.server_address = sock.getsockname()
        self.tls_ctx = tls_ctx
        self.last_activity = time.time()

    def process_request(self, request, client_address):
        self.last_activity = time.time()
        super().process_request(request, client_address)

    def finish_request(self, request, client_address):  # runs in the worker thread
        try:
            request.settimeout(15)
            first = request.recv(1, socket.MSG_PEEK)
            if first == b"\x16":
                if not self.tls_ctx:
                    log("HTTPS request but no certificate installed; run install.sh again")
                    return
                request = self.tls_ctx.wrap_socket(request, server_side=True)
            request.settimeout(None)
        except (OSError, ssl.SSLError) as e:
            log(f"TLS handshake failed from {client_address[0]}: {e}")
            return
        super().finish_request(request, client_address)

    def shutdown_request(self, request):
        try:
            super().shutdown_request(request)
        except (OSError, ssl.SSLError):
            pass


def tls_server_context(cert: str = None, key: str = None) -> ssl.SSLContext | None:
    cert, key = cert or TLS_CERT, key or TLS_KEY
    if not (os.path.exists(cert) and os.path.exists(key)):
        return None
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    return ctx


def launchd_socket(name: str = "Listener") -> socket.socket | None:
    """Return the listening socket launchd created for us (socket activation),
    or None when not started by launchd that way."""
    if sys.platform != "darwin":
        return None
    try:
        import ctypes
        libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        fds = ctypes.POINTER(ctypes.c_int)()
        cnt = ctypes.c_size_t(0)
        err = libc.launch_activate_socket(name.encode(), ctypes.byref(fds), ctypes.byref(cnt))
        if err != 0 or cnt.value == 0:
            return None
        fd = fds[0]
        libc.free(fds)
        return socket.socket(fileno=fd)
    except Exception as e:  # noqa: BLE001
        log(f"launchd socket activation not available: {e}")
        return None


def mp3tag_running() -> bool:
    try:
        r = subprocess.run(["/usr/bin/pgrep", "-f", "/Mp3tag.app/Contents/MacOS/"],
                           capture_output=True, check=False)
        return r.returncode == 0
    except OSError:
        return True   # can't tell: stay up


def _watch_mp3tag(httpd: "DualProtocolServer", grace: int = 45, every: int = 15) -> None:
    """Quit when Mp3tag is no longer running and nothing asked us for a while.
    launchd keeps the port open and starts us again on the next request."""
    started = time.time()
    while True:
        time.sleep(every)
        quiet = time.time() - max(started, httpd.last_activity)
        if quiet >= grace and not mp3tag_running():
            log("Mp3tag is not running: helper quits (it starts again on Mp3tag's next lookup)")
            httpd.shutdown()
            return


def serve(port: int, client: BeatportClient | None = None, with_mp3tag: bool = False) -> None:
    service = Service(client or BeatportClient())
    tls = tls_server_context()
    sock = launchd_socket()
    httpd = DualProtocolServer(("127.0.0.1", port), make_handler(service), tls, sock)
    log(f"Beatport Helper {VERSION} " + ("started by Mp3tag's request" if sock else "listening")
        + f" on 127.0.0.1:{httpd.server_address[1]}"
        + (" (HTTP and HTTPS)" if tls else " (HTTP only: no certificate found, Mp3tag needs HTTPS)"))
    if with_mp3tag:
        threading.Thread(target=_watch_mp3tag, args=(httpd,), daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def cmd_login(_args) -> int:
    client = BeatportClient()
    print("Sign in with your Beatport account (the same login as beatport.com).")
    user = input("Beatport username or email: ").strip()
    pw = getpass.getpass("Beatport password (input hidden): ")
    if not user or not pw:
        print("Username and password are required.")
        return 1
    client.store_credentials(user, pw)
    try:
        client.access_token(force_new=True)
    except BeatportError as e:
        print("Login failed: %s" % e)
        print("Your credentials were saved anyway; fix them with 'login' again.")
        return 1
    print("Login OK. Password and token are stored in your macOS Keychain.")
    return 0


def cmd_logout(_args) -> int:
    BeatportClient().forget()
    print("Removed Beatport credentials and token from the Keychain.")
    return 0


def cmd_status(args) -> int:
    client = BeatportClient()
    print("Helper version :", VERSION)
    print("Config file    :", CONFIG_PATH)
    print("Beatport user  :", client.username or "(not logged in)")
    tok = client._load_token()
    if tok:
        left = int(tok.get("expires_at", 0) - time.time())
        print("Token          :", "valid for %d min" % (left // 60) if left > 0 else "expired (will refresh)")
    else:
        print("Token          : none yet")
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{args.port}/health", timeout=3) as r:
            print("Service        : answering on port %d (%s)" % (args.port, r.read().decode()))
            print("                 (it starts on demand and quits again when Mp3tag is closed)")
    except Exception:  # noqa: BLE001
        print("Service        : NOT running on port %d" % args.port)
        return 0
    print("Certificate    :", TLS_CERT if os.path.exists(TLS_CERT) else "MISSING (run install.sh again)")
    try:
        ctx = ssl.create_default_context()
        if os.path.exists(TLS_CERT):
            ctx.load_verify_locations(TLS_CERT)
        with urllib.request.urlopen(f"https://127.0.0.1:{args.port}/health", timeout=3, context=ctx):
            print("HTTPS          : OK (this is what Mp3tag uses)")
    except Exception as e:  # noqa: BLE001
        print("HTTPS          : NOT working (%s)" % e)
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
    p = argparse.ArgumentParser(description="Beatport Helper for Mp3tag (macOS)")
    p.add_argument("--port", type=int, default=int(os.environ.get("BEATPORT_HELPER_PORT", DEFAULT_PORT)))
    sub = p.add_subparsers(dest="cmd")
    sv = sub.add_parser("serve")
    sv.add_argument("--with-mp3tag", action="store_true",
                    help="quit when Mp3tag is closed (used with launchd socket activation)")
    sub.add_parser("login")
    sub.add_parser("logout")
    sub.add_parser("status")
    t = sub.add_parser("test")
    t.add_argument("query")
    args = p.parse_args(argv)
    if args.cmd in (None, "serve"):
        serve(args.port, with_mp3tag=getattr(args, "with_mp3tag", False))
        return 0
    return {"login": cmd_login, "logout": cmd_logout, "status": cmd_status,
            "test": cmd_test}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
