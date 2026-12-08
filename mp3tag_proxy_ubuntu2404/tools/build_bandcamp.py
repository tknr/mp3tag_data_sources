#!/usr/bin/env python3
"""Adapt the supplied Bandcamp 0.5.2 sources, preserving the tag parser."""
from pathlib import Path
import argparse
import json

ROOT = Path(__file__).resolve().parent.parent
ORIGINAL = ROOT / "bandcamp-original"
OUT = ROOT / "bandcamp-scripts"
PREFIX = "&Bandcamp#"


def build(port: int, out=OUT):
    if not 1024 <= port <= 65535:
        raise ValueError("port must be between 1024 and 65535")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    base = f"http://127.0.0.1:{port}/bandcamp/"
    header = "# Ubuntu/Wine integration of the supplied Bandcamp 0.5.2 sources.\n# Original author credits and changelog retained.\n"
    for p in ORIGINAL.glob("*.src"):
        body = p.read_text(encoding="utf-8-sig")
        body = body.replace("http://127.0.0.1:8787/https://bandcamp.com/search?q=%s", base + "search?q=%s")
        if "[IndexUrl]=" not in body:
            # Use the same direct-search convention as the working Beatport scripts.
            body = body.replace("[AlbumUrl]=%s", "[AlbumUrl]=")
            body = body.replace("[Encoding]=utf-8", "[Encoding]=url-utf-8")
            body = body.replace("||%s\n", "||" + base + "page?url=%s\n")
        body = body.replace("[Version]=0.5.1", "[Version]=0.5.2")
        body = body.replace("needs Mp3tag Proxy running: https://community.mp3tag.de/t/71557", "needs the local Ubuntu helper running")
        body = body.replace("via Mp3tag Proxy", "via Ubuntu Helper")
        (out / p.name).write_text(header + body, encoding="utf-8")

    # Search uses normalized JSON, rather than the old proxy's synthetic HTML.
    # Keep the original index columns and album/track switches.
    index = r'''[ParserScriptIndex]=...
set "list_album"
set "list_track"
IfVar "listAlbums" "true"
    set "list_album" "1"
EndIf
IfVar "listTracks" "true"
    set "list_track" "1"
Else
    set "list_album" "1"
EndIf
Replace "|" "$verticalBar()"
json "ON" "current"
json_foreach "results"
    set "result_type"
    OutputTo "result_type"
    json_select "type"
    SayRest
    OutputTo "output"
    IfOutput "list_%result_type%"
        json_select "cover_thumb"
        SayRest
        Say "|"
        IfVar "maxCoverQuality" "true"
            json_select "cover_full"
        Else
            json_select "cover_standard"
        EndIf
        SayRest
        Say "|"
        json_select "url"
        SayRest
        Say "|"
        IfVar "mp3tagProxy" "true"
            json_select "local_url"
        Else
            json_select "url"
        EndIf
        SayRest
        Say "|"
        json_select "type"
        SayRest
        Say "|"
        json_select "artist"
        SayRest
        Say "|"
        json_select "name"
        SayRest
        Say "|"
        json_select "date"
        SayRest
        SayNewline
    EndIf
json_foreach_end
'''
    # Original IfOutput constructs key from a lower-case type. Use explicit
    # comparison against the JSON value to avoid case-sensitivity ambiguity.
    index = index.replace('    set "result_type"\n    OutputTo "result_type"\n    json_select "type"\n    SayRest\n    OutputTo "output"\n    IfOutput "list_%result_type%"', '''    Set "include_result"
    json_select "type"
    If "Album"
        IfOutput "list_album"
            Set "include_result" "1"
        EndIf
    Else
        IfOutput "list_track"
            Set "include_result" "1"
        EndIf
    EndIf
    OutputTo "output"
    IfOutput "include_result"''')
    (out / (PREFIX + "ParserScriptIndex.inc")).write_text(header + index, encoding="utf-8")

    album = (ORIGINAL / (PREFIX + "ParserScriptAlbum.inc")).read_text(encoding="utf-8-sig")
    # Local URL is not a Bandcamp hostname. The helper strictly validates the
    # destination; direct search results also come from the validated catalog.
    begin, end = album.index("# Check for Bandcamp URL"), album.index("# Extract embedded JSON data")
    album = album[:begin] + "# Destination URL is validated by the local helper.\n" + album[end:]
    (out / (PREFIX + "ParserScriptAlbum.inc")).write_text(header + album, encoding="utf-8")

    settings = json.loads((ORIGINAL / (PREFIX + "Settings.settings")).read_text(encoding="utf-8-sig"))
    # Browser preview stays on the actual Bandcamp origin; never relay active
    # third-party HTML on the local Beatport service origin.
    settings["settings"] = [item for item in settings["settings"] if item.get("key") != "browserProxy"]
    for item in settings["settings"]:
        if item.get("key") == "mp3tagProxy":
            item["default"] = True
            item["title"] = "Use Ubuntu Helper for search-result tagging"
        if item.get("key") == "searchResults":
            item["title"] = "Search results (requires Ubuntu Helper)"
    for lang in settings.get("localizations", {}).values() if isinstance(settings.get("localizations"), dict) else []:
        if isinstance(lang, list):
            lang[:] = [item for item in lang if item.get("key") != "browserProxy"]
            for item in lang:
                if item.get("key") == "mp3tagProxy":
                    item["title"] = "Ubuntu Helper fuer Tags aus Suchergebnissen verwenden"
                if item.get("key") == "searchResults":
                    item["title"] = "Suchergebnisse (benoetigt Ubuntu Helper)"
    (out / (PREFIX + "Settings.settings")).write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9787)
    parser.add_argument("--output-dir", default=OUT)
    args = parser.parse_args()
    build(args.port, args.output_dir)
