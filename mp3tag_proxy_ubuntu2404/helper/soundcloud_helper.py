"""SoundCloud v2.28 public web-page metadata, without API credentials."""
import json
import re
import shlex
import urllib.parse as u
from public_music import MusicError, PublicFetcher, checked_url, artwork, clean, dates, query, Tree, node_text

HOSTS = {'soundcloud.com', 'www.soundcloud.com'}
BASE = 'https://soundcloud.com'
RESERVED = {'search','discover','stream','you','settings','upload','stations','charts','pages','terms-of-use','popular','tags','groups','tracks','sets','likes','reposts','albums','following','followers','comments'}


def track_url(value):
    p = u.urlsplit(checked_url(value, HOSTS))
    seg = u.unquote(p.path).strip('/').split('/')
    if len(seg) != 2 or any(not re.fullmatch(r'[A-Za-z0-9_\-]+', s) or s.lower() in RESERVED for s in seg):
        raise MusicError('Use a public SoundCloud track URL: https://soundcloud.com/artist/track',400)
    return BASE + '/' + '/'.join(seg)


def validate(value):
    p = u.urlsplit(checked_url(value, HOSTS))
    if p.path.rstrip('/') in ('/search', '/search/sounds'):
        q = u.parse_qs(p.query).get('q',[''])[0]
        return BASE + p.path.rstrip('/') + '?' + u.urlencode({'q':query(q)})
    return track_url(value)


def hydration(html):
    dec = json.JSONDecoder()
    for match in re.finditer(r'(?:window\.)?__sc_hydration\s*=\s*',html):
        try:
            data, _ = dec.raw_decode(html[match.end():])
        except ValueError:
            continue
        if isinstance(data,list):
            yield from (x for x in data if isinstance(x,dict))


def track_data(html, url):
    for obj in hydration(html):
        d = obj.get('data')
        if not isinstance(d,dict) or not d.get('title'):
            continue
        if d.get('kind') != 'track' and obj.get('hydratable') != 'sound':
            continue
        try:
            if track_url(d.get('permalink_url','')) != url:
                continue
        except MusicError:
            continue
        if d.get('sharing') not in (None,'public'):
            continue
        return d
    raise MusicError('SoundCloud: public track hydration not found (page layout changed or track unavailable)')


def normalize(d, url):
    user = d.get('user') if isinstance(d.get('user'),dict) else {}
    publisher = d.get('publisher_metadata') if isinstance(d.get('publisher_metadata'),dict) else {}
    try:
        tags = shlex.split(clean(d.get('tag_list')))
    except ValueError:
        tags = clean(d.get('tag_list')).split()
    img = artwork(d.get('artwork_url') or user.get('avatar_url'), BASE, ('sndcdn.com',))
    img = re.sub(r'-large(?=\.[a-zA-Z]+(?:\?|$))','-original',img)
    date = dates(d.get('release_date'))
    if not date['date']:
        date = dates(d.get('created_at'))
    name = clean(d.get('title'))
    sub = re.search(r'\(([^()]*)\)\s*$',name)
    artist_url = ''
    try:
        p = u.urlsplit(checked_url(user.get('permalink_url',''),HOSTS))
        if re.fullmatch(r'/[A-Za-z0-9_-]+/?',p.path):
            artist_url = BASE+p.path.rstrip('/')
    except MusicError:
        pass
    desc = d.get('description') if isinstance(d.get('description'),str) else ''
    payment = d.get('purchase_url') if isinstance(d.get('purchase_url'),str) else ''
    try:
        p = u.urlsplit(payment)
        if p.scheme not in ('http','https') or not p.hostname or p.username or p.password:
            payment = ''
    except ValueError:
        payment = ''
    return dict(date, title=name, uploader=clean(user.get('username')), url=url, cover=img, tags=', '.join(tags), first_tag=tags[0] if tags else '', genre=clean(d.get('genre')), label=clean(d.get('label_name')), copyright=clean(d.get('license')), artist_url=artist_url, payment=payment, description=desc, subtitle=sub.group(1) if sub else '', origartist=clean(publisher.get('artist')))


class SoundCloudClient:
    def __init__(self, fetch=None):
        self.fetch = fetch or PublicFetcher('SoundCloud',validate)
    def page(self, value):
        url = track_url(value)
        return normalize(track_data(self.fetch(url),url),url)
    def search(self, value, port):
        value = query(value)
        rows = []
        def add(url,title,uploader):
            if not title or url in {r['url'] for r in rows} or len(rows)>=50:
                return
            rows.append({'url':url,'title':title,'uploader':uploader,'local_url':f'http://127.0.0.1:{port}/soundcloud/page?'+u.urlencode({'url':url})})
        if value.startswith(('https://','http://')):
            d = self.page(value)
            add(d['url'],d['title'],d['uploader'])
        else:
            html = self.fetch(BASE+'/search?'+u.urlencode({'q':value}))
            for obj in hydration(html):
                d = obj.get('data')
                if isinstance(d,dict) and isinstance(d.get('collection'),list):
                    for item in d['collection']:
                        if not isinstance(item,dict) or item.get('kind')!='track' or item.get('sharing') not in (None,'public'):
                            continue
                        try:
                            url = track_url(item.get('permalink_url',''))
                        except MusicError:
                            continue
                        user = item.get('user') or {}
                        add(url,clean(item.get('title')),clean(user.get('username')) if isinstance(user,dict) else '')
            root = Tree(html).root
            for h in root.walk():
                if h.tag not in ('h2','h3'):
                    continue
                a = h.find(lambda n:n.tag=='a' and n.attrs.get('href'))
                if not a:
                    continue
                try:
                    url = track_url(u.urljoin(BASE,a.attrs['href']))
                except MusicError:
                    continue
                add(url,node_text(a),u.urlsplit(url).path.split('/')[1])
            if not rows:
                raise MusicError('SoundCloud: no public track results in HTML; try the exact public track URL',404)
        return {'results':rows}
