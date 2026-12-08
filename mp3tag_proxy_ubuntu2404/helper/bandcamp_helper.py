"""Public Bandcamp metadata adapter for the local Mp3tag helper.

No Beatport credentials, browser cookies, audio downloads or generic proxy.
Uses the public search box autocomplete endpoint and public JSON-LD pages.
If the site refuses access, report the error rather than attempting a challenge.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse as urlparse
import urllib.request as request
from html.parser import HTMLParser

SEARCH_URL = "https://bandcamp.com/api/bcsearch_public_api/1/autocomplete_elastic"
USER_AGENT = "Mp3tagBandcampHelper/0.5.2 (Linux; personal metadata lookup)"
MAX_BODY = 8 * 1024 * 1024


class BandcampError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def release_url(value):
    """Canonical public Bandcamp release URL; never follow arbitrary hosts."""
    if not isinstance(value, str) or len(value) > 4096:
        raise BandcampError("Invalid Bandcamp release URL", 400)
    value = value.strip()
    if value.startswith("//"):
        value = "https:" + value
    if re.search(r"[\x00-\x20\x7f\\]", value):
        raise BandcampError("Invalid characters in Bandcamp URL", 400)
    try:
        u = urlparse.urlsplit(value)
        host = u.hostname or ""
        valid = (u.scheme in ("http", "https") and u.netloc.lower() == host
                 and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.bandcamp\.com", host)
                 and re.fullmatch(r"/(?:album|track)/[^/]+/?", u.path))
    except ValueError:
        valid = False
    if not valid:
        raise BandcampError("Use a public https://artist.bandcamp.com/album/... or /track/... URL", 400)
    path = urlparse.quote(u.path.rstrip("/"), safe="/%:@!$&'()*+,;=-._~")
    if re.search(r"[\x00-\x20\x7f/\\]", urlparse.unquote(path.rsplit('/', 1)[-1])) or urlparse.unquote(path.rsplit('/', 1)[-1]) in ('.', '..'):
        raise BandcampError("Invalid Bandcamp release slug", 400)
    return urlparse.urlunsplit(("https", host, path, "", ""))


def art_url(value, size=None):
    if not isinstance(value, str):
        return ""
    if value.startswith("//"):
        value = "https:" + value
    try:
        u = urlparse.urlsplit(value)
        host = u.hostname or ""
        if (u.scheme not in ("http", "https") or u.netloc.lower() != host
                or not re.fullmatch(r"(?:[a-z0-9-]+\.)?bcbits\.com", host)
                or not re.fullmatch(r"/img/[a-zA-Z0-9_./-]+", u.path)):
            return ""
    except ValueError:
        return ""
    path = re.sub(r"_\d+(?=\.[a-zA-Z]+$)", f"_{size}", u.path) if size is not None else u.path
    return urlparse.urlunsplit(("https", host, path, "", ""))


def text(value):
    return " ".join(str(value).split()) if isinstance(value, (str, int, float)) else ""


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _ReleaseRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            target = release_url(newurl)
        except BandcampError:
            raise BandcampError("Bandcamp redirected outside public release pages; open the URL in a browser", 502)
        return super().redirect_request(req, fp, code, msg, headers, target)


class _JSONLDParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.active = False
        self.parts = []
        self.blocks = []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("type", "").strip().lower() == "application/ld+json":
            self.active = True
            self.parts = []

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.active:
            self.blocks.append("".join(self.parts))
            self.active = False


def extract_metadata(html, url):
    parser = _JSONLDParser()
    parser.feed(html)
    wanted = "MusicAlbum" if "/album/" in urlparse.urlsplit(url).path else "MusicRecording"

    def objects(node):
        if isinstance(node, dict):
            yield node
            yield from objects(node.get("@graph"))
        elif isinstance(node, list):
            for item in node:
                yield from objects(item)

    for block in parser.blocks:
        try:
            parsed = json.loads(block)
        except ValueError:
            continue
        for obj in objects(parsed):
            if obj.get("@type") == wanted and isinstance(obj.get("name"), str):
                # Preserve the supplied parser's expected Bandcamp JSON-LD schema.
                # A missing URL can be filled from the actual public page URL.
                obj["mainEntityOfPage"] = url
                tracks = obj.get("track")
                if isinstance(tracks, dict) and isinstance(tracks.get("itemListElement"), list):
                    for row in tracks["itemListElement"]:
                        item = row.get("item") if isinstance(row, dict) else None
                        if isinstance(item, dict) and not item.get("mainEntityOfPage"):
                            try:
                                item["mainEntityOfPage"] = release_url(item.get("@id"))
                            except BandcampError:
                                pass
                return obj
    raise BandcampError("No Bandcamp music JSON-LD found (page layout changed, or access was refused). Open the public URL in your browser.")


def metadata_html(obj):
    # No upstream executable HTML is served on the authenticated helper's origin.
    # Escaping '<' prevents a description containing '</script>' closing the block.
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return ('<!doctype html>\n<html><head>\n<script type="application/ld+json">\n'
            + data + '\n</script>\n</head><body></body></html>\n').encode("utf-8")


def normalize_search(payload, kind):
    if not isinstance(payload, dict) or not isinstance(payload.get("auto"), dict) or not isinstance(payload["auto"].get("results"), list):
        raise BandcampError("Unexpected Bandcamp autocomplete response; search endpoint may have changed")
    result = []
    for row in payload["auto"]["results"][:50]:
        if not isinstance(row, dict) or row.get("type") != kind:
            continue
        candidate = row.get("item_url_path") or row.get("itemUrlPath") or row.get("item_url") or row.get("url")
        root = row.get("item_url_root") or row.get("itemUrlRoot") or ""
        if isinstance(candidate, str) and candidate.startswith("/") and not candidate.startswith("//") and isinstance(root, str):
            candidate = urlparse.urljoin(root, candidate)
        try:
            link = release_url(candidate)
        except BandcampError:
            continue
        if (kind == "a") != ("/album/" in urlparse.urlsplit(link).path):
            continue
        name = text(row.get("name") or row.get("title"))
        if not name:
            continue
        image = row.get("img") or row.get("art_url") or row.get("image_url")
        result.append({"url": link, "type": "Album" if kind == "a" else "Track",
                       "artist": text(row.get("album_artist") or row.get("band_name") or row.get("bandName")),
                       "name": name, "date": text(row.get("release_date") or row.get("releaseDate")),
                       "cover_thumb": art_url(image, 3), "cover_full": art_url(image, 0),
                       "cover_standard": art_url(image, 10)})
    return result


class BandcampClient:
    def __init__(self):
        self._lock = threading.Lock()
        self._last_call = 0.0
        self._retry_after = 0.0

    def _fetch(self, url, payload=None):
        # Conservative pacing; no automatic retries or bot challenge handling.
        with self._lock:
            now = time.monotonic()
            if now < self._retry_after:
                raise BandcampError("Bandcamp rate limit; retry later", 429)
            time.sleep(max(0, 1.0 - (now - self._last_call)))
            self._last_call = time.monotonic()
            headers = {"User-Agent": USER_AGENT, "Accept": "application/json" if payload is not None else "text/html"}
            data = None
            if payload is not None:
                data = json.dumps(payload).encode("utf-8")
                headers["Content-Type"] = "application/json"
            req = request.Request(url, data=data, headers=headers)
            opener = request.build_opener(request.ProxyHandler({}), _NoRedirect() if payload is not None else _ReleaseRedirect())
            try:
                with opener.open(req, timeout=12) as response:
                    body = response.read(MAX_BODY + 1)
                    if len(body) > MAX_BODY:
                        raise BandcampError("Bandcamp response too large")
                    return body.decode("utf-8-sig"), response.geturl()
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    try:
                        delay = max(60, min(3600, int(exc.headers.get("Retry-After", 60))))
                    except (TypeError, ValueError):
                        delay = 60
                    self._retry_after = time.monotonic() + delay
                status = exc.code if exc.code in (401, 403, 404, 429, 503) else 502
                exc.close()
                raise BandcampError(f"Bandcamp upstream HTTP {exc.code}; check the public page in your browser", status) from exc
            except (OSError, UnicodeError) as exc:
                raise BandcampError("Bandcamp connection or response decoding failed") from exc

    def search(self, query, port):
        query = text(query)
        if len(query) > 300:
            raise BandcampError("Bandcamp query is too long", 400)
        result = []
        if query:
            for kind in ("a", "t"):
                body, _ = self._fetch(SEARCH_URL, {"search_text": query, "search_filter": kind,
                                                   "full_page": False, "fan_id": None})
                try:
                    payload = json.loads(body)
                except ValueError as exc:
                    raise BandcampError("Bandcamp returned non-JSON search response (possibly access refused)") from exc
                result.extend(normalize_search(payload, kind))
        seen = set()
        rows = []
        for row in result:
            if row["url"] in seen:
                continue
            seen.add(row["url"])
            row["local_url"] = f"http://127.0.0.1:{port}/bandcamp/page?" + urlparse.urlencode({"url": row["url"]})
            rows.append(row)
        return {"query": query, "results": rows}

    def page(self, url):
        body, final_url = self._fetch(release_url(url))
        return metadata_html(extract_metadata(body, release_url(final_url)))
