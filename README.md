# Traxsource Web Source Scripts for Mp3tag
## by Jordi & Claude — v3.0 (2026-04-26)

Written from scratch by **Jordi** and **Claude** (Anthropic).
Based on the original concept by **Will Remainunknown** (v0.1, 2021).
Rewritten for the current Traxsource HTML structure (2025/2026 redesign).

---

## What this does

Connects Mp3tag directly to **Traxsource** so you can tag your house and
electronic music files with metadata from the official Traxsource catalogue:

- **Track Search** — search by artist, title, or both
- **Release Search** — search by album name or artist + release name
- **Track Direct** — tag using a saved Traxsource Track ID
- **Release Direct** — tag using a saved Traxsource Title ID

**Tags written:** TITLE (with mix name), ARTIST, ALBUMARTIST, MIXARTIST
(remixers), ALBUM (release name), PUBLISHER (label), GENRE, BPM, INITIALKEY,
YEAR, LENGTH, RELEASETIME (Rekordbox, optional), COVERURL (full resolution),
WWW, CATALOG #, TRAXSOURCE_TRACKID, TRAXSOURCE_TITLEID, COMMENT.

---

## Requirements

| Platform | Minimum version |
|----------|----------------|
| Mp3tag for Windows | **v3.26** |
| Mp3tag for Mac | **v1.8.4** |

---

## Installation

1. Extract the contents of this ZIP (all files) into your Mp3tag sources folder:
   - **Windows:** `%APPDATA%\Mp3tag\data\sources`
   - **Mac:** `~/Library/Application Support/de.mp3tag.Mp3tag/Sources`
2. Restart Mp3tag (or press F5 to refresh).
3. The scripts appear in the menu under **Tag Sources → Traxsource by Jordi & Claude**.

---

## How to use

1. Select one or more tracks in Mp3tag.
2. Go to **Tag Sources → Traxsource by Jordi & Claude** and choose a search mode.
3. A dialog opens showing search results with: release date, genre, length,
   track ID, title (with mix), artists, remixers, and URL.
4. Select the matching result and click **OK**.
5. Tags are written to your files.

**Tip — Track Direct:** If you have previously tagged a file and the
`TRAXSOURCE_TRACKID` tag is present, use **Track Direct by ID** to re-tag
instantly without searching.

---

## Configuration (User Settings)

Go to **Tag Sources → Traxsource by Jordi & Claude → USER SETTINGS**
to open the settings panel. Key options:

| Option | Default | Description |
|--------|---------|-------------|
| YEAR Format | YYYY-MM-DD | Choose YYYY-MM-DD, DD-MM-YYYY, or YYYY |
| Write TITLE | ON | Enable/disable writing TITLE |
| Write ARTIST | ON | Enable/disable writing ARTIST |
| Write MIXARTIST | ON | Enable/disable writing remixers |
| Write BPM | ON | Enable/disable writing BPM |
| Write INITIALKEY | ON | Enable/disable writing key |
| Write GENRE | ON | Enable/disable writing genre |
| Write COVERURL | ON | Enable/disable writing cover URL |
| Write RELEASETIME | OFF | ISO 8601 date for Rekordbox (opt-in) |
| Write IDs | ON | Enable/disable TRAXSOURCE_TRACKID / _TITLEID |

All fields can be individually enabled or disabled — only write what you need.

---

## Technical notes

Traxsource does **not** use JSON hydration (unlike Beatport or SoundCloud).
The scripts parse the raw HTML of each page using regex-based extraction.
Selectors are verified against the live Traxsource HTML as of 2026-04-25.

Cover images are fetched at **full resolution** from the track detail page
(`/files/images/` path), not the search result thumbnails.

Key format is as displayed on Traxsource (e.g. `Cmin`, `F#maj`). No Camelot
conversion is applied — use Mp3tag's built-in key conversion if needed.

---

## Why the original script was broken

The original scripts by Will Remainunknown (2021) used HTML selectors from
the old Traxsource layout. Traxsource redesigned their site in 2025:
- Track ID is now in `data-trid="..."` on `.trk-row` divs
- Mix name is in `<span class="version">` not a separate field
- Key/BPM are inside `<div class="trk-cell key-bpm">val<br>val</div>`
- Track detail pages use `<h1 class="title">` and `<h1 class="version">`
- TrackID is reliably available in `<input id="tpTrid" value="...">`

All selectors in v3.0 have been verified against the live site.

---

## Debugging

Each `.inc` file contains a commented-out `debug` line near the top:
```
# debug "on"  "C:\debug-ts-track-index.html"
```
Uncomment and set a valid path to dump the parsed HTML for inspection.

---

## Credits

Original concept: **Will Remainunknown** (2021)
Rewritten by: **Jordi & Claude** (Anthropic) — 2026
