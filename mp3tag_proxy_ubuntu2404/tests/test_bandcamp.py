"""Offline Bandcamp tests. Network, Mp3tag and keyring are not required."""
import contextlib
import io
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from argparse import Namespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, build_opener, ProxyHandler

from test_port import ROOT, FakeClient, h, m
import bandcamp_helper as bc
import build_bandcamp as b

ALBUM = "https://fixture.bandcamp.com/album/music"
TRACK = "https://fixture.bandcamp.com/track/song"
COVER = "https://f4.bcbits.com/img/a1234567890_10.jpg"
ALBUM_DATA = {
    "@type": "MusicAlbum", "name": "Japanese test \u97f3\u697d", "byArtist": {"name": "A & B"},
    "datePublished": "08 Dec 2026 00:00:00 GMT", "numTracks": 1,
    "image": COVER, "publisher": {"name": "Fixture Records", "genre": "https://bandcamp.com/tag/house"},
    "keywords": ["house", "techno"], "description": "<b>Album notes</b> | test",
    "creditText": "Artist, producer", "track": {"itemListElement": [{"position": 1,
        "item": {"@type": "MusicRecording", "name": "Song", "duration": "P00H03M21S", "@id": TRACK}}]}}
TRACK_DATA = {"@type": "MusicRecording", "name": "Song", "byArtist": {"name": "A & B"},
              "inAlbum": {"name": "Japanese test"}, "duration": "P00H03M21S", "isrcCode": "TEST12345678",
              "additionalProperty": [{"name": "tracknum", "value": 1}], "image": COVER}


def page(data):
    return '<html><script src="remote.js"></script><script class="ld" type="application/ld+json">' + json.dumps(data, ensure_ascii=False) + '</script></html>'


def search_response(kind):
    url = ALBUM if kind == "a" else TRACK
    return {"auto": {"results": [{"type": kind, "name": "Fixture | \u97f3\u697d", "band_name": "A & B",
                                  "item_url_path": url + "?from=search", "img": COVER,
                                  "release_date": "2026-12-08" if kind == "a" else None}]}}


class PublicClientTests(unittest.TestCase):
    def test_valid_url_normalization(self):
        self.assertEqual(bc.release_url("http://fixture.bandcamp.com/album/music/?from=search#top"), ALBUM)
        self.assertEqual(bc.release_url("//fixture.bandcamp.com/track/song"), TRACK)

    def test_only_public_bandcamp_release_paths(self):
        bad = ["https://evil.example/album/music", "https://bandcamp.com.evil.example/album/music",
               "http://127.0.0.1/album/music", "file:///etc/passwd", "https://fixture.bandcamp.com@evil.example/album/music",
               "https://user@fixture.bandcamp.com/album/music", "https://fixture.bandcamp.com:443/album/music",
               "https://fixture.bandcamp.com/music", "https://fixture.bandcamp.com/album/%2e%2e",
               "https://fixture.bandcamp.com/album/%2fetc", "https://fixture.bandcamp.com/track/a\n"]
        # Whitespace at the outside is intentionally accepted for pasted URLs.
        for value in bad[:-1]:
            with self.subTest(value=value), self.assertRaises(bc.BandcampError):
                bc.release_url(value)

    def test_no_external_redirect(self):
        req = Request(ALBUM)
        with self.assertRaises(bc.BandcampError):
            bc._ReleaseRedirect().redirect_request(req, None, 302, "", {}, "https://evil.example/album/music")
        redirect = bc._ReleaseRedirect().redirect_request(req, None, 302, "", {}, TRACK)
        self.assertEqual(redirect.full_url, TRACK)
        self.assertIsNone(bc._NoRedirect().redirect_request(req, None, 302, "", {}, TRACK))

    def test_search_calls_public_endpoint_and_local_urls(self):
        c = bc.BandcampClient()
        def fake_fetch(url, payload):
            self.assertEqual(url, bc.SEARCH_URL)
            self.assertEqual(payload["search_text"], "A & B \u97f3\u697d")
            self.assertIsNone(payload["fan_id"])
            return json.dumps(search_response(payload["search_filter"])), url
        with patch.object(c, "_fetch", side_effect=fake_fetch) as fetch:
            rows = c.search("A & B \u97f3\u697d", 19876)["results"]
            self.assertEqual(fetch.call_count, 2)
        self.assertEqual([r["type"] for r in rows], ["Album", "Track"])
        self.assertEqual(rows[0]["cover_thumb"], COVER.replace("_10", "_3"))
        self.assertEqual(rows[0]["cover_full"], COVER.replace("_10", "_0"))
        self.assertEqual(rows[1]["date"], "")
        self.assertEqual(parse_qs(urlsplit(rows[0]["local_url"]).query)["url"], [ALBUM])
        self.assertEqual(urlsplit(rows[0]["local_url"]).netloc, "127.0.0.1:19876")

    def test_relative_result_and_invalid_items(self):
        payload = {"auto": {"results": [
            {"type": "a", "item_url_path": "/album/music", "item_url_root": "https://fixture.bandcamp.com", "name": "One"},
            {"type": "a", "item_url_path": "https://example.com/album/music", "name": "Bad"},
            {"type": "t", "item_url_path": TRACK, "name": "Wrong kind"},
            {"type": "a", "item_url_path": ALBUM, "name": "Other", "img": "https://example.com/img/a.jpg"}
        ]}}
        rows = bc.normalize_search(payload, "a")
        self.assertEqual([r["url"] for r in rows], [ALBUM, ALBUM])
        self.assertEqual(rows[-1]["cover_thumb"], "")

    def test_empty_query_and_unknown_search_schema(self):
        c = bc.BandcampClient()
        with patch.object(c, "_fetch") as fetch:
            self.assertEqual(c.search("  ", 9787)["results"], [])
            fetch.assert_not_called()
        with self.assertRaises(bc.BandcampError):
            bc.normalize_search({"wrong": []}, "a")

    def test_non_json_search_response(self):
        c = bc.BandcampClient()
        with patch.object(c, "_fetch", return_value=("<html>Challenge</html>", bc.SEARCH_URL)), self.assertRaises(bc.BandcampError):
            c.search("query", 9787)

    def test_album_metadata(self):
        c = bc.BandcampClient()
        with patch.object(c, "_fetch", return_value=(page({"@graph": [ALBUM_DATA]}), ALBUM)):
            html = c.page(ALBUM).decode()
        meta = bc.extract_metadata(html, ALBUM)
        self.assertEqual(meta["numTracks"], 1)
        self.assertEqual(meta["track"]["itemListElement"][0]["item"]["mainEntityOfPage"], TRACK)
        self.assertEqual(meta["description"], ALBUM_DATA["description"])
        self.assertEqual(meta["publisher"], ALBUM_DATA["publisher"])
        self.assertNotIn("remote.js", html)
        self.assertIn('<script type="application/ld+json">', html)

    def test_track_metadata(self):
        meta = bc.extract_metadata(page([{"@type": "WebPage"}, TRACK_DATA]), TRACK)
        self.assertEqual(meta["isrcCode"], TRACK_DATA["isrcCode"])
        self.assertEqual(meta["mainEntityOfPage"], TRACK)
        self.assertEqual(meta["additionalProperty"], TRACK_DATA["additionalProperty"])

    def test_no_metadata_error(self):
        with self.assertRaises(bc.BandcampError):
            bc.extract_metadata("<html>blocked</html>", ALBUM)

    def test_script_termination_is_escaped(self):
        html = bc.metadata_html(dict(ALBUM_DATA, description='</script><script>alert(1)</script>')).decode()
        self.assertEqual(html.count("</script>"), 1)
        self.assertNotIn("<script>alert", html)
        self.assertEqual(bc.extract_metadata(html, ALBUM)["description"], '</script><script>alert(1)</script>')

    def test_403_and_rate_limit_are_not_retried(self):
        for code in (403, 429):
            c = bc.BandcampClient()
            error = HTTPError(bc.SEARCH_URL, code, "Denied", {"Retry-After": "120"}, io.BytesIO(b"denied"))
            with patch.object(bc.request, "build_opener") as opener:
                opener.return_value.open.side_effect = error
                with self.assertRaises(bc.BandcampError) as e:
                    c.search("query", 9787)
                self.assertEqual(e.exception.status, code)
                self.assertEqual(opener.return_value.open.call_count, 1)
                if code == 429:
                    with self.assertRaises(bc.BandcampError):
                        c.search("query", 9787)
                    self.assertEqual(opener.return_value.open.call_count, 1)


class LocalIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.bc = bc.BandcampClient()
        def fake_fetch(url, payload=None):
            if payload:
                return json.dumps(search_response(payload["search_filter"])), url
            return page(ALBUM_DATA if url == ALBUM else TRACK_DATA), url
        self.bc._fetch = fake_fetch
        self.bp = FakeClient()
        self.server = h.LocalHTTPServer(("127.0.0.1", 0), h.make_handler(h.Service(self.bp), self.bc))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.opener = build_opener(ProxyHandler({}))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def test_search_to_selected_album_and_track(self):
        with self.opener.open(self.base + "/bandcamp/search?" + urlencode({"q": "A & B \u97f3\u697d"})) as r:
            rows = json.load(r)["results"]
        for row, wanted in zip(rows, ("MusicAlbum", "MusicRecording")):
            with self.opener.open(row["local_url"]) as r:
                self.assertEqual(r.headers.get_content_type(), "text/html")
                self.assertIn("sandbox", r.headers["Content-Security-Policy"])
                self.assertEqual(bc.extract_metadata(r.read().decode(), row["url"])["@type"], wanted)
        self.assertEqual(self.bp.calls, [])  # Bandcamp never invokes Beatport client.

    def test_beatport_health_and_search_still_work(self):
        with self.opener.open(self.base + "/health") as r:
            self.assertEqual(json.load(r)["version"], h.VERSION)
        with self.opener.open(self.base + "/search/releases?q=Fixture") as r:
            self.assertEqual(json.load(r)["results"][0]["id"], "10001")

    def test_bad_url_and_cross_origin(self):
        for path, headers, code in [("/bandcamp/page?url=https://evil.example/album/a", {}, 400),
                                    ("/bandcamp/search?q=x", {"Origin": "https://evil.example"}, 403),
                                    ("/bandcamp/search?q=x", {"Host": "evil.example"}, 403)]:
            with self.assertRaises(HTTPError) as error:
                self.opener.open(Request(self.base + path, headers=headers))
            self.assertEqual(error.exception.code, code)
            error.exception.close()

    def test_upstream_http_error_visible_to_client(self):
        with patch.object(self.bc, "_fetch", side_effect=bc.BandcampError("Bandcamp upstream HTTP 403", 403)):
            with self.assertRaises(HTTPError) as error:
                self.opener.open(self.base + "/bandcamp/search?q=x")
            self.assertEqual(error.exception.code, 403)
            self.assertIn("HTTP 403", json.load(error.exception)["error"])
            error.exception.close()


class SourceAndUpgradeTests(unittest.TestCase):
    def test_sources_match_custom_port_and_original_tag_parser(self):
        with tempfile.TemporaryDirectory() as td:
            b.build(19876, td)
            p = Path(td)
            self.assertEqual(len(list(p.glob("*.src"))), 6)
            self.assertEqual(len(list(p.glob("*.inc"))), 2)
            for source in p.glob("*.src"):
                data = source.read_text()
                self.assertNotIn(":8787/", data)
                self.assertIn("127.0.0.1:19876/bandcamp/", data)
                for inc in (line.partition("=")[2] for line in data.splitlines() if line.startswith("[Include]=")):
                    self.assertTrue((p / inc).is_file())
            old_album = (b.ORIGINAL / (b.PREFIX + "ParserScriptAlbum.inc")).read_text()
            new_album = (p / (b.PREFIX + "ParserScriptAlbum.inc")).read_text()
            self.assertEqual(old_album.split("# Extract embedded JSON data", 1)[1], new_album.split("# Extract embedded JSON data", 1)[1])
            settings = json.loads((p / (b.PREFIX + "Settings.settings")).read_text())
            self.assertTrue(next(x for x in settings["settings"] if x.get("key") == "mp3tagProxy")["default"])
            self.assertEqual(settings["key"], "Bandcamp")

    def test_upgrade_preserves_beatport_config_and_edited_sources(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()):
            base = Path(td)
            alias = base / ".wine64/drive_c/users/test/AppData/Roaming/Mp3tag/data/sources"
            alias.parent.mkdir(parents=True)
            target = base / "external-sources"; target.mkdir(); alias.symlink_to(target, target_is_directory=True)
            app = base / "app"; cfg = base / "config"; cfg.mkdir()
            saved = b'{"username":"fixture","auth_mode":"token"}'
            (cfg / "config.json").write_bytes(saved)
            for key, val in {"APP": app, "CONFIG": cfg, "STATE": cfg / "installation.json", "UNITS": base / "units", "HELPER": app / "beatport_helper.py"}.items():
                stack.enter_context(patch.object(m, key, val))
            for name in ("require_session", "require_dependencies", "ctl", "health", "run"):
                stack.enter_context(patch.object(m, name))
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]
            beatport = target / "Beatport Helper_Direct.inc"; beatport.write_bytes(b"user custom parser")
            bandcamp = target / "&Bandcamp#ParserScriptAlbum.inc"; bandcamp.write_text("old bandcamp parser")
            unrelated = target / "other.src"; unrelated.write_text("keep")
            m.STATE.write_text(json.dumps({"version": "1.2.0-ubuntu.2", "port": port, "sources_dir": str(target),
                                           "files": {beatport.name: m.digest(b"original parser")}}))
            args = Namespace(sources_dir=str(alias), wine_prefix=None, port=None, skip_login=True, relogin=False)
            m.install(args)
            m.run.assert_not_called()
            self.assertEqual(beatport.read_bytes(), b"user custom parser")
            self.assertEqual((cfg / "config.json").read_bytes(), saved)
            self.assertEqual(m.read_json(m.STATE)["port"], port)
            self.assertTrue((app / "bandcamp_helper.py").is_file())
            self.assertTrue(alias.is_symlink())
            self.assertEqual(len(list(target.glob("&Bandcamp#*.src"))), 6)
            self.assertEqual(list((app / "backups").glob("*/" + bandcamp.name))[0].read_text(), "old bandcamp parser")
            m.uninstall(Namespace(keep_credentials=True, purge_credentials=False))
            self.assertTrue(alias.is_symlink())
            self.assertTrue(beatport.is_file())
            self.assertTrue(unrelated.is_file())
            self.assertFalse((app / "bandcamp_helper.py").exists())
            self.assertFalse(list(target.glob("&Bandcamp#*.src")))
            self.assertEqual((cfg / "config.json").read_bytes(), saved)


if __name__ == "__main__":
    unittest.main()
