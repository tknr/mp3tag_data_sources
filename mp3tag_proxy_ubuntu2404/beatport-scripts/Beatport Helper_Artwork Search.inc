# ----------------------------------------------------------------------------
#  Beatport Helper (Ubuntu/Wine, API v4) v1.2.0-ubuntu.3
#  Reads Beatport data through the local Beatport Helper service, which uses
#  Beatport's official API (api.beatport.com/v4) with your own Beatport login.
#  The helper must be running: see README.md (install.sh sets it up).
#  Written from scratch for personal use; field set and options inspired by
#  stevehero's Beatport v6 scripts (no code taken from them).
# ----------------------------------------------------------------------------

[Name]=Beatport Helper (Ubuntu/Wine, API v4) v1.2.0-ubuntu.3
[BasedOn]=https://www.beatport.com
[MinAppVersionWin]=3.26
[Settings]=Beatport Helper#~USER SETTINGS.settings
[Encoding]=url-utf-8
[IndexUrl]=http://127.0.0.1:9787/search/releases?q=
[AlbumUrl]=
[WordSeparator]=+
[IndexFormat]=%_coverurl%|% ↓ EXCL%|% ↓ RELEASE ID%|% ↓ TRACKS%|% ↓ LABEL%|% ↓ RELEASED%|% ↓ CATALOG%|% ↓ RELEASE%|% ↓ ARTIST/S%|% ↓ GENRE/S%|%_url%

[ParserScriptIndex]=...
Replace "|" "$verticalBar()"
json "ON" "current"
json_foreach "results"
json_select "cover_thumb"
SayRest
Say "|"
json_select "exclusive_icon"
SayRest
Say "|"
json_select "id"
SayRest
Say "|"
json_select "track_count"
SayRest
Say "|"
json_select "label"
SayRest
Say "|"
json_select "date"
SayRest
Say "|"
json_select "catalog"
SayRest
Say "|"
json_select "name"
SayRest
Say "|"
json_select "artists"
SayRest
Say "|"
json_select "genres"
SayRest
Say "|"
Say "http://127.0.0.1:9787/release/"
json_select "id"
SayRest
SayNewline
json_foreach_end

[ParserScriptAlbum]=...
json "ON" "current"
json_select_object "release"
IfVar "BpHCoverSize" "Original upload"
OutputTo "COVERURL"
json_select "cover_url"
SayRest
Else
OutputTo "COVERURL"
json_select "cover_1400"
SayRest
Endif
json_unselect_object
