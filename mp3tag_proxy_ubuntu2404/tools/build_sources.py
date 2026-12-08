#!/usr/bin/env python3
"""Generates the Mp3tag tag-source files in ../mp3tag-sources/.

The Mp3tag files share a lot of parser code; keeping it here in one place and
generating the .src/.inc files avoids copy-paste drift. Re-run after editing:

    python3 tools/build_sources.py [--port 9787]
"""
from __future__ import annotations

import argparse
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "beatport-scripts")

VERSION = "1.2.0-ubuntu.6"
GROUP = "Beatport Helper"          # name of the submenu in Mp3tag's Tag Sources menu
NAME = f"Beatport Helper (Ubuntu/Wine, API v4) v{VERSION}"
SETTINGS_FILE = f"{GROUP}#~USER SETTINGS.settings"

HEADER = f"""# ----------------------------------------------------------------------------
#  {NAME}
#  Reads Beatport data through the local Beatport Helper service, which uses
#  Beatport's official API (api.beatport.com/v4) with your own Beatport login.
#  The helper must be running: see README.md (install.sh sets it up).
#  Written from scratch for personal use; field set and options inspired by
#  stevehero's Beatport v6 scripts (no code taken from them).
# ----------------------------------------------------------------------------
"""

# --------------------------------------------------------------------------
# Settings dialog (Mp3tag > Tag Sources > Beatport Helper > ~USER SETTINGS)
# --------------------------------------------------------------------------
SETTINGS = {
    "key": "SettingBeatportHelper",
    "title": "Beatport Helper settings",
    "settings": [
        {"type": "heading", "title": "Title and artists"},
        {"type": "bool", "key": "BpHOriginalMixRemove", "title": "Remove \"(Original Mix)\" from TITLE",
         "description": "Title (Original Mix) => Title. Other mix names are kept. [Default: on]", "default": True},
        {"type": "string", "key": "BpHFeatString", "title": "Featuring string",
         "description": "How \"feat.\" is written in TITLE and ARTIST. 'Artist A, Artist B (no feat.)' puts all artists, including featured ones, comma-separated into ARTIST and removes feat. from TITLE. [Default: feat.]",
         "choices": ["keep as on Beatport", "ft.", "feat.", "featuring", "Artist A, Artist B (no feat.)"], "default": "feat."},
        {"type": "bool", "key": "BpHFeatRemoveBrackets", "title": "Remove brackets around feat.",
         "description": "Title (feat. Artist) => Title feat. Artist [Default: on]", "default": True},
        {"type": "string", "key": "BpHVAName", "title": "ALBUMARTIST for releases with more than 6 artists",
         "description": "Also sets COMPILATION to 1. '(leave empty)' writes no album artist. [Default: VA]",
         "choices": ["VA", "Various Artists", "(leave empty)"], "default": "VA"},

        {"type": "heading", "title": "Key, genre, album"},
        {"type": "string", "key": "BpHKeyFormat", "title": "INITIALKEY format",
         "description": "Camelot 8A, Camelot padded 08A, Musical (A Minor), Musical short (Am), Open Key (1m). [Default: Camelot padded]",
         "choices": ["Camelot", "Camelot padded", "Musical", "Musical short", "Open Key"],
         "default": "Camelot padded"},
        {"type": "bool", "key": "BpHKeyToComment", "title": "Also write the key to COMMENT",
         "description": "Handy for DJ software that shows the comment column. [Default: on]", "default": True},
        {"type": "string", "key": "BpHGenreFormat", "title": "GENRE format",
         "description": "[Default: Genre / Sub-genre]",
         "choices": ["Genre / Sub-genre", "Genre only", "Sub-genre if present, else Genre"],
         "default": "Genre / Sub-genre"},
        {"type": "bool", "key": "BpHGenreRename", "title": "Rename House sub-styles",
         "description": "'Progressive House' => 'House Progressive', 'Tech House' => 'House Tech' (Deep, Electro, Minimal, Progressive, Tech). [Default: on]",
         "default": True},
        {"type": "bool", "key": "BpHCatalogInAlbum", "title": "Append catalog number to ALBUM",
         "description": "Album Name [CAT001] [Default: on]", "default": True},
        {"type": "bool", "key": "BpHCatalogNoLabel", "title": "Remove label name from catalog number",
         "description": "Label Perlon: PERLON037, Perlon 037 or Perlon037 => 037 (case is ignored). Applies to the catalog fields and to ALBUM. [Default: off]",
         "default": False},
        {"type": "string", "key": "BpHCatalogField", "title": "Field for the catalog number",
         "description": "[Default: CATALOG #]", "choices": ["CATALOG #", "CATALOGNUMBER", "both"],
         "default": "CATALOG #"},

        {"type": "heading", "title": "Numbers and dates"},
        {"type": "bool", "key": "BpHTrackPadding", "title": "Pad TRACK with a leading zero",
         "description": "1 => 01 [Default: on]", "default": True},
        {"type": "bool", "key": "BpHTrackAppendTotal", "title": "Write TRACK as track/total",
         "description": "01/10 [Default: on]", "default": True},
        {"type": "bool", "key": "BpHTotalPadding", "title": "Pad TOTALTRACKS with a leading zero",
         "description": "[Default: on]", "default": True},
        {"type": "string", "key": "BpHDateFormat", "title": "DATE format",
         "description": "[Default: YYYY-MM-DD]", "choices": ["YYYY-MM-DD", "MMDD", "DDMM"],
         "default": "YYYY-MM-DD"},
        {"type": "string", "key": "BpHYearFormat", "title": "YEAR format",
         "description": "[Default: YYYY-MM-DD]", "choices": ["YYYY-MM-DD", "DD-MM-YYYY", "YYYY"],
         "default": "YYYY-MM-DD"},

        {"type": "heading", "title": "Artwork and extra fields"},
        {"type": "string", "key": "BpHCoverSize", "title": "Cover art",
         "description": "[Default: 1400x1400]", "choices": ["1400x1400", "Original upload", "No cover"],
         "default": "1400x1400"},
        {"type": "bool", "key": "BpHWriteBeatportFields", "title": "Write BEATPORT_* id and URL fields",
         "description": "BEATPORT_RELEASE_ID, BEATPORT_TRACK_ID, BEATPORT_TRACK_URL, BEATPORT_LABEL_URL, WWW. Needed for the 'Direct by ID/URL' lookups later. [Default: on]",
         "default": True},
        {"type": "bool", "key": "BpHWriteExtras", "title": "Write MEDIATYPE, RELEASETIME, DISCNUMBER, DISCTOTAL, STYLE",
         "description": "Same extra fields the old v6 scripts wrote. [Default: on]", "default": True},
    ],
}

# --------------------------------------------------------------------------
# Parser building blocks
# --------------------------------------------------------------------------

def say_field(field: str) -> str:
    return f'json_select "{field}"\nSayRest\n'


PRE = r'''# Keep "|" inside values from splitting fields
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
'''

RELEASE_FIELDS = r'''json_select_object "release"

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
'''

TRACK_LOOP = r'''json_foreach "tracks"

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
'''

ALBUM_PARSER = "[ParserScriptAlbum]=...\n" + PRE + "\n" + RELEASE_FIELDS + "\n" + TRACK_LOOP

ARTWORK_PARSER = r'''[ParserScriptAlbum]=...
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
'''


def index_parser(columns: list[str], url_prefix: str) -> str:
    lines = ["[ParserScriptIndex]=...", 'Replace "|" "$verticalBar()"', 'json "ON" "current"',
             'json_foreach "results"']
    for col in columns:
        lines += [f'json_select "{col}"', "SayRest", 'Say "|"']
    lines += [f'Say "{url_prefix}"', 'json_select "id"', "SayRest", "SayNewline", "json_foreach_end"]
    return "\n".join(lines) + "\n"


RELEASE_INDEX_FORMAT = ("%_coverurl%|% ↓ EXCL%|% ↓ RELEASE ID%|% ↓ TRACKS%|% ↓ LABEL%|% ↓ RELEASED%|"
                        "% ↓ CATALOG%|% ↓ RELEASE%|% ↓ ARTIST/S%|% ↓ GENRE/S%|%_url%")
RELEASE_INDEX_COLS = ["cover_thumb", "exclusive_icon", "id", "track_count", "label", "date",
                      "catalog", "name", "artists", "genres"]

TRACK_INDEX_FORMAT = ("%_coverurl%|% ↓ LENGTH%|% ↓ BPM%|% ↓ KEY%|% ↓ TRACK ID%|% ↓ LABEL%|% ↓ RELEASED%|"
                      "% ↓ TITLE%|% ↓ RELEASE%|% ↓ ARTIST/S%|% ↓ REMIXER/S%|% ↓ GENRE%|% ↓ ISRC%|%_url%")
TRACK_INDEX_COLS = ["cover_thumb", "length", "bpm", "key_camelot", "id", "label", "date",
                    "title_full", "release_name", "artists", "remixers", "genre_full", "isrc"]

# Search-by expressions. The helper cleans the query (removes "Original Mix",
# feat., file extensions, track numbers, brackets...), so these stay simple.
ALBUMARTIST = "$if2(%albumartist%,%artist%)"
SEARCHES = {
    # file name (without .src)          kind,       [ (label, expression), ... ]
    "RELEASE Search by Artist + Release": ("release", [("Artist", ALBUMARTIST), ("Release", "%album%")]),
    "RELEASE Search by Artist + Title": ("release", [("Artist", "%artist%"), ("Title", "%title%")]),
    "RELEASE Search by Release": ("release", [("Release", "%album%")]),
    "RELEASE Search by Artist": ("release", [("Artist", ALBUMARTIST)]),
    "RELEASE Search by Filename": ("release", [("Filename", "%_filename%")]),
    "RELEASE Search by Directory": ("release", [("Directory", "%_directory%")]),
    "TRACK Search by Artist + Title": ("track", [("Artist", "%artist%"), ("Title", "%title%")]),
    "TRACK Search by Title": ("track", [("Title", "%title%")]),
    "TRACK Search by Filename": ("track", [("Filename", "%_filename%")]),
    "ARTWORK Search by Artist + Release": ("artwork", [("Artist", ALBUMARTIST), ("Release", "%album%")]),
}

DIRECTS = {
    "RELEASE Direct by Beatport Release ID": ("Beatport Release ID", "$trim(%beatport_release_id%)", "release/%s"),
    "RELEASE or TRACK Direct by Beatport URL": (
        "Beatport URL (release or track)",
        "$trim($if2(%www%,$if2(%beatport_track_url%,%beatport_release_url%)))", "lookup?url=%s"),
    "TRACK Direct by Beatport Track ID": ("Beatport Track ID", "$trim(%beatport_track_id%)", "track/%s"),
}


def build(port: int, out: str = OUT) -> None:
    if not 1024 <= port <= 65535:
        raise ValueError("port must be between 1024 and 65535")
    base = f"http://127.0.0.1:{port}/"  # Mp3tag for Windows under Wine
    os.makedirs(out, exist_ok=True)

    def write_source(fname: str, text: str) -> None:
        write(fname, text, out)

    common = (f"[Name]={NAME}\n[BasedOn]=https://www.beatport.com\n"
              f"[MinAppVersionWin]=3.26\n[Settings]={SETTINGS_FILE}\n[Encoding]=url-utf-8\n")

    incs = {
        "Release Search": (f"[IndexUrl]={base}search/releases?q=\n[AlbumUrl]=\n[WordSeparator]=+\n"
                           f"[IndexFormat]={RELEASE_INDEX_FORMAT}\n\n"
                           + index_parser(RELEASE_INDEX_COLS, base + "release/") + "\n" + ALBUM_PARSER),
        "Track Search": (f"[IndexUrl]={base}search/tracks?q=\n[AlbumUrl]=\n[WordSeparator]=+\n"
                         f"[IndexFormat]={TRACK_INDEX_FORMAT}\n\n"
                         + index_parser(TRACK_INDEX_COLS, base + "track/") + "\n" + ALBUM_PARSER),
        "Artwork Search": (f"[IndexUrl]={base}search/releases?q=\n[AlbumUrl]=\n[WordSeparator]=+\n"
                           f"[IndexFormat]={RELEASE_INDEX_FORMAT}\n\n"
                           + index_parser(RELEASE_INDEX_COLS, base + "release/") + "\n" + ARTWORK_PARSER),
        "Direct": "[AlbumUrl]=\n\n" + ALBUM_PARSER,
    }
    inc_names = {}
    for key, body in incs.items():
        fname = f"{GROUP}_{key}.inc"
        inc_names[key] = fname
        write_source(fname, HEADER + "\n" + common + body)

    kind_inc = {"release": "Release Search", "track": "Track Search", "artwork": "Artwork Search"}
    for name, (kind, fields) in SEARCHES.items():
        sb = "||".join(f"{label}||{expr}||+%s" for label, expr in fields)
        write_source(f"{GROUP}#{name}.src",
              HEADER + f"\n[SearchBy]={sb}\n[Include]={inc_names[kind_inc[kind]]}\n")
    for name, (label, expr, path) in DIRECTS.items():
        write_source(f"{GROUP}#{name}.src",
              HEADER + f"\n[SearchBy]={label}||{expr}||{base}{path}\n[Include]={inc_names['Direct']}\n")

    write_source(SETTINGS_FILE, json.dumps(SETTINGS, indent=2, ensure_ascii=False) + "\n")


def write(fname: str, text: str, out: str = OUT) -> None:
    with open(os.path.join(out, fname), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print("wrote", fname)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9787)
    ap.add_argument("--output-dir", default=OUT)
    args = ap.parse_args()
    build(args.port, args.output_dir)
