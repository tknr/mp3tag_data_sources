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
[IndexUrl]=http://127.0.0.1:9787/search/tracks?q=
[AlbumUrl]=
[WordSeparator]=+
[IndexFormat]=%_coverurl%|% ↓ LENGTH%|% ↓ BPM%|% ↓ KEY%|% ↓ TRACK ID%|% ↓ LABEL%|% ↓ RELEASED%|% ↓ TITLE%|% ↓ RELEASE%|% ↓ ARTIST/S%|% ↓ REMIXER/S%|% ↓ GENRE%|% ↓ ISRC%|%_url%

[ParserScriptIndex]=...
Replace "|" "$verticalBar()"
json "ON" "current"
json_foreach "results"
json_select "cover_thumb"
SayRest
Say "|"
json_select "length"
SayRest
Say "|"
json_select "bpm"
SayRest
Say "|"
json_select "key_camelot"
SayRest
Say "|"
json_select "id"
SayRest
Say "|"
json_select "label"
SayRest
Say "|"
json_select "date"
SayRest
Say "|"
json_select "title_full"
SayRest
Say "|"
json_select "release_name"
SayRest
Say "|"
json_select "artists"
SayRest
Say "|"
json_select "remixers"
SayRest
Say "|"
json_select "genre_full"
SayRest
Say "|"
json_select "isrc"
SayRest
Say "|"
Say "http://127.0.0.1:9787/track/"
json_select "id"
SayRest
SayNewline
json_foreach_end

[ParserScriptAlbum]=...
# Keep "|" inside values from splitting fields
Replace "|" "$verticalBar()"

# Featuring style (applied to the raw data, so it affects TITLE and ARTIST)
IfVar "BpHFeatString" "ft."
RegexpReplace "(?i)([\s\(\[])(?:featuring|feat|ft)\.?\s+" "$1ft. "
Endif
IfVar "BpHFeatString" "feat."
RegexpReplace "(?i)([\s\(\[])(?:featuring|feat|ft)\.?\s+" "$1feat. "
Endif
IfVar "BpHFeatString" "featuring"
RegexpReplace "(?i)([\s\(\[])(?:featuring|feat|ft)\.?\s+" "$1featuring "
Endif
IfVar "BpHFeatRemoveBrackets" "true"
RegexpReplace "(?i)[\(\[]((?:ft\.|feat\.|featuring)\s[^\)\]\x22]+)[\)\]]" "$1"
Endif

json "ON" "current"

json_select_object "release"

OutputTo "ALBUM"
json_select "name"
SayRest
IfVar "BpHCatalogInAlbum" "true"
IfVar "BpHCatalogNoLabel" "true"
json_select "catalog_nolabel"
Else
json_select "catalog"
Endif
IfNot ""
Say " ["
SayRest
Say "]"
Endif
Endif

OutputTo "ALBUMARTIST"
json_select "is_va"
If "1"
IfVar "BpHVAName" "VA"
Say "VA"
Endif
IfVar "BpHVAName" "Various Artists"
Say "Various Artists"
Endif
IfVar "BpHVAName" "(leave empty)"
Say ""
Endif
OutputTo "COMPILATION"
Say "1"
Else
IfVar "BpHFeatString" "Artist A, Artist B (no feat.)"
json_select "artists_comma"
Else
json_select "artists"
Endif
SayRest
OutputTo "COMPILATION"
Say "0"
Endif

IfVar "BpHCatalogField" "CATALOGNUMBER"
OutputTo "CATALOGNUMBER"
IfVar "BpHCatalogNoLabel" "true"
json_select "catalog_nolabel"
Else
json_select "catalog"
Endif
SayRest
Else
OutputTo "CATALOG #"
IfVar "BpHCatalogNoLabel" "true"
json_select "catalog_nolabel"
Else
json_select "catalog"
Endif
SayRest
Endif
IfVar "BpHCatalogField" "both"
OutputTo "CATALOGNUMBER"
IfVar "BpHCatalogNoLabel" "true"
json_select "catalog_nolabel"
Else
json_select "catalog"
Endif
SayRest
Endif

OutputTo "PUBLISHER"
json_select "label"
SayRest

OutputTo "UPC"
json_select "upc"
SayRest

OutputTo "DATE"
IfVar "BpHDateFormat" "MMDD"
json_select "date_mmdd"
SayRest
Endif
IfVar "BpHDateFormat" "DDMM"
json_select "date_ddmm"
SayRest
Endif
IfVar "BpHDateFormat" "YYYY-MM-DD"
json_select "date"
SayRest
Endif

OutputTo "YEAR"
IfVar "BpHYearFormat" "YYYY"
json_select "year"
SayRest
Endif
IfVar "BpHYearFormat" "DD-MM-YYYY"
json_select "date_dmy"
SayRest
Endif
IfVar "BpHYearFormat" "YYYY-MM-DD"
json_select "date"
SayRest
Endif

OutputTo "TOTALTRACKS"
IfVar "BpHTotalPadding" "true"
json_select "track_count_padded"
Else
json_select "track_count"
Endif
SayRest

IfVar "BpHCoverSize" "1400x1400"
OutputTo "COVERURL"
json_select "cover_1400"
SayRest
Endif
IfVar "BpHCoverSize" "Original upload"
OutputTo "COVERURL"
json_select "cover_url"
SayRest
Endif

IfVar "BpHWriteBeatportFields" "true"
OutputTo "BEATPORT_RELEASE_ID"
json_select "id"
SayRest
OutputTo "WWW"
json_select "url"
SayRest
OutputTo "BEATPORT_LABEL_URL"
json_select "label_url"
SayRest
Endif

IfVar "BpHWriteExtras" "true"
OutputTo "RELEASETIME"
json_select "date"
IfNot ""
SayRest
Say "T00:00:00Z"
Endif
OutputTo "DISCNUMBER"
Say "1"
OutputTo "DISCTOTAL"
Say "1"
OutputTo "MEDIATYPE"
Say "BEATPORT STORE"
OutputTo "MEDIATYPE_ORIGINAL"
Say "WEB"
OutputTo "STYLE"
Say "Electronic"
Endif

json_unselect_object

json_foreach "tracks"

OutputTo "ARTIST"
IfVar "BpHFeatString" "Artist A, Artist B (no feat.)"
json_select "artists_comma"
Else
json_select "artists"
Endif
SayRest
Say "|"

OutputTo "TITLE"
IfVar "BpHFeatString" "Artist A, Artist B (no feat.)"
IfVar "BpHOriginalMixRemove" "true"
json_select "title_nofeat_no_original"
Else
json_select "title_nofeat_full"
Endif
Else
IfVar "BpHOriginalMixRemove" "true"
json_select "title_no_original"
Else
json_select "title_full"
Endif
Endif
SayRest
Say "|"

OutputTo "MIXARTIST"
IfVar "BpHFeatString" "Artist A, Artist B (no feat.)"
json_select "remixers_comma"
Else
json_select "remixers"
Endif
SayRest
Say "|"

OutputTo "GENRE"
IfVar "BpHGenreFormat" "Genre only"
json_select "genre"
Endif
IfVar "BpHGenreFormat" "Genre / Sub-genre"
json_select "genre_full"
Endif
IfVar "BpHGenreFormat" "Sub-genre if present, else Genre"
json_select "sub_genre"
If ""
json_select "genre"
Endif
Endif
IfVar "BpHGenreRename" "true"
RegexpReplace "\b(Deep|Electro|Minimal|Progressive|Tech) House\b" "House $1"
Endif
SayRest
Say "|"

OutputTo "BPM"
json_select "bpm"
SayRest
Say "|"

OutputTo "INITIALKEY"
IfVar "BpHKeyFormat" "Camelot"
json_select "key_camelot"
Endif
IfVar "BpHKeyFormat" "Camelot padded"
json_select "key_camelot_padded"
Endif
IfVar "BpHKeyFormat" "Musical"
json_select "key_musical"
Endif
IfVar "BpHKeyFormat" "Musical short"
json_select "key_musical_short"
Endif
IfVar "BpHKeyFormat" "Open Key"
json_select "key_open"
Endif
SayRest
Say "|"

OutputTo "ISRC"
json_select "isrc"
SayRest
Say "|"

OutputTo "_LENGTH"
json_select "length"
SayRest
Say "|"

OutputTo "TRACK"
IfVar "BpHTrackPadding" "true"
json_select "number_padded"
Else
json_select "number"
Endif
SayRest
IfVar "BpHTrackAppendTotal" "true"
Say "/"
SayOutput "TOTALTRACKS"
Endif
Say "|"

IfVar "BpHWriteBeatportFields" "true"
OutputTo "BEATPORT_TRACK_ID"
json_select "id"
SayRest
Say "|"
OutputTo "BEATPORT_TRACK_URL"
json_select "url"
SayRest
Say "|"
Endif

OutputTo "TRACKS"
Say "|"

json_foreach_end

# COMMENT = key, one value per track (copied after the loop so it lines up)
IfVar "BpHKeyToComment" "true"
OutputTo "COMMENT"
SayOutput "INITIALKEY"
Endif
