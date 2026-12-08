import contextlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

from test_extra import ts, h, pub, FakeClient, TS_INDEX, TS_RELEASE_INDEX, TS_TRACK, TS_RELEASE
from test_traxsource_import import TRACK_SEARCH, RELEASE_SEARCH, TRACK_URL, RELEASE_URL

class BrowserImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.token_path = self.dir / 'config/token'
        self.patcher = patch.object(ts, 'browser_token_path', return_value=self.token_path)
        self.patcher.start(); self.addCleanup(self.patcher.stop)
        self.store = ts.SnapshotStore(self.dir / 'cache')
        self.upstream = Mock(side_effect=pub.MusicError('upstream HTTP 403', 403))
        self.client = ts.TraxsourceClient(self.upstream, self.store)
        self.server = h.LocalHTTPServer(('127.0.0.1', 0), h.make_handler(h.Service(FakeClient()), traxsource=self.client))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start(); self.addCleanup(self.close_server)
        self.base = f'http://127.0.0.1:{self.server.server_port}'
        self.opener = build_opener(ProxyHandler({}))
        self.token = ts.create_browser_token()

    def close_server(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(2)

    def post(self, url=TRACK_URL, html=TS_TRACK, token=True, headers=None, payload=None, path='/traxsource/browser-import'):
        hdr = {'Content-Type':'application/json', 'Origin':'moz-extension://1234-test'}
        if token is True: hdr['Authorization'] = 'Bearer ' + self.token
        elif token: hdr['Authorization'] = 'Bearer ' + token
        hdr.update(headers or {})
        raw = json.dumps({'url':url,'html':html} if payload is None else payload).encode('utf-8')
        with self.opener.open(Request(self.base+path, data=raw, headers=hdr), timeout=3) as r:
            self.assertNotIn('Access-Control-Allow-Origin', r.headers)
            return json.load(r)

    def get(self, path):
        with self.opener.open(self.base+path, timeout=3) as r: return json.load(r)

    def denied(self, code, **kw):
        with self.assertRaises(HTTPError) as e: self.post(**kw)
        self.assertEqual(e.exception.code, code)
        with e.exception as response: self.assertIn('error', json.load(response))

    def test_token_lifecycle_and_mode(self):
        self.assertEqual(len(self.token),43)
        self.assertEqual(ts.create_browser_token(),self.token)
        self.assertEqual(self.token_path.stat().st_mode & 0o777,0o600)
        self.assertEqual(self.token_path.parent.stat().st_mode & 0o777,0o700)
        replacement=ts.create_browser_token(True)
        self.assertNotEqual(replacement,self.token)
        self.denied(403)
        self.assertTrue(self.post(token=replacement)['ok'])
        with contextlib.redirect_stdout(io.StringIO()): self.assertEqual(ts.main(['browser-revoke']),0)
        self.denied(403,token=replacement)
        self.assertFalse(self.token_path.exists())

    def test_unpaired_missing_and_wrong_token(self):
        self.denied(403,token=False)
        self.denied(403,token='A'*43)
        self.assertFalse(self.store.directory.exists())
        self.token_path.unlink()
        self.denied(403)

    def test_insecure_token_rejected(self):
        self.token_path.chmod(0o644)
        self.denied(500)
        self.assertFalse(self.store.directory.exists())

    def test_forbidden_host_origin_and_get(self):
        for headers in [{'Host':'evil.test'},{'Origin':'https://www.traxsource.com'},{'Origin':'http://127.0.0.1:9787'},{'Origin':'null'}]:
            with self.subTest(headers=headers): self.denied(403,headers=headers)
        with self.assertRaises(HTTPError) as e: self.get('/traxsource/browser-import')
        self.assertEqual(e.exception.code,404)
        self.assertFalse(self.store.directory.exists())

    def test_reject_non_json_and_unknown_post(self):
        self.denied(400,headers={'Content-Type':'text/plain'})
        self.denied(404,path='/search/tracks')
        self.denied(400,payload={'url':TRACK_URL,'html':TS_TRACK,'cookie':'secret'})
        self.denied(400,payload={'url':TRACK_URL,'html':123})

    def test_reject_foreign_or_non_catalog_and_challenge(self):
        self.denied(400,url='https://example.com/track/123')
        self.denied(400,url='http://www.traxsource.com/track/123')
        self.denied(400,url='https://www.traxsource.com/account')
        self.denied(403,html='<title>Just a moment...</title>')
        self.assertFalse(self.store.directory.exists())

    def test_reject_oversize(self):
        self.denied(413,html='x'*(ts.MAX_HTML+1))
        self.assertFalse(self.store.directory.exists())

    def test_all_four_paths_and_403_cooldown(self):
        for kind,search,html,detail,detail_html,key in [
                ('tracks',TRACK_SEARCH,TS_INDEX,TRACK_URL,TS_TRACK,'bpm'),
                ('titles',RELEASE_SEARCH,TS_RELEASE_INDEX,RELEASE_URL,TS_RELEASE,'catalog')]:
            endpoint='/traxsource/search/'+kind+'?q=House'
            with self.assertRaises(HTTPError) as error: self.get(endpoint)
            self.assertEqual(error.exception.code,403)
            index=self.post(search,html)
            self.assertEqual(index['kind'],'search')
            row=self.get(endpoint)['results'][0]
            self.assertEqual(self.post(detail,detail_html)['kind'],'detail')
            result=self.get(row['local_url'].removeprefix(self.base))
            self.assertEqual(result[key], '126' if kind=='tracks' else 'CAT001')
        self.assertEqual(self.upstream.call_count,2)
        self.assertEqual(self.get('/health')['version'],h.VERSION)
        self.assertEqual(self.get('/track/20001')['tracks'][0]['isrc'],'TEST00000001')

    def test_bad_page_never_overwrites_existing(self):
        self.post()
        self.denied(502,url=TRACK_URL,html=TS_RELEASE)
        self.assertEqual(self.get('/traxsource/track/123')['bpm'],'126')
        self.assertEqual(self.upstream.call_count,0)

    def test_cli_pair_and_rotate(self):
        out=io.StringIO()
        with contextlib.redirect_stdout(out): self.assertEqual(ts.main(['browser-token']),0)
        self.assertEqual(out.getvalue().strip(),self.token)
        out=io.StringIO()
        with contextlib.redirect_stdout(out): self.assertEqual(ts.main(['browser-token','--rotate']),0)
        self.assertNotEqual(out.getvalue().strip(),self.token)

if __name__ == '__main__': unittest.main()
