# Ubuntu/Wine integration. Original credits and settings retained; see original README.
[Name]=Traxsource by Jordi & Claude (TRACK Search) [v3.0 Ubuntu Helper]
[BasedOn]=https://www.traxsource.com
[AlbumUrl]=
[Encoding]=url-utf-8
[MinAppVersionWin]=3.26
[MinAppVersionMac]=1.8.4
[Settings]=&Traxsource by Jordi & Claude#USER SETTIN&GS.settings
[IndexUrl]=http://127.0.0.1:9787/traxsource/search/tracks?q=
[WordSeparator]=+
[IndexFormat]=% RELEASED%|% GENRE%|% LENGTH%|% TRACK ID%|% TITLE (Mix)%|% ARTIST/S%|% REMIXER/S%|%_URL%

[ParserScriptIndex]=...
Replace "|" "$verticalBar()"
json "ON" "current"
json_foreach "results"
json_select "date"
SayRest
Say "|"
json_select "genre"
SayRest
Say "|"
json_select "length"
SayRest
Say "|"
json_select "track_id"
SayRest
Say "|"
json_select "title"
SayRest
Say "|"
json_select "artists"
SayRest
Say "|"
json_select "remixers"
SayRest
Say "|"
json_select "local_url"
SayRest
SayNewline
json_foreach_end

[ParserScriptAlbum]=...
Replace "|" "$verticalBar()"
json "ON" "current"
IfVar "SettingWriteTitle" "true"
json_select "title"
IfNot ""
OutputTo "TITLE"
SayRest
EndIf
EndIf
IfVar "SettingWriteArtist" "true"
json_select "artists"
IfNot ""
OutputTo "ARTIST"
SayRest
EndIf
EndIf
IfVar "SettingWriteMixArtist" "true"
json_select "remixers"
IfNot ""
OutputTo "MIXARTIST"
SayRest
EndIf
EndIf
IfVar "SettingWriteBpm" "true"
json_select "bpm"
IfNot ""
OutputTo "BPM"
SayRest
EndIf
EndIf
IfVar "SettingWriteKey" "true"
json_select "key"
IfNot ""
OutputTo "INITIALKEY"
SayRest
EndIf
EndIf
IfVar "SettingWriteGenre" "true"
json_select "genre"
IfNot ""
OutputTo "GENRE"
SayRest
EndIf
EndIf
IfVar "SettingWriteLength" "true"
json_select "length"
IfNot ""
OutputTo "LENGTH"
SayRest
EndIf
EndIf
IfVar "SettingWriteTrackIds" "true"
json_select "track_id"
IfNot ""
OutputTo "TRAXSOURCE_TRACKID"
SayRest
EndIf
EndIf
json_select "album"
IfNot ""
OutputTo "ALBUM"
SayRest
EndIf
json_select "albumartist"
IfNot ""
OutputTo "ALBUMARTIST"
SayRest
EndIf
IfVar "SettingWriteCover" "true"
json_select "cover"
IfNot ""
OutputTo "COVERURL"
SayRest
EndIf
EndIf
IfVar "SettingWritePublisher" "true"
json_select "label"
IfNot ""
OutputTo "PUBLISHER"
SayRest
EndIf
EndIf
IfVar "SettingWriteTrackIds" "true"
json_select "title_id"
IfNot ""
OutputTo "TRAXSOURCE_TITLEID"
SayRest
EndIf
EndIf
IfVar "SettingWriteWww" "true"
json_select "url"
IfNot ""
OutputTo "WWW"
SayRest
EndIf
EndIf
IfVar "SettingWriteComment" "true"
json_select "comment"
IfNot ""
OutputTo "COMMENT"
SayRest
EndIf
EndIf
IfVar "SettingWriteReleasetime" "true"
json_select "releasetime"
IfNot ""
OutputTo "RELEASETIME"
SayRest
EndIf
EndIf
IfVar "SettingWriteYear" "true"
IfVar "SettingYearFormat" "YYYY"
json_select "year"
IfNot ""
OutputTo "YEAR"
SayRest
EndIf
EndIf
IfVar "SettingYearFormat" "YYYY-MM-DD"
json_select "date"
IfNot ""
OutputTo "YEAR"
SayRest
EndIf
EndIf
IfVar "SettingYearFormat" "DD-MM-YYYY"
json_select "date_dmy"
IfNot ""
OutputTo "YEAR"
SayRest
EndIf
EndIf
EndIf
