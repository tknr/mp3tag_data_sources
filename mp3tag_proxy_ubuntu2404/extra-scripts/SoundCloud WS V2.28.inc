# Ubuntu/Wine integration. Original credits and settings retained; see original README.
[Name]=SoundCloud WS V2.28 by Jordi & Claude (Ubuntu Helper)
[BasedOn]=https://soundcloud.com
[IndexUrl]=http://127.0.0.1:9787/soundcloud/search?q=
[AlbumUrl]=
[WordSeparator]=+
[IndexFormat]=% TITLE %|% UPLOADER %|%_URL%
[Encoding]=url-utf-8
[MinAppVersionWin]=3.33
[MinAppVersionMac]=1.8.4
[Settings]=&SoundCloud WS V2.28#SoundCloud WS V2&SETTINGS.settings

[ParserScriptIndex]=...
Replace "|" "$verticalBar()"
json "ON" "current"
json_foreach "results"
json_select "title"
SayRest
Say "|"
json_select "uploader"
SayRest
Say "|"
json_select "local_url"
SayRest
SayNewline
json_foreach_end

[ParserScriptAlbum]=...
Replace "|" "$verticalBar()"
json "ON" "current"
IfVar "SettingParseTitle" "true"
json_select "title"
IfNot ""
OutputTo "TITLE"
SayRest
EndIf
EndIf
IfVar "SettingParseArtist" "true"
json_select "uploader"
IfNot ""
OutputTo "ARTIST"
SayRest
EndIf
EndIf
IfVar "SettingParseMixArtist" "true"
json_select "uploader"
IfNot ""
OutputTo "MIXARTIST"
SayRest
EndIf
EndIf
IfVar "SettingParseCoverImage" "true"
json_select "cover"
IfNot ""
OutputTo "COVERURL"
SayRest
EndIf
EndIf
IfVar "SettingParseLabel" "true"
json_select "label"
IfNot ""
OutputTo "PUBLISHER"
SayRest
EndIf
EndIf
IfVar "SettingParseUrl" "true"
json_select "url"
IfNot ""
OutputTo "WWW"
SayRest
EndIf
EndIf
json_select "tags"
IfNot ""
OutputTo "TAGS"
SayRest
EndIf
json_select "copyright"
IfNot ""
OutputTo "COPYRIGHT"
SayRest
EndIf
json_select "payment"
IfNot ""
OutputTo "WWWPAYMENT"
SayRest
EndIf
json_select "description"
IfNot ""
OutputTo "COMMENT"
SayRest
EndIf
json_select "subtitle"
IfNot ""
OutputTo "SUBTITLE"
SayRest
EndIf
json_select "date"
IfNot ""
OutputTo "RELEASETIME"
SayRest
EndIf
json_select "origartist"
IfNot ""
OutputTo "ORIGARTIST"
SayRest
EndIf
json_select "artist_url"
IfNot ""
OutputTo "WWWARTIST"
SayRest
EndIf
IfVar "SettingGenreSource" "Genre (Top Right)"
json_select "genre"
IfNot ""
OutputTo "GENRE"
SayRest
EndIf
EndIf
IfVar "SettingGenreSource" "All tags"
json_select "tags"
IfNot ""
OutputTo "GENRE"
SayRest
EndIf
EndIf
IfVar "SettingGenreSource" "First tag"
json_select "first_tag"
IfNot ""
OutputTo "GENRE"
SayRest
EndIf
EndIf
IfVar "SettingParseYear" "true"
IfVar "SettingFormatYear" "YYYY"
json_select "year"
IfNot ""
OutputTo "YEAR"
SayRest
EndIf
EndIf
IfVar "SettingFormatYear" "YYYY-MM-DD"
json_select "date"
IfNot ""
OutputTo "YEAR"
SayRest
EndIf
EndIf
IfVar "SettingFormatYear" "DD-MM-YYYY"
json_select "date_dmy"
IfNot ""
OutputTo "YEAR"
SayRest
EndIf
EndIf
EndIf
