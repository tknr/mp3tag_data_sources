"""Traxsource v3.0 public HTML adapter. No comment/attribute-order dependency."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile
import threading
import time
import urllib.parse as u
from public_music import MusicError, PublicFetcher, checked_url, artwork, clean, dates, query, Tree, node_text, cls, meta

BASE = 'https://www.traxsource.com'
HOSTS = {'traxsource.com','www.traxsource.com'}


def item_url(kind, ident):
    if kind not in ('track','title') or not re.fullmatch(r'[1-9][0-9]{0,15}',str(ident)):
        raise MusicError('Invalid Traxsource track/title ID',400)
    return f'{BASE}/{kind}/{ident}'


def validate(value):
    p = u.urlsplit(checked_url(value,HOSTS))
    m = re.fullmatch(r'/(track|title)/([1-9][0-9]{0,15})(?:/[A-Za-z0-9_%-]+)?/?',p.path)
    if m:
        # Retain the slug on a canonical redirect; do not forward query parameters.
        return BASE+p.path.rstrip('/')
    if p.path in ('/search/tracks','/search/titles'):
        term = query(u.parse_qs(p.query).get('term',[''])[0])
        return BASE+p.path+'?'+u.urlencode({'term':term})
    raise MusicError('Invalid Traxsource catalog path',400)


def links(n, kind):
    found=[]
    for a in n.walk():
        if a.tag!='a': continue
        try:
            path=u.urlsplit(u.urljoin(BASE,a.attrs.get('href') or '')).path
        except ValueError:
            continue
        if path.startswith('/'+kind+'/'):
            found.append(a)
    return found


def link_id(a, kind):
    if a is None:
        return ''
    try:
        p = u.urlsplit(checked_url(u.urljoin(BASE,a.attrs.get('href') or ''),HOSTS))
        m = re.match(r'/'+kind+r'/([1-9][0-9]{0,15})(?:/|$)',p.path)
        return m.group(1) if m else ''
    except MusicError:
        return ''


def metadata_nodes(n):
    for child in n.children:
        if not hasattr(child,'tag') or child.has('trk-row') or child.has('grid-item'):
            continue
        yield child
        yield from metadata_nodes(child)


def people(n, role):
    out=[]
    for a in metadata_nodes(n):
        if a.tag=='a' and a.has('com-'+role):
            s=node_text(a)
            if s and s not in out:
                out.append(s)
    return ', '.join(out)


def field(n, name):
    return node_text(cls(n,name))


def mix_title(title,mix):
    mix=clean(mix)
    mix={'Main Mix':'Original Mix','Original Vocal Mix':'Original Mix','Extended Version':'Extended Mix','rework':'Remix'}.get(mix,mix)
    return f'{title} ({mix})' if mix else title


def version_parts(n):
    v=cls(n,'version')
    duration=cls(v,'duration') if v else cls(n,'duration')
    length=node_text(duration).strip('() ')
    mix=node_text(v)
    if duration:
        mix=mix.removesuffix(node_text(duration)).strip()
    return mix,length


def track_rows(root,port):
    rows=[]; seen=set()
    for row in root.walk():
        if not row.has('trk-row'):
            continue
        ident=row.attrs.get('data-trid') or ''
        if not re.fullmatch(r'[1-9][0-9]{0,15}',ident) or ident in seen:
            continue
        a=next((a for a in links(row,'track') if link_id(a,'track')==ident and node_text(a)),None)
        title=node_text(a)
        if not title:
            continue
        mix,length=version_parts(row)
        genre=field(row,'genre') or node_text(next(iter(links(row,'genre')),None))
        rows.append(dict(dates(field(row,'r-date')),track_id=ident,title=mix_title(title,mix),artists=people(row,'artists'),remixers=people(row,'remixers'),length=length,genre=genre,url=item_url('track',ident),local_url=f'http://127.0.0.1:{port}/traxsource/track/{ident}'))
        seen.add(ident)
        if len(rows)>=99: break
    return rows


def release_rows(root,port):
    rows=[]; seen=set()
    for row in root.walk():
        if not row.has('grid-item'):
            continue
        ident=row.attrs.get('data-tid') or ''
        if not re.fullmatch(r'[1-9][0-9]{0,15}',ident) or ident in seen:
            continue
        a=next((a for a in links(row,'title') if link_id(a,'title')==ident and node_text(a)),None)
        title=node_text(a)
        if not title: continue
        artists=people(row,'artists')
        if not artists:
            artists=', '.join(dict.fromkeys(node_text(a) for a in links(row,'artist') if node_text(a)))
        label=field(row,'com-label') or node_text(next(iter(links(row,'label')),None))
        rows.append(dict(title_id=ident,album=title,artists=artists,label=label,url=item_url('title',ident),local_url=f'http://127.0.0.1:{port}/traxsource/title/{ident}'))
        seen.add(ident)
        if len(rows)>=99: break
    return rows


def detail_table(root):
    out={}
    for tr in root.walk():
        if tr.tag!='tr': continue
        tds=[c for c in tr.children if getattr(c,'tag','') in ('td','th')]
        if len(tds)>=2 and tds[1].has('det'):
            out[node_text(tds[0]).lower().rstrip(':')]=node_text(tds[1])
    return out


def canonical_id(root,kind):
    url=meta(root,'og:url')
    try:
        m=re.match(r'/'+kind+r'/([1-9][0-9]{0,15})(?:/|$)',u.urlsplit(checked_url(url,HOSTS)).path)
        return m.group(1) if m else ''
    except MusicError:
        return ''


def title_heading(root,kind):
    head=cls(root,'page-head') or root
    return node_text(head.find(lambda n:n.tag=='h1' and n.has(kind)))


def image(root):
    img=meta(root,'og:image')
    container=cls(root,'tr-image')
    if container:
        im=container.find(lambda n:n.tag=='img' and n.attrs.get('src'))
        if im: img=im.attrs['src']
    return artwork(img,BASE,('traxsource.com','traxsource.net'))


def normalize_track(root,ident):
    hidden=root.find(lambda n:n.tag=='input' and n.attrs.get('id')=='tpTrid')
    actual=(hidden.attrs.get('value','') if hidden else '') or canonical_id(root,'track')
    title=title_heading(root,'title')
    if actual!=ident or not title:
        raise MusicError('Traxsource: expected track ID/title not found (layout changed or unavailable)')
    detail=detail_table(root)
    release=cls(root,'ttl-info')
    a=next(iter(links(release,'title')),None) if release else None
    rid=link_id(a,'title')
    if not rid:
        for node in root.walk():
            cart=node.attrs.get('data-cart') or ''
            m=re.search(r'\btitle_id["\']?\s*:\s*(\d+)\s*,\s*["\']?track_id["\']?\s*:\s*'+re.escape(ident)+r'\b',cart)
            if m: rid=m.group(1); break
    head=cls(root,'page-head') or root
    artists=people(head,'artists') or people(root,'artists')
    return dict(dates(detail.get('released')),title=mix_title(title,title_heading(root,'version')),artists=artists,albumartist=artists,remixers=people(head,'remixers') or people(root,'remixers'),album=clean(a.attrs.get('title')) or node_text(a) if a else '',label=detail.get('label',''),genre=detail.get('genre',''),length=detail.get('length',''),bpm=detail.get('bpm',''),key=detail.get('key',''),cover=image(root),track_id=ident,title_id=rid,url=item_url('track',ident),comment='Tagged with Traxsource by Jordi & Claude v3.0')


def normalize_release(root,ident):
    n=root.find(lambda n:n.attrs.get('id')=='ttlPageCont')
    actual=(n.attrs.get('data-tid','') if n else '') or canonical_id(root,'title')
    title=title_heading(root,'title')
    if actual!=ident or not title:
        raise MusicError('Traxsource: expected release ID/title not found (layout changed or unavailable)')
    area=cls(root,'page-head') or root
    cat=field(area,'cat-rdate') or field(root,'cat-rdate')
    catalog=cat.split('|',1)[0].strip() if '|' in cat else ''
    # Scope artist names to release header, never the entire track list.
    return dict(dates(cat),album=title,albumartist=people(area,'artists') or people(root,'artists'),label=field(area,'com-label') or field(root,'com-label'),catalog=catalog,title_id=ident,cover=image(root),url=item_url('title',ident),comment='Tagged with Traxsource by Jordi & Claude v3.0')


MAX_HTML = 8 * 1024 * 1024
MAX_BROWSER_REQUEST = MAX_HTML + 65536
BROWSER_TOKEN_NAME = 'traxsource-browser-token'


def browser_token_path():
    return Path.home() / '.config/beatport-helper' / BROWSER_TOKEN_NAME


def read_browser_token(path=None):
    path = browser_token_path() if path is None else Path(path)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'r', encoding='ascii') as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError('insecure token file')
            value = f.read(128).strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}', value):
            raise ValueError('invalid token')
        return value
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise MusicError('Traxsource: invalid local pairing token file; revoke and pair again', 500) from exc


def create_browser_token(rotate=False, path=None):
    path = browser_token_path() if path is None else Path(path)
    if not rotate:
        existing = read_browser_token(path)
        if existing is not None:
            return existing
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.parent.stat().st_uid != os.getuid():
        raise MusicError('Traxsource: invalid token directory', 500)
    path.parent.chmod(0o700)
    value = secrets.token_urlsafe(32)
    fd, tmp = tempfile.mkstemp(prefix='.browser-token-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='ascii') as f:
            f.write(value + '\n')
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return value


def browser_token_matches(header):
    value = read_browser_token()
    return bool(value and re.fullmatch(r'Bearer [A-Za-z0-9_-]{43}', header or '')
                and hmac.compare_digest(value, header[7:]))


def import_browser_page(store, payload):
    if not isinstance(payload, dict) or set(payload) != {'url', 'html'}:
        raise MusicError('Traxsource: expected url and html fields', 400)
    url, html = payload['url'], payload['html']
    if not isinstance(url, str) or not url.startswith('https://') or not isinstance(html, str):
        raise MusicError('Traxsource: expected HTTPS catalog URL and HTML', 400)
    if not html or len(html.encode('utf-8')) > MAX_HTML:
        raise MusicError('Traxsource: empty page or page exceeds 8 MiB', 413)
    key = snapshot_key(url)
    data = store.save(key, html)
    # Never return the captured HTML or any authentication information.
    if 'results' in data:
        return {'ok': True, 'url': key, 'count': len(data['results']), 'kind': 'search'}
    return {'ok': True, 'url': key, 'name': data.get('title') or data.get('album'), 'kind': 'detail'}


def search_url(kind, value):
    if kind not in ('tracks', 'titles'):
        raise MusicError('Invalid Traxsource search type', 400)
    return BASE + '/search/' + kind + '?' + u.urlencode({'term': query(value)})


def snapshot_key(value):
    """Key by the exact search or numeric detail ID, not a changing slug."""
    p = u.urlsplit(validate(value))
    if p.path.startswith('/search/'):
        return search_url(p.path.rsplit('/', 1)[1], u.parse_qs(p.query)['term'][0])
    _, kind, ident, *_ = p.path.split('/')
    return item_url(kind, ident)


def parse_snapshot(url, html, port=9787):
    p = u.urlsplit(snapshot_key(url))
    root = Tree(html).root
    title = node_text(root.find(lambda n: n.tag == 'title'))
    if re.match(r'^(Just a moment|Access denied|Attention required|Forbidden|Request blocked)', title, re.I):
        raise MusicError('Traxsource: saved file is an access error, not catalog metadata', 403)
    if p.path.startswith('/search/'):
        kind = p.path.rsplit('/', 1)[1]
        rows = track_rows(root, port) if kind == 'tracks' else release_rows(root, port)
        if not rows:
            raise MusicError('Traxsource: no matching public results or page layout changed', 404)
        return {'results': rows}
    _, kind, ident = p.path.split('/')
    return normalize_track(root, ident) if kind == 'track' else normalize_release(root, ident)


class SnapshotStore:
    """Explicit local imports only; keep normalized metadata, not HTML or cookies."""
    def __init__(self, directory=None):
        self.directory = Path(directory) if directory is not None else Path.home() / '.cache/beatport-helper/traxsource-imports'

    def path(self, url):
        return self.directory / (hashlib.sha256(snapshot_key(url).encode()).hexdigest() + '.json')

    def save(self, url, html):
        key = snapshot_key(url)
        data = parse_snapshot(key, html)
        for row in data.get('results', []):
            row.pop('local_url', None)
        record = {'url': key, 'saved_at': int(time.time()), 'data': data}
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.directory.is_symlink():
            raise MusicError('Traxsource: import directory must not be a symlink', 400)
        self.directory.chmod(0o700)
        fd, tmp = tempfile.mkstemp(prefix='.import-', dir=self.directory)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(record, f, ensure_ascii=False)
            os.replace(tmp, self.path(key))
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        return data

    def load(self, url, port=9787):
        key = snapshot_key(url)
        path = self.path(key)
        try:
            if path.is_symlink():
                raise MusicError('Traxsource: invalid local import file', 500)
            with path.open('rb') as f:
                raw = f.read(MAX_HTML + 1)
            if len(raw) > MAX_HTML:
                raise ValueError('import too large')
            record = json.loads(raw)
            if record['url'] != key or not isinstance(record['data'], dict):
                raise ValueError('import does not match requested URL')
            data = record['data']
            if '/search/' in key:
                is_track = '/search/tracks?' in key
                kind, field = ('track', 'track_id') if is_track else ('title', 'title_id')
                for row in data['results']:
                    ident = row[field]
                    item_url(kind, ident)
                    row['local_url'] = f'http://127.0.0.1:{port}/traxsource/{kind}/{ident}'
            return data
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise MusicError('Traxsource: invalid local import; import the page again', 500) from exc

    def remove(self, url):
        self.path(url).unlink(missing_ok=True)


class TraxsourceAccessError(MusicError):
    def __init__(self, original, url, retry_after=None):
        super().__init__(str(original) + '; authorized browser import available (see TRAXSOURCE-FIREFOX.md)', original.status)
        self.browser_url = snapshot_key(url)
        self.retry_after = retry_after


class TraxsourceClient:
    def __init__(self, fetch=None, store=None, clock=time.monotonic):
        self.fetch = fetch if fetch is not None else PublicFetcher('Traxsource', validate)
        self.store = store if store is not None else (SnapshotStore() if fetch is None else None)
        self.clock = clock
        self.lock = threading.Lock()
        self.denied_until = {}

    def _get(self, url, port=9787):
        # Imports are deliberately preferred to network requests, even during a cooldown.
        if self.store is not None:
            saved = self.store.load(url, port)
            if saved is not None:
                return saved
        p = u.urlsplit(url)
        group = p.path if p.path.startswith('/search/') else '/' + p.path.split('/')[1]
        with self.lock:
            deadline, status = self.denied_until.get(group, (0, 403))
            remaining = deadline - self.clock()
            if remaining > 0:
                raise TraxsourceAccessError(MusicError('Traxsource: previous upstream HTTP %d; retry paused' % status, status), url, max(1, int(remaining + 0.999)))
            try:
                html = self.fetch(url)
                return parse_snapshot(url, html, port)
            except MusicError as exc:
                if exc.status in (401, 403, 429):
                    delay = 300 if exc.status == 429 else 60
                    self.denied_until[group] = (self.clock() + delay, exc.status)
                    raise TraxsourceAccessError(exc, url, delay) from None
                raise

    def search(self, kind, value, port):
        return self._get(search_url(kind, value), port)

    def page(self, kind, ident):
        return self._get(item_url(kind, ident))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Import Traxsource pages you are authorized to save, entirely offline.')
    sub = parser.add_subparsers(dest='command', required=True)
    imp = sub.add_parser('import-html', help='read an HTML-only file saved in your browser')
    imp.add_argument('url', help='exact catalog URL from the browser address bar')
    imp.add_argument('file', type=Path, help='saved HTML file')
    rm = sub.add_parser('remove-import', help='delete the saved metadata for this URL; re-enable online lookup')
    rm.add_argument('url')
    pair = sub.add_parser('browser-token', help='create or display local Firefox pairing token; never share it')
    pair.add_argument('--rotate', action='store_true', help='replace existing pairing token')
    sub.add_parser('browser-revoke', help='disable Firefox imports and invalidate the token')
    args = parser.parse_args(argv)
    try:
        if args.command == 'browser-token':
            print(create_browser_token(args.rotate))
            return 0
        if args.command == 'browser-revoke':
            browser_token_path().unlink(missing_ok=True)
            print('Browser pairing revoked.')
            return 0
        store = SnapshotStore()
        if args.command == 'remove-import':
            store.remove(args.url)
            print('Removed import:', snapshot_key(args.url))
            return 0
        key = snapshot_key(args.url)
        if not stat.S_ISREG(args.file.stat().st_mode):
            raise MusicError('Please select a regular HTML file', 400)
        with args.file.open('rb') as f:
            raw = f.read(MAX_HTML + 1)
        if len(raw) > MAX_HTML:
            raise MusicError('Saved page exceeds the 8 MiB limit', 400)
        data = store.save(key, raw.decode('utf-8-sig', errors='replace'))
        if 'results' in data:
            print(f"Imported {len(data['results'])} search results. Import the selected item's detail page as well if online lookup is denied.")
        else:
            print('Imported:', data.get('title') or data.get('album'))
        print('URL:', key)
        print('Stored normalized metadata only:', store.path(key))
        return 0
    except (MusicError, OSError, ValueError, RecursionError) as exc:
        print('Error:', exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
