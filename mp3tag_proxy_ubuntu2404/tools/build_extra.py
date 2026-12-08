#!/usr/bin/env python3
"""Build SoundCloud/Traxsource Mp3tag Web Sources from the supplied source names/settings."""
from pathlib import Path
import argparse

ROOT = Path(__file__).resolve().parent.parent
SC = 'SoundCloud WS V2.28.inc'
TS = 'Traxsource by Jordi & Claude#'
HEADER = '# Ubuntu/Wine integration. Original credits and settings retained; see original README.\n'


def write(out,name,text):
    (out/name).write_text(HEADER+text, encoding='utf-8')


def index(fields):
    return '[ParserScriptIndex]=...\nReplace "|" "$verticalBar()"\njson "ON" "current"\njson_foreach "results"\n'+ '\nSay "|"\n'.join(f'json_select "{key}"\nSayRest' for key in fields)+'\nSayNewline\njson_foreach_end\n'


def tag(field,key,setting=None,value='true'):
    body=f'json_select "{key}"\nIfNot ""\nOutputTo "{field}"\nSayRest\nEndIf\n'
    return f'IfVar "{setting}" "{value}"\n{body}EndIf\n' if setting else body


def year(toggle,fmt):
    return f'IfVar "{toggle}" "true"\n'+''.join(tag('YEAR',key,fmt,label) for label,key in [('YYYY','year'),('YYYY-MM-DD','date'),('DD-MM-YYYY','date_dmy')])+'EndIf\n'


def album_start():
    return '[ParserScriptAlbum]=...\nReplace "|" "$verticalBar()"\njson "ON" "current"\n'


def sc_album():
    body=album_start()
    for field,key,setting in [('TITLE','title','SettingParseTitle'),('ARTIST','uploader','SettingParseArtist'),('MIXARTIST','uploader','SettingParseMixArtist'),('COVERURL','cover','SettingParseCoverImage'),('PUBLISHER','label','SettingParseLabel'),('WWW','url','SettingParseUrl')]:
        body+=tag(field,key,setting)
    for field,key in [('TAGS','tags'),('COPYRIGHT','copyright'),('WWWPAYMENT','payment'),('COMMENT','description'),('SUBTITLE','subtitle'),('RELEASETIME','date'),('ORIGARTIST','origartist'),('WWWARTIST','artist_url')]:
        body+=tag(field,key)
    for label,key in [('Genre (Top Right)','genre'),('All tags','tags'),('First tag','first_tag')]:
        body+=tag('GENRE',key,'SettingGenreSource',label)
    return body+year('SettingParseYear','SettingFormatYear')


def ts_album(kind):
    body=album_start()
    if kind=='track':
        for field,key,setting in [('TITLE','title','SettingWriteTitle'),('ARTIST','artists','SettingWriteArtist'),('MIXARTIST','remixers','SettingWriteMixArtist'),('BPM','bpm','SettingWriteBpm'),('INITIALKEY','key','SettingWriteKey'),('GENRE','genre','SettingWriteGenre'),('LENGTH','length','SettingWriteLength'),('TRAXSOURCE_TRACKID','track_id','SettingWriteTrackIds')]:
            body+=tag(field,key,setting)
    else:
        body+=tag('CATALOG #','catalog')
    body+=tag('ALBUM','album')+tag('ALBUMARTIST','albumartist')
    for field,key,setting in [('COVERURL','cover','SettingWriteCover'),('PUBLISHER','label','SettingWritePublisher'),('TRAXSOURCE_TITLEID','title_id','SettingWriteTrackIds'),('WWW','url','SettingWriteWww'),('COMMENT','comment','SettingWriteComment'),('RELEASETIME','releasetime','SettingWriteReleasetime')]:
        body+=tag(field,key,setting)
    return body+year('SettingWriteYear','SettingYearFormat')


def build(port,out):
    if not 1024<=port<=65535: raise ValueError('invalid port')
    out=Path(out); out.mkdir(parents=True,exist_ok=True)
    base=f'http://127.0.0.1:{port}'
    sc=ROOT/'soundcloud-original'; ts=ROOT/'traxsource-original'
    for orig in (sc,ts):
        for p in orig.glob('*.settings'):
            (out/p.name).write_bytes(p.read_bytes())
    sc_settings=next(sc.glob('*.settings')).name
    ts_settings=next(ts.glob('*.settings')).name
    for p in sc.glob('*.src'):
        write(out,p.name,p.read_text(encoding='utf-8-sig'))
    write(out,SC,f'''[Name]=SoundCloud WS V2.28 by Jordi & Claude (Ubuntu Helper)
[BasedOn]=https://soundcloud.com
[IndexUrl]={base}/soundcloud/search?q=
[AlbumUrl]=
[WordSeparator]=+
[IndexFormat]=% TITLE %|% UPLOADER %|%_URL%
[Encoding]=url-utf-8
[MinAppVersionWin]=3.33
[MinAppVersionMac]=1.8.4
[Settings]={sc_settings}

'''+index(['title','uploader','local_url'])+'\n'+sc_album())
    # Additional explicit URL entry avoids the artist/title form when pasting a URL.
    direct_sc='SoundCloud WS V2.28 Direct.inc'
    write(out,'&SoundCloud WS V2.28#SoundCloud Direct by &URL.src',f'[SearchBy]=SoundCloud track URL||%www%||{base}/soundcloud/page?url=%s\n[Include]={direct_sc}\n')
    write(out,direct_sc,f'''[Name]=SoundCloud WS V2.28 Direct by URL (Ubuntu Helper)
[BasedOn]=https://soundcloud.com
[AlbumUrl]=
[Encoding]=url-utf-8
[MinAppVersionWin]=3.33
[MinAppVersionMac]=1.8.4
[Settings]={sc_settings}

'''+sc_album())
    for p in ts.glob('*.src'):
        body=p.read_text(encoding='utf-8-sig')
        if 'Direct by ID' in body:
            kind='track' if 'TRACK' in p.name else 'title'
            field='TRAXSOURCE_TRACKID' if kind=='track' else 'TRAXSOURCE_TITLEID'
            old=f'[SearchBy]=$trim(%{field}%)'
            body=body.replace(old,f'[SearchBy]=Traxsource ID||$trim(%{field}%)||{base}/traxsource/{kind}/%s')
        else:
            body='\n'.join('\x5bSearchBy]=Query||'+line.split('=',1)[1]+'||%s' if line.startswith('[SearchBy]=') else line for line in body.splitlines())+'\n'
        write(out,p.name,body)
    for prefix,kind,searchkind,cols,keys in [
        ('TRACK','track','tracks','% RELEASED%|% GENRE%|% LENGTH%|% TRACK ID%|% TITLE (Mix)%|% ARTIST/S%|% REMIXER/S%|%_URL%',['date','genre','length','track_id','title','artists','remixers','local_url']),
        ('RELEASE','title','titles','% TitleID%|% RELEASE%|% ARTIST/S%|% LABEL%|%_URL%',['title_id','album','artists','label','local_url'])]:
        common=f'''[BasedOn]=https://www.traxsource.com
[AlbumUrl]=
[Encoding]=url-utf-8
[MinAppVersionWin]=3.26
[MinAppVersionMac]=1.8.4
[Settings]={ts_settings}
'''
        write(out,TS+prefix+' Search.inc',f'[Name]=Traxsource by Jordi & Claude ({prefix} Search) [v3.0 Ubuntu Helper]\n'+common+f'[IndexUrl]={base}/traxsource/search/{searchkind}?q=\n[WordSeparator]=+\n[IndexFormat]={cols}\n\n'+index(keys)+'\n'+ts_album(kind))
        write(out,TS+prefix+' Direct by ID.inc',f'[Name]=Traxsource by Jordi & Claude ({prefix} Direct) [v3.0 Ubuntu Helper]\n'+common+'\n'+ts_album(kind))


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--port',type=int,default=9787); p.add_argument('--output-dir',type=Path,default=ROOT/'extra-scripts'); a=p.parse_args(); build(a.port,a.output_dir)
