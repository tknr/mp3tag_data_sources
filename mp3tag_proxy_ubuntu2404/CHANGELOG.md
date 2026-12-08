# Change log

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
