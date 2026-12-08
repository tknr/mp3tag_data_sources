# Change log

## 1.2.0-ubuntu.6 (2026-12-08)

- Add a user-initiated Firefox WebExtension for importing authorized metadata from the visible catalog DOM; no automated site navigation, cookie access or upstream requests. The unsigned add-on must be temporarily loaded.
- Add the dedicated loopback POST /traxsource/browser-import with a separate revocable per-user token, bounded JSON input and URL validation. No cross-origin permission for web pages; store normalized metadata only.
- Preserve all existing GET routes, saved imports, credentials, sources and symlinks. Existing manual HTML import remains supported.
- Add 10 offline tests (103 total), plus 8 synthetic Chromium DOM cases. Actual Firefox, live site markup, Wine and Ubuntu desktop remain unverified; no claim that upstream HTTP 403 is fixed.

## 1.2.0-ubuntu.5 (2026-12-08)

- Traxsource 401/403/429: return the exact browser URL and a retry cooldown, without changing the upstream access policy.
- Add explicit offline HTML import and removal commands for authorized, user-saved catalog pages. Store only normalized metadata, not HTML, cookies or credentials. Search snapshots are keyed by query/type, details by ID; local URLs follow the current port.
- Keep registered same-port sources, Beatport credentials, Bandcamp and SoundCloud implementations unchanged.
- Add 12 tests (93 total). Real Traxsource access remains unverified and this does not remove an upstream block.

## 1.2.0-ubuntu.4 (2026-12-08)

- Integrate SoundCloud WS v2.28 (original search plus direct public track URL) and Traxsource v3.0 (six search modes and two ID lookups). Retain original archives' extracted files, settings and credits.
- Use public web pages and normalized JSON, not a general-purpose proxy. SoundCloud locates track hydration by kind and matching permalink instead of a fixed array position. Traxsource parses HTML elements rather than comment markers, tolerating title icons, reordered attributes, and preorder dates.
- Preserve the existing service, port, symlink target, credentials and registered same-port Beatport/Bandcamp files. Install 18 additional source-related files (10 menus, 6 includes, 2 settings) and three Python modules.
- Reject unexpected hosts/paths and redirects; no login, audio download, browser impersonation or access-control workaround for the new sites.
- Add 23 offline tests (81 total). Live SoundCloud/Traxsource access and Mp3tag GUI not verified; direct network DNS unavailable in test environment.

## 1.2.0-ubuntu.3 (2026-12-08)

- Integrate the supplied Bandcamp 0.5.2 sources: six search/direct sources, two parser includes and settings. Preserve original source files and credits in `bandcamp-original/`.
- Add public Bandcamp autocomplete search and album/track JSON-LD metadata endpoints to the existing loopback service; no Bandcamp login or extra Windows proxy. Search dates are shown only when provided, and previews open the original public site.
- Reuse the existing port, installation manifest, systemd user socket, symlink handling and Beatport credentials. Preserve registered Beatport source files on same-port upgrades; back up replaced Bandcamp sources.
- Reject non-Bandcamp release URLs and redirects, never forward Beatport credentials, do not serve active upstream HTML, and report upstream HTTP errors without bypassing access controls.
- Add 18 offline regression tests (58 total). Live Bandcamp requests could not be tested in the isolated environment (DNS unavailable); Wine/Mp3tag GUI also remains untested.

## 1.2.0-ubuntu.2 (2026-12-07)

- Add `install.sh --token-login` and `beatport_helper.py login --token` for authorized catalog API token import, using hidden input and Secret Service. Validate catalog access before storing the token.
- Offer token import after HTTP 403 during direct password login; distinguish known rejection reasons without printing raw authentication responses.
- Preserve refresh tokens when not rotated; refresh on expiry or one catalog 401; do not retry on catalog 403 or fall back to password login in token mode.
- Use form-encoded token exchange and block cross-origin authenticated redirects.
- Preserve symlink support, existing parser bodies and settings. Update helper/build version together.
- 17 new offline authentication/installer regression tests, 40 total. Live authentication remains unverified.

## 1.2.0-ubuntu.1 / installer r2 (2026-12-07)

- Accept symbolic links in the logical `data/sources` path even when the canonical directory names differ.
- Apply the same validation to explicit paths and Wine-prefix auto-detection; deduplicate candidates by real directory.
- Reuse the recorded canonical path during updates; reject broken links, non-directory destinations and changes to the registered target.
- Keep the symlink intact; uninstall uses the recorded directory and preserves unrelated or modified files.
- Seven additional offline regression tests (23 total). The helper and generated tag-source files remain unchanged; only the installer, tests and documentation are updated.

## 1.2.0-ubuntu.1 (2026-12-07)

- Ported v1.2.0 from macOS to Ubuntu 24.04.5 Desktop / Windows Mp3tag under Wine.
- Replaced Apple `security` CLI with Secret Service via `secret-tool` (secrets passed on stdin); validates new login before replacing saved credentials. Config written atomically with mode 0600.
- Replaced launchd with per-user systemd socket activation. The server validates the inherited fd3 loopback socket, detects Mp3tag.exe under Wine, and waits for in-flight requests before idle shutdown.
- Removed local TLS certificate setup and switched tag sources to loopback HTTP; upstream API uses verified TLS with system CA store. Rejects foreign Host and cross-site browser requests.
- Standard Wine prefix detection, explicit prefix / portable sources path, custom port, per-user install/uninstall, backup of changed sources, manifest-based uninstall that preserves locally edited sources.
- Original 13 .src + 4 .inc parser bodies and 1 .settings schema kept unchanged except platform/version metadata and local URL. API search, release/track normalization, artwork URLs, tag settings, one-hour in-memory caching retained.
- Includes Japanese README, original README, and 16 offline unit/integration tests. Live Ubuntu/Wine/Beatport and actual desktop keyring not verified.
