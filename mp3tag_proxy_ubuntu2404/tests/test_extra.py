import contextlib
import io
import json
import socket
import sys
import tempfile
import threading
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch, Mock
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import build_opener, ProxyHandler, Request

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'helper'),str(ROOT/'tools')]
import public_music as pub
import soundcloud_helper as sc
import traxsource_helper as ts
import beatport_helper as h
import manage_install as m
import build_extra as b
from test_port import FakeClient

SCURL='https://soundcloud.com/fixture-artist/track-name'
TRACK={'kind':'track','title':'A & B (Remix)','permalink_url':SCURL,'user':{'username':'Fixture DJ','permalink_url':'https://soundcloud.com/fixture-artist','avatar_url':'https://i1.sndcdn.com/avatars-test-large.jpg'},'sharing':'public','tag_list':'house "deep house" techno','genre':'House','release_date':'2025-05-06T12:00:00Z','created_at':'2024-01-02','publisher_metadata':{'artist':'Original Artist'},'description':'First line\nSecond line | text','label_name':'Label','license':'all-rights-reserved','purchase_url':'https://store.example/test'}
SC_PAGE='<html><script>window.__sc_hydration = '+json.dumps([{'hydratable':'other','data':{}},{'hydratable':'sound','data':TRACK}])+';</script></html>'
SC_INDEX='<html><noscript><ul><li><h2><a href="/fixture-artist/track-name">A &amp; B (Remix)</a></h2></li><li><h2><a href="/fixture-artist/sets">A Playlist</a></h2></li></ul></noscript></html>'
TS_INDEX='''<html><div class="trk-row odd" data-trid="123"><div class="trk-cell title"><a href="/track/123/a-b"><img src="icon.png">A &amp; B</a><span class="version">Extended Version <span class="duration">(6:14)</span></span></div><a data-aid="1" class="com-artists">Artist 1</a><a class="com-artists" data-aid="2">Artist 2</a><a class="com-remixers">Remixer</a><div class="trk-cell genre"><a href="/genre/1/house">House</a></div><div class="trk-cell r-date"><span class="pre-ord-txt">Pre-order for 2026-12-10</span></div></div><div data-trid="124" class="trk-row"><a href="/track/124/other">Other</a><a class="com-artists">Other Artist</a></div><div data-trid="125" class="trk-row"><a href="/artist/88">Not a track</a></div></html>'''
TS_RELEASE_INDEX='''<html><div data-tid="456" class="grid-item"><div class="links ellip"><a class="com-title" href="/title/456/release">Release</a><br><a href="/artist/1" class="com-artists">Artist 1</a><br><a class="com-label" href="/label/1">Label</a></div></div></html>'''
TS_TRACK='''<html><head><meta content="https://www.traxsource.com/track/123/a-b" property="og:url"></head><div class="page-head"><h1 class="title">A &amp; B</h1><h1 class="version">Main Mix</h1><a class="com-artists" data-aid="1">Artist 1</a><a class="com-remixers">Remixer</a></div><div class="tr-image"><a><img src="/files/images/cover.jpg"></a></div><input value="123" id="tpTrid" type="hidden"><table><tr><td>Label:</td><td class="det"><a>Label</a></td></tr><tr><td>Released:</td><td class="det"><span class="pre-ord-txt">Pre-order for 2026-12-10</span></td></tr><tr><td>Length:</td><td class="det">6:14</td></tr><tr><td>Genre:</td><td class="det"><a>House</a></td></tr><tr><td>Key:</td><td class="det">F#maj</td></tr><tr><td>BPM:</td><td class="det">126</td></tr></table><div class="ttl-info ellip">Release: <a href="/title/456/release" title="Release">Release</a></div><div class="trk-row"><a class="com-artists">Unrelated</a></div></html>'''
TS_RELEASE='''<html><meta property="og:image" content="https://www.traxsource.com/files/images/release.jpg"><div data-tid="456" id="ttlPageCont"><div class="page-head"><h1 class="title">Release</h1><a class="com-artists">Artist 1</a><a class="com-label">Label</a><div class="cat-rdate">CAT001 | <span class="pre-ord-txt">Pre-order for 2026-12-10</span></div></div><div class="trk-row"><a class="com-artists">Unrelated</a></div></div></html>'''

class SoundCloudTests(unittest.TestCase):
    def test_position_independent_and_tags(self):
        d=sc.SoundCloudClient(lambda url:SC_PAGE).page(SCURL)
        self.assertEqual((d['title'],d['uploader'],d['origartist']),('A & B (Remix)','Fixture DJ','Original Artist'))
        self.assertEqual(d['date_dmy'],'06-05-2025'); self.assertEqual(d['tags'],'house, deep house, techno')
        self.assertEqual(d['first_tag'],'house'); self.assertTrue(d['cover'].endswith('-original.jpg'))
        self.assertEqual(d['description'],TRACK['description']); self.assertEqual(d['artist_url'],'https://soundcloud.com/fixture-artist')
    def test_search_html(self):
        fetch=Mock(return_value=SC_INDEX)
        rows=sc.SoundCloudClient(fetch).search('A & B',19876)['results']
        self.assertEqual(len(rows),1); self.assertEqual(rows[0]['title'],'A & B (Remix)')
        self.assertEqual(parse_qs(urlsplit(fetch.call_args.args[0]).query)['q'],['A & B'])
        self.assertEqual(parse_qs(urlsplit(rows[0]['local_url']).query)['url'],[SCURL])
    def test_search_hydration(self):
        html='<script>window.__sc_hydration = '+json.dumps([{'data':{'collection':[TRACK]}}])+';</script>'
        self.assertEqual(sc.SoundCloudClient(lambda u:html).search('A',9787)['results'][0]['uploader'],'Fixture DJ')
    def test_direct_and_strip_tracking(self):
        c=sc.SoundCloudClient(lambda u:SC_PAGE)
        self.assertEqual(c.search(SCURL+'?utm_source=x',9787)['results'][0]['url'],SCURL)
    def test_bad_urls(self):
        for url in ['http://127.0.0.1/a/b','https://soundcloud.com.evil.test/a/b','https://user@soundcloud.com/a/b','https://soundcloud.com:443/a/b','https://soundcloud.com/user/sets','https://soundcloud.com/a/b/s-secret','https://soundcloud.com/a/%2f']:
            with self.subTest(url=url), self.assertRaises(pub.MusicError): sc.track_url(url)
    def test_no_track_or_wrong_track(self):
        for html in ['<html>nothing</html>',SC_PAGE.replace('track-name','other-name'),SC_PAGE.replace('"public"','"private"')]:
            with self.assertRaises(pub.MusicError): sc.SoundCloudClient(lambda u:html).page(SCURL)
    def test_date_fallback(self):
        d=sc.normalize(dict(TRACK,release_date=None),SCURL)
        self.assertEqual(d['date'],'2024-01-02')

class TraxTests(unittest.TestCase):
    def test_search_minified_icon_and_separate_rows(self):
        fetch=Mock(return_value=TS_INDEX); rows=ts.TraxsourceClient(fetch).search('tracks','A & B',19876)['results']
        self.assertEqual(len(rows),2); self.assertEqual(rows[0]['title'],'A & B (Extended Mix)')
        self.assertEqual(rows[0]['artists'],'Artist 1, Artist 2'); self.assertEqual(rows[1]['artists'],'Other Artist')
        self.assertEqual(rows[0]['length'],'6:14'); self.assertEqual(rows[0]['genre'],'House'); self.assertEqual(rows[0]['date'],'2026-12-10')
        self.assertEqual(rows[0]['local_url'],'http://127.0.0.1:19876/traxsource/track/123')
        self.assertEqual(parse_qs(urlsplit(fetch.call_args.args[0]).query)['term'],['A & B'])
    def test_release_search(self):
        d=ts.TraxsourceClient(lambda u:TS_RELEASE_INDEX).search('titles','Release',9787)['results'][0]
        self.assertEqual((d['title_id'],d['album'],d['artists'],d['label']),('456','Release','Artist 1','Label'))
    def test_track_metadata(self):
        d=ts.TraxsourceClient(lambda u:TS_TRACK).page('track','123')
        self.assertEqual((d['title'],d['artists'],d['remixers']),('A & B (Original Mix)','Artist 1','Remixer'))
        self.assertEqual((d['key'],d['bpm'],d['title_id'],d['album']),('F#maj','126','456','Release'))
        self.assertEqual(d['cover'],'https://www.traxsource.com/files/images/cover.jpg')
        self.assertEqual(d['releasetime'],'2026-12-10T00:00:00Z')
    def test_release_metadata(self):
        d=ts.TraxsourceClient(lambda u:TS_RELEASE).page('title','456')
        self.assertEqual((d['album'],d['albumartist'],d['catalog'],d['label']),('Release','Artist 1','CAT001','Label'))
    def test_invalid_ids_and_mismatch(self):
        c=ts.TraxsourceClient(lambda u:TS_TRACK)
        for kind,ident in [('track','0'),('track','../123'),('track','124'),('title','123'),('other','123')]:
            with self.subTest(kind=kind,ident=ident),self.assertRaises(pub.MusicError): c.page(kind,ident)
    def test_bad_redirect(self):
        for url in ['https://evil.test/track/123','https://www.traxsource.com/','https://www.traxsource.com/account','https://www.traxsource.com:443/track/123']:
            with self.assertRaises(pub.MusicError): ts.validate(url)
    def test_empty_search(self):
        with self.assertRaises(pub.MusicError): ts.TraxsourceClient(lambda u:'<html></html>').search('tracks','x',9787)

class TransportTests(unittest.TestCase):
    def test_upstream_403_visible(self):
        f=pub.PublicFetcher('SoundCloud',sc.validate)
        f.opener=Mock(); f.opener.open.side_effect=HTTPError(SCURL,403,'Forbidden',{},None)
        with self.assertRaises(pub.MusicError) as e: f(SCURL)
        self.assertEqual(e.exception.status,403); self.assertIn('403',str(e.exception))
    def test_redirect_policy(self):
        redirect=pub.Redirect(sc.validate)
        with self.assertRaises(pub.MusicError): redirect.redirect_request(Request(SCURL),None,302,'Found',{},'https://evil.test/a/b')
    def test_foreign_artwork(self):
        self.assertEqual(pub.artwork('http://localhost/cover.jpg',SCURL,('sndcdn.com',)),'')

class IntegrationTests(unittest.TestCase):
    def setUp(self):
        def sc_fetch(url): return SC_INDEX if '/search?' in url else SC_PAGE
        def ts_fetch(url):
            if '/search/tracks?' in url: return TS_INDEX
            if '/search/titles?' in url: return TS_RELEASE_INDEX
            return TS_TRACK if '/track/' in url else TS_RELEASE
        self.s=h.LocalHTTPServer(('127.0.0.1',0),h.make_handler(h.Service(FakeClient()),soundcloud=sc.SoundCloudClient(sc_fetch),traxsource=ts.TraxsourceClient(ts_fetch)))
        self.thread=threading.Thread(target=self.s.serve_forever,daemon=True); self.thread.start(); self.base=f'http://127.0.0.1:{self.s.server_port}'
        self.opener=build_opener(ProxyHandler({}))
    def tearDown(self):
        self.s.shutdown(); self.s.server_close(); self.thread.join(2)
    def get(self,path,headers=None):
        with self.opener.open(Request(self.base+path,headers=headers or {}),timeout=3) as r: return json.load(r)
    def test_soundcloud_http(self):
        row=self.get('/soundcloud/search?'+urlencode({'q':'A & B'}))['results'][0]
        d=self.get(row['local_url'].removeprefix(self.base)); self.assertEqual(d['uploader'],'Fixture DJ')
    def test_trax_http(self):
        for kind,detail,id_key,expected in [('tracks','track','track_id','123'),('titles','title','title_id','456')]:
            row=self.get('/traxsource/search/'+kind+'?q=A')['results'][0]
            d=self.get(row['local_url'].removeprefix(self.base)); self.assertEqual(d[id_key],expected)
    def test_reject_invalid_host_and_url(self):
        for path,headers,code in [('/soundcloud/page?url=https://evil.test/a/b',{},400),('/traxsource/track/abc',{},400),('/traxsource/search/tracks?q=x',{'Host':'evil.test'},403),('/soundcloud/search?q=x',{'Origin':'https://evil.test'},403)]:
            with self.assertRaises(HTTPError) as e: self.get(path,headers)
            self.assertEqual(e.exception.code,code)
    def test_beatport_unchanged(self):
        self.assertEqual(self.get('/health')['version'],h.VERSION); self.assertEqual(self.get('/track/20001')['tracks'][0]['isrc'],'TEST00000001')

class InstallerTests(unittest.TestCase):
    def test_all_sources_settings_and_custom_port(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); b.build(19876,p)
            self.assertEqual(len(list(p.glob('*.src'))),10)
            self.assertEqual(len(list(p.glob('*.inc'))),6)
            for f in p.glob('*.src'):
                inc=next(l.split('=',1)[1] for l in f.read_text().splitlines() if l.startswith('[Include]='))
                self.assertTrue((p/inc).exists()); t=(p/inc).read_text()
                self.assertIn('[ParserScriptAlbum]',t); self.assertNotIn(':9787/',f.read_text()+t)
                self.assertIn('127.0.0.1:19876',f.read_text()+t)
                setting=next(l.split('=',1)[1] for l in t.splitlines() if l.startswith('[Settings]='))
                self.assertTrue((p/setting).exists())
                keys={x['key'] for x in json.loads((p/setting).read_text(encoding='utf-8-sig'))['settings'] if 'key' in x}
                import re
                self.assertTrue(set(re.findall(r'IfVar "([^"]+)"',t))<=keys)
    def test_upgrade_existing_bandcamp_preserves_auth_and_symlink(self):
        with tempfile.TemporaryDirectory() as td,contextlib.ExitStack() as stack,contextlib.redirect_stdout(io.StringIO()):
            root=Path(td); target=root/'external'; target.mkdir(); alias=root/'data/sources'; alias.parent.mkdir(); alias.symlink_to(target,target_is_directory=True)
            app=root/'app'; config=root/'config'; config.mkdir(); old_config=b'{"username":"fixture","auth_mode":"token"}'; (config/'config.json').write_bytes(old_config)
            for key,val in {'APP':app,'CONFIG':config,'STATE':config/'installation.json','UNITS':root/'units','HELPER':app/'beatport_helper.py'}.items(): stack.enter_context(patch.object(m,key,val))
            for key in ('require_session','require_dependencies','ctl','health','run'): stack.enter_context(patch.object(m,key))
            with socket.socket() as sock: sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
            keep=target/'&Bandcamp#ParserScriptAlbum.inc'; keep.write_bytes(b'custom'); unrelated=target/'other.src'; unrelated.write_text('keep')
            m.STATE.write_text(json.dumps({'version':'1.2.0-ubuntu.3','port':port,'sources_dir':str(target),'files':{keep.name:m.digest(b'old')}}))
            m.install(Namespace(sources_dir=str(alias),wine_prefix=None,port=None,skip_login=True,relogin=False)); m.run.assert_not_called()
            self.assertEqual(keep.read_bytes(),b'custom'); self.assertEqual((config/'config.json').read_bytes(),old_config); self.assertTrue(alias.is_symlink())
            self.assertEqual(len(list(target.glob('&Traxsource*.src'))),8); self.assertEqual(len(list(target.glob('&SoundCloud*.src'))),2)
            for name in ('public_music.py','soundcloud_helper.py','traxsource_helper.py'): self.assertTrue((app/name).exists())
            m.uninstall(Namespace(keep_credentials=True,purge_credentials=False)); self.assertTrue(alias.is_symlink()); self.assertTrue(keep.exists()); self.assertTrue(unrelated.exists()); self.assertFalse(list(target.glob('&Traxsource*.src')))
            self.assertEqual((config/'config.json').read_bytes(),old_config)

if __name__=='__main__': unittest.main()
