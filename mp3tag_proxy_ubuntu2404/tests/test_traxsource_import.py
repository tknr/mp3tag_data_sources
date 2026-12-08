import contextlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler

from test_extra import ts, h, pub, FakeClient, TS_INDEX, TS_RELEASE_INDEX, TS_TRACK, TS_RELEASE

TRACK_SEARCH = ts.search_url('tracks', 'House')
RELEASE_SEARCH = ts.search_url('titles', 'House')
TRACK_URL = ts.item_url('track', '123')
RELEASE_URL = ts.item_url('title', '456')


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = ts.SnapshotStore(Path(self.tmp.name) / 'cache')
        self.fetch = Mock(side_effect=pub.MusicError('Traxsource: upstream HTTP 403', 403))
        self.client = ts.TraxsourceClient(self.fetch, self.store)

    def test_search_import_and_port(self):
        self.store.save(TRACK_SEARCH, TS_INDEX)
        result = self.client.search('tracks', 'House', 19876)
        self.assertEqual(result['results'][0]['local_url'], 'http://127.0.0.1:19876/traxsource/track/123')
        self.assertEqual(len(result['results']), 2)
        self.fetch.assert_not_called()

    def test_release_search_and_detail(self):
        self.store.save(RELEASE_SEARCH, TS_RELEASE_INDEX)
        self.store.save(RELEASE_URL + '/release', TS_RELEASE)
        self.assertEqual(self.client.search('titles', 'House', 9787)['results'][0]['title_id'], '456')
        self.assertEqual(self.client.page('title', '456')['catalog'], 'CAT001')
        self.fetch.assert_not_called()

    def test_track_detail_canonical(self):
        self.store.save(TRACK_URL + '/a-b', TS_TRACK)
        self.assertEqual(self.client.page('track', '123')['bpm'], '126')
        self.fetch.assert_not_called()

    def test_exact_query(self):
        self.store.save(TRACK_SEARCH, TS_INDEX)
        with self.assertRaises(ts.TraxsourceAccessError):
            self.client.search('tracks', 'Other', 9787)
        self.fetch.assert_called_once()

    def test_cooldown_and_import_during_cooldown(self):
        for _ in range(2):
            with self.assertRaises(ts.TraxsourceAccessError) as e:
                self.client.search('tracks', 'House', 9787)
            self.assertEqual(e.exception.status, 403)
            self.assertEqual(e.exception.browser_url, TRACK_SEARCH)
            self.assertGreater(e.exception.retry_after, 0)
        self.fetch.assert_called_once()
        self.store.save(TRACK_SEARCH, TS_INDEX)
        self.assertEqual(len(self.client.search('tracks', 'House', 9787)['results']), 2)
        self.fetch.assert_called_once()

    def test_cooldown_expires(self):
        t = Mock(return_value=100)
        c = ts.TraxsourceClient(self.fetch, self.store, clock=t)
        with self.assertRaises(ts.TraxsourceAccessError): c.search('tracks', 'House', 9787)
        t.return_value = 161
        with self.assertRaises(ts.TraxsourceAccessError): c.search('tracks', 'House', 9787)
        self.assertEqual(self.fetch.call_count, 2)

    def test_remove(self):
        self.store.save(TRACK_URL, TS_TRACK)
        self.store.remove(TRACK_URL + '/a-b')
        self.assertIsNone(self.store.load(TRACK_URL))
        with self.assertRaises(ts.TraxsourceAccessError): self.client.page('track', '123')

    def test_no_raw_html_or_secrets(self):
        self.store.save(TRACK_URL, TS_TRACK + '<script>secret_example_token</script>')
        p = self.store.path(TRACK_URL)
        self.assertNotIn('secret_example_token', p.read_text())
        self.assertNotIn('<html>', p.read_text())
        self.assertEqual(p.stat().st_mode & 0o777, 0o600)
        self.assertEqual(p.parent.stat().st_mode & 0o777, 0o700)

    def test_invalid_html_and_url(self):
        for url, html in [(TRACK_URL, '<title>Just a moment...</title>'), (TRACK_URL, TS_RELEASE), (TRACK_URL.replace('123', '124'), TS_TRACK), ('https://example.com/track/123', TS_TRACK), (TRACK_SEARCH, '<html></html>')]:
            with self.subTest(url=url), self.assertRaises(pub.MusicError): self.store.save(url, html)
        self.assertFalse(self.store.directory.exists())

    def test_bad_import_cannot_replace_good_import(self):
        self.store.save(TRACK_URL, TS_TRACK)
        with self.assertRaises(pub.MusicError): self.store.save(TRACK_URL, '<html></html>')
        self.assertEqual(self.client.page('track', '123')['key'], 'F#maj')

    def test_cli(self):
        f = Path(self.tmp.name) / 'saved page.html'
        f.write_text(TS_TRACK, encoding='utf-8')
        with patch.object(ts, 'SnapshotStore', return_value=self.store), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ts.main(['import-html', TRACK_URL, str(f)]), 0)
            self.assertEqual(self.client.page('track', '123')['title'], 'A & B (Original Mix)')
            self.assertEqual(ts.main(['remove-import', TRACK_URL]), 0)
        self.assertIsNone(self.store.load(TRACK_URL))

    def test_loopback_403_then_import_without_restart(self):
        server = h.LocalHTTPServer(('127.0.0.1', 0), h.make_handler(h.Service(FakeClient()), traxsource=self.client))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f'http://127.0.0.1:{server.server_port}'
            opener = build_opener(ProxyHandler({}))
            for kind, url, html in [('tracks', TRACK_SEARCH, TS_INDEX), ('titles', RELEASE_SEARCH, TS_RELEASE_INDEX)]:
                endpoint = base + '/traxsource/search/' + kind + '?q=House'
                with self.assertRaises(HTTPError) as err: opener.open(endpoint, timeout=3)
                self.assertEqual(err.exception.code, 403)
                with err.exception as response: self.assertEqual(json.load(response)['browser_url'], url)
                self.store.save(url, html)
                with opener.open(endpoint, timeout=3) as response: self.assertTrue(json.load(response)['results'])
            self.store.save(TRACK_URL, TS_TRACK)
            with opener.open(base + '/traxsource/track/123', timeout=3) as response:
                self.assertEqual(json.load(response)['bpm'], '126')
            self.assertEqual(self.fetch.call_count, 2)
        finally:
            server.shutdown(); server.server_close(); thread.join(2)
