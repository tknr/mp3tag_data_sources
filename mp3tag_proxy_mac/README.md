# Beatport Helper for Mp3tag (macOS) v1.2.0

Tag your files in Mp3tag on the Mac with Beatport data again (BPM, key, genre and sub-genre, label, catalog number, ISRC, release date, cover art and more), without the 403 errors.

**How it works.** A small background program on your Mac (the "helper") signs in to Beatport's official catalog API (`api.beatport.com/v4`) with your own Beatport account. New Mp3tag tag sources ask the helper for data at `https://127.0.0.1:9787` instead of loading beatport.com pages, so Cloudflare's browser check never comes into play.

```
Mp3tag  ──►  Beatport Helper (on your Mac, 127.0.0.1 only)  ──►  api.beatport.com/v4
```

* Uses only the Python 3 standard library. You don't need pip or any extra packages.
* Your Beatport password and the API token are stored in the **macOS Keychain**, not in a file.
* The helper only listens on 127.0.0.1, so other devices can't reach it.
* Mp3tag for Mac only uses HTTPS for tag sources. The installer therefore creates a small certificate for 127.0.0.1 and asks for your Mac password once to trust it. The key that signed it is deleted right away, so nothing else can ever be signed with it.
* **It only runs while you use Mp3tag.** macOS keeps the port reserved, the helper starts on Mp3tag's first Beatport lookup (that first lookup takes about a second longer), and it quits by itself within a minute after you close Mp3tag.

## What's in this folder

| Path | What it is |
|---|---|
| `install.sh` | One-step installer (see below) |
| `uninstall.sh` | Removes everything again |
| `helper/beatport_helper.py` | The helper program |
| `beatport-scripts/` | The Mp3tag tag sources (`Beatport Helper#….src`, `.inc`, settings) |
| `tools/build_sources.py` | Generates the files in `beatport-scripts/`. Only needed if you change the scripts or the port |

## Install

1. **Requirements:** a free Beatport account, Mp3tag for Mac (1.8.4 or newer, started at least once), and Python 3.9 or newer. If you use Homebrew you probably have Python already (`brew install python` otherwise). Apple's version also works (`xcode-select --install`).
2. Unzip this folder anywhere, for example in Downloads.
3. Open **Terminal**, type `bash ` (with a space), drag `install.sh` into the window, and press Return.
4. Enter your Beatport username (or email) and password when asked. The password is hidden as you type.
5. When macOS asks for your **Mac login password** to trust a certificate, enter it. This lets Mp3tag reach the helper over HTTPS.
6. macOS may ask whether Terminal may access data from other apps. Allow it, because that's how the scripts are copied into Mp3tag's folder. The installer copies them into `~/Library/Application Support/Mp3tag/Sources` (top level only). If macOS blocks it, the installer opens two Finder windows, and you drag the files from `beatport-scripts` into that folder.
7. **Quit Mp3tag completely (Cmd+Q) and reopen it.**

At the end, the installer offers a test search in Terminal. Type something like `Lane 8 Brightest Lights` and check that BPM, key and genre look right.

## Use in Mp3tag

Select the files of one release, then go to **Tag Sources > Beatport Helper** and pick one of these:

| Menu item | Use it when |
|---|---|
| RELEASE Search by Artist + Release | Normal case: ARTIST (or ALBUMARTIST) and ALBUM are filled in |
| RELEASE Search by Artist + Title / Release / Artist | The other tags are missing or wrong |
| RELEASE Search by Filename / Directory | The files have no tags yet |
| TRACK Search by Artist + Title / Title / Filename | Tagging single tracks |
| RELEASE Direct by Beatport Release ID | The file already has BEATPORT_RELEASE_ID |
| RELEASE or TRACK Direct by Beatport URL | You pasted a beatport.com release or track URL (into the WWW field, or straight into the search box) |
| TRACK Direct by Beatport Track ID | The file already has BEATPORT_TRACK_ID |
| ARTWORK Search by Artist + Release | Only fetch the cover |
| ~USER SETTINGS | Options (see below) |

The result list shows cover, label, catalog number, date, artists and genres for releases. For tracks it also shows length, BPM and key. In the next dialog you can match files to tracks as usual. The `_LENGTH` column helps you check the order.

### Fields written

ALBUM (with `[CATALOG]` if you choose), ALBUMARTIST, COMPILATION, ARTIST, TITLE (with the mix name), MIXARTIST (remixers), GENRE, BPM, INITIALKEY, COMMENT (key), ISRC, PUBLISHER (label), CATALOG # / CATALOGNUMBER, UPC, DATE, YEAR, TRACK, TOTALTRACKS, cover art, and optionally BEATPORT_RELEASE_ID, BEATPORT_TRACK_ID, BEATPORT_TRACK_URL, BEATPORT_LABEL_URL, WWW, RELEASETIME, DISCNUMBER, DISCTOTAL, MEDIATYPE, STYLE.

### Settings (Tag Sources > Beatport Helper > ~USER SETTINGS)

The defaults match the old stevehero v6 scripts, so new tags look like your existing ones:

* Remove "(Original Mix)" from the title. Other mixes such as "(Extended Mix)" are kept.
* Featuring style: `ft.`, `feat.` or `featuring` (optionally without the brackets), or **Artist A, Artist B (no feat.)**. The last one puts all artists, featured ones included, comma-separated into ARTIST and removes the feat. part from TITLE.
* ALBUMARTIST for releases with more than 6 artists: `VA`, `Various Artists` or **(leave empty)**.
* INITIALKEY as **Camelot** (8A), **Camelot padded** (08A, the default), **Musical** (A Minor), **Musical short** (Am) or **Open Key** (1m). There is also an option to copy the key to COMMENT.
* GENRE as "Genre / Sub-genre", "Genre only", or "Sub-genre if present, else Genre". Another option renames "Tech House" to "House Tech" and so on.
* Catalog number appended to ALBUM, and which field holds it.
* **Remove label name from catalog number**: with label Perlon, `PERLON037`, `Perlon 037` and `Perlon037` all become `037`. Case is ignored. A catalog number that doesn't start with the label name stays as it is.
* Track number padding, track/total, and DATE and YEAR formats.
* Cover size (1400×1400 or the original upload), and whether to write the BEATPORT_* and extra fields.

## Troubleshooting

Paste these lines into Terminal one at a time. The first line only sets a shortcut for the helper's location.

```
H="$HOME/Library/Application Support/BeatportHelper/beatport_helper.py"
```
```
python3 "$H" status
```
```
python3 "$H" test "lane 8 brightest lights"
```
```
tail -n 50 ~/Library/Logs/BeatportHelper.log
```

* `status` shows your login, the token, whether the service runs, and whether HTTPS works. HTTPS is what Mp3tag uses.
* `test "artist release"` runs a search in Terminal and prints the first release with BPM, key and genre.
* `python3 "$H" login` signs you in again, for example after a password change.

* **Mp3tag reports a connection or SSL error.** Run `status`. If HTTPS says NOT working, run `bash install.sh` again and accept the certificate prompt.
* **The result list shows a single row "ERROR: …".** The helper is running but Beatport refused. The row shows the reason, for example a wrong password (run `login` again) or a network problem.
* **CERTIFICATE_VERIFY_FAILED in the log.** Run `install.sh` again, which refreshes the certificate file. If you use a python.org Python, you can also run its "Install Certificates.command".
* **A different port.** Run `BEATPORT_HELPER_PORT=9800 bash install.sh`. The scripts are regenerated for that port.
* **Old stevehero scripts.** They can stay installed, but they will keep failing with 403. To tidy up, delete the `Beatport by &stevehero v6…` files from the Sources folder: in Finder press Cmd+Shift+G and paste `~/Library/Application Support/Mp3tag/Sources`.

## Updating

Unzip the new version and run `bash install.sh` again. Your Beatport login is kept: answer N when it asks whether to sign in again.

## Uninstall

`bash uninstall.sh` stops the helper and removes the launchd entry, the certificate trust, the helper files and the `Beatport Helper` tag sources. It also asks whether to delete the Keychain entries.

## Good to know

* This is an unofficial community tool. It is not affiliated with or endorsed by Beatport or Mp3tag. Use it at your own risk and for personal tagging only.
* The helper signs in the same way Beatport's own web apps and open-source taggers such as beets-beatport4 do: with your own Beatport account plus the public client ID that Beatport's API documentation page uses. The client ID is read from that page at runtime and is not included in this package. This is not an official developer key, and Beatport's terms of use may restrict automated access. Beatport could also change the login at any time. If it breaks, the log will say so.
* Results are cached for an hour, so repeated lookups are instant and don't put extra load on Beatport.

## Security and privacy

* Your Beatport password and API token are stored only in your own macOS Keychain. Nothing is sent anywhere except to api.beatport.com.
* The helper only listens on 127.0.0.1. It also refuses requests that aren't addressed to 127.0.0.1 or localhost, so a web page can't reach it through a disguised domain name.
* The HTTPS certificate is created on your Mac during installation. It is signed by a one-off local certificate authority (CA), the key that issues certificates. The CA's private key is deleted right after signing, so nothing else can ever be signed with it. Its trust is limited to SSL, and `uninstall.sh` removes it again.
* Known limitation: while the installer and helper save to the Keychain, the password or token is passed to Apple's `security` tool as a command-line argument for a fraction of a second. Another user account on the same Mac could see it in the process list during that moment. On a single-user Mac this doesn't matter.
* The log (`~/Library/Logs/BeatportHelper.log`) contains your Beatport username and the searches you ran. Remove it before sharing logs.

## Credits

* **stevehero** for the original Beatport tag sources for Mp3tag (v6). This package uses none of his code, so his "do not modify or redistribute" notice is respected. The field set and default options follow his v6 scripts, so tags stay consistent with libraries tagged by them.
* **The_Zhu** for mp3tag-proxy on Windows and the analysis of Beatport's Cloudflare protection in the Mp3tag forum.
* **beets-beatport4** (Samik081) for documenting how the Beatport API v4 login works.
