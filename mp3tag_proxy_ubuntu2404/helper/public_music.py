"""Public metadata transport and small HTML tree (standard library only).
No credentials, browser impersonation, arbitrary proxy, or challenge solving.
"""
from html.parser import HTMLParser
import re
import urllib.parse as u
import urllib.request as r
import urllib.error
import threading
import time


class MusicError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def clean(value):
    return ' '.join(str(value).split()) if isinstance(value, (str, int, float)) else ''


def checked_url(value, hosts):
    if not isinstance(value, str) or len(value) > 4096 or re.search(r'[\x00-\x20\x7f\\]', value):
        raise MusicError('Invalid public URL', 400)
    try:
        p = u.urlsplit(value)
        if p.scheme not in ('http', 'https') or p.hostname not in hosts or p.netloc.lower() != p.hostname:
            raise ValueError()
        if re.search(r'[\x00-\x20\x7f\\]', u.unquote(p.path)):
            raise ValueError()
    except ValueError:
        raise MusicError('URL must use the expected public site hostname', 400) from None
    return u.urlunsplit(('https', p.hostname, p.path or '/', p.query, ''))


def artwork(value, base, suffixes):
    if not isinstance(value, str) or not value:
        return ''
    try:
        url = u.urljoin(base, value)
        p = u.urlsplit(url)
        host = p.hostname or ''
        if p.scheme not in ('http', 'https') or p.netloc.lower() != host or not any(host == s or host.endswith('.'+s) for s in suffixes):
            return ''
        return u.urlunsplit(('https', host, p.path, p.query, ''))
    except ValueError:
        return ''


class Redirect(r.HTTPRedirectHandler):
    def __init__(self, validate):
        self.validate = validate
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, self.validate(newurl))


class PublicFetcher:
    def __init__(self, name, validate):
        self.name, self.validate = name, validate
        self.lock = threading.Lock()
        self.cache = {}
        self.last = 0.0
        self.opener = r.build_opener(Redirect(validate))
    def __call__(self, url):
        url = self.validate(url)
        with self.lock:
            now = time.monotonic()
            if url in self.cache and now - self.cache[url][0] < 120:
                return self.cache[url][1]
            time.sleep(max(0, 0.8-(now-self.last)))
            self.last = time.monotonic()
            req = r.Request(url, headers={'User-Agent': 'Mp3tagUbuntuHelper/1.2 (personal metadata lookup)', 'Accept': 'text/html,application/xhtml+xml'})
            try:
                with self.opener.open(req, timeout=25) as resp:
                    self.validate(resp.geturl())
                    body = resp.read(8*1024*1024+1)
                    if len(body) > 8*1024*1024:
                        raise MusicError(f'{self.name}: response too large')
                    html = body.decode(resp.headers.get_content_charset() or 'utf-8', errors='replace')
            except urllib.error.HTTPError as exc:
                message = f'{self.name}: upstream HTTP {exc.code}'
                if exc.code in (401, 403, 429):
                    message += '; access denied or rate limited; open the site normally and check access'
                raise MusicError(message, exc.code if exc.code in (401, 403, 404, 429) else 502) from None
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise MusicError(f'{self.name}: network error ({type(exc).__name__})') from None
            if re.search(r'<title[^>]*>\s*(?:Just a moment|Access denied|Attention required)', html, re.I):
                raise MusicError(f'{self.name}: access challenge returned instead of public metadata', 403)
            if len(self.cache) >= 32:
                self.cache.pop(next(iter(self.cache)))
            self.cache[url] = (time.monotonic(), html)
            return html


class Node:
    def __init__(self, tag='', attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []
    def has(self, cls):
        return cls in (self.attrs.get('class') or '').split()
    def walk(self):
        for c in self.children:
            if isinstance(c, Node):
                yield c
                yield from c.walk()
    def text(self):
        return ''.join(c.text() if isinstance(c, Node) else c for c in self.children)
    def find(self, pred):
        return next((n for n in self.walk() if pred(n)), None)


class Tree(HTMLParser):
    VOID = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.stack = [self.root]
        self.feed(html)
        self.close()
    def handle_starttag(self, tag, attrs):
        if tag in ('li','p','td','th','tr') and self.stack[-1].tag == tag:
            self.stack.pop()
        n = Node(tag, attrs)
        self.stack[-1].children.append(n)
        if tag not in self.VOID:
            self.stack.append(n)
    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag, attrs))
    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break
    def handle_data(self, data):
        self.stack[-1].children.append(data)


def node_text(n):
    return clean(n.text()) if n else ''


def cls(n, name):
    return n.find(lambda x: x.has(name))


def meta(n, key):
    x = n.find(lambda x: x.tag == 'meta' and (x.attrs.get('property') == key or x.attrs.get('name') == key))
    return (x.attrs.get('content') or '') if x else ''


def dates(value):
    match = re.search(r'\b(\d{4})[-/](\d{2})[-/](\d{2})(?!\d)', clean(value))
    if not match:
        return {'date':'', 'year':'', 'date_dmy':'', 'releasetime':''}
    y,m,d = match.groups()
    return {'date':f'{y}-{m}-{d}', 'year':y, 'date_dmy':f'{d}-{m}-{y}', 'releasetime':f'{y}-{m}-{d}T00:00:00Z'}


def query(value):
    value = clean(value)
    if not value or len(value) > 300:
        raise MusicError('Enter a search query of 1 to 300 characters', 400)
    return value
