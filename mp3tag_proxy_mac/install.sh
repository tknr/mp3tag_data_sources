#!/bin/bash
# Installs the Beatport Helper for Mp3tag on macOS.
#   1. copies the helper to ~/Library/Application Support/BeatportHelper
#   2. signs you in to Beatport once (password + token go to the Keychain)
#   3. creates and trusts a local HTTPS certificate for 127.0.0.1
#   4. sets up launchd so the helper starts on Mp3tag's first lookup and quits with Mp3tag
#   5. copies the Mp3tag tag-source scripts into Mp3tag's Sources folder
# Run it from Terminal:   bash install.sh
# Re-run with bash if started via "sh install.sh"
if [ -z "${BASH_VERSION:-}" ] || ( set -o | grep -q "posix.*on" ); then exec /bin/bash "$0" "$@"; fi
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$HOME/Library/Application Support/BeatportHelper"
HELPER="$APP_DIR/beatport_helper.py"
LABEL="local.beatport-helper"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/BeatportHelper.log"
PORT="${BEATPORT_HELPER_PORT:-9787}"
MP3TAG_SOURCES="$HOME/Library/Application Support/Mp3tag/Sources"

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

# ---- 1. find a Python 3.9+ ---------------------------------------------------
say "1/6  Looking for Python 3.9 or newer"
PY=""
for c in "$(command -v python3 || true)" /opt/homebrew/bin/python3 \
         /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  [ -n "$c" ] && [ -x "$c" ] || continue
  if "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ] && xcode-select -p >/dev/null 2>&1 && /usr/bin/python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
  PY=/usr/bin/python3
fi
if [ -z "$PY" ]; then
  echo "No Python 3.9+ found. Install one of these, then run this script again:"
  echo "  - Apple's command line tools:  xcode-select --install"
  echo "  - or Homebrew:                 brew install python"
  exit 1
fi
echo "Using $PY ($("$PY" --version))"

# ---- 2. copy helper + trusted root certificates ---------------------------------
say "2/6  Installing the helper to: $APP_DIR"
mkdir -p "$APP_DIR" "$(dirname "$PLIST")" "$(dirname "$LOG")"
cp "$HERE/helper/beatport_helper.py" "$HELPER"
chmod 755 "$HELPER"
# macOS root certificates, so HTTPS works with any Python build
security find-certificate -a -p /System/Library/Keychains/SystemRootCertificates.keychain > "$APP_DIR/cacert.pem" 2>/dev/null || true

# ---- 3. Beatport login ----------------------------------------------------------
say "3/6  Beatport login"
if "$PY" "$HELPER" status 2>/dev/null | grep -q "not logged in"; then
  "$PY" "$HELPER" login
else
  read -r -p "Already signed in. Sign in again with a different account? [y/N] " a
  if [[ "$a" =~ ^[Yy] ]]; then "$PY" "$HELPER" login; fi
fi

# ---- 4. local HTTPS certificate --------------------------------------------------
# Mp3tag for Mac only talks HTTPS to web sources, so the helper needs a
# certificate for 127.0.0.1 that macOS trusts. We create a tiny private CA,
# issue the certificate, delete the CA's private key (so nothing else can ever
# be signed with it) and mark the CA as trusted for SSL in your login keychain.
say "4/6  HTTPS certificate for 127.0.0.1"
CERT="$APP_DIR/localhost-cert.pem"; KEY="$APP_DIR/localhost-key.pem"; CA="$APP_DIR/local-ca.pem"
need_cert=1
if [ -f "$CERT" ] && [ -f "$KEY" ] && [ -f "$CA" ] && openssl x509 -checkend 2592000 -noout -in "$CERT" >/dev/null 2>&1; then
  need_cert=0
fi
if [ "$need_cert" = 1 ]; then
  T="$(mktemp -d)"
  cat > "$T/ca.cnf" <<'CNF'
[req]
distinguished_name = dn
x509_extensions = v3
prompt = no
[dn]
CN = Beatport Helper for Mp3tag local CA
[v3]
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, keyCertSign, cRLSign
subjectKeyIdentifier = hash
CNF
  cat > "$T/leaf.cnf" <<'CNF'
[v3]
subjectAltName = IP:127.0.0.1, DNS:localhost
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
authorityKeyIdentifier = keyid
subjectKeyIdentifier = hash
CNF
  openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 3650 -config "$T/ca.cnf" \
    -keyout "$T/ca-key.pem" -out "$CA" 2>/dev/null
  openssl req -newkey rsa:2048 -nodes -sha256 -subj "/CN=127.0.0.1" \
    -keyout "$KEY" -out "$T/leaf.csr" 2>/dev/null
  openssl x509 -req -in "$T/leaf.csr" -CA "$CA" -CAkey "$T/ca-key.pem" -CAcreateserial \
    -days 800 -sha256 -extfile "$T/leaf.cnf" -extensions v3 -out "$T/leaf.pem" 2>/dev/null
  cat "$T/leaf.pem" "$CA" > "$CERT"
  chmod 600 "$KEY"
  rm -rf "$T"
  echo "Created a new certificate (valid 800 days; just run install.sh again to renew)."
fi
if security verify-cert -c "$CERT" -p ssl -s 127.0.0.1 >/dev/null 2>&1; then
  echo "Certificate is already trusted."
else
  echo "macOS will now ask for your login password to trust the helper's certificate."
  security add-trusted-cert -r trustRoot -p ssl -k "$HOME/Library/Keychains/login.keychain-db" "$CA" || true
  if security verify-cert -c "$CERT" -p ssl -s 127.0.0.1 >/dev/null 2>&1; then
    echo "Certificate trusted."
  else
    echo "WARNING: macOS does not trust the certificate yet. Mp3tag lookups will fail until it does."
  fi
fi

# ---- 5. launchd agent (on demand) -------------------------------------------------
# launchd only keeps port 127.0.0.1:$PORT open. The helper itself starts when
# Mp3tag makes its first Beatport lookup, and quits by itself once Mp3tag has
# been closed. Nothing runs in the background while Mp3tag is closed.
say "5/6  Setting up the helper to start with Mp3tag lookups"
cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>$HELPER</string>
    <string>--port</string>
    <string>$PORT</string>
    <string>serve</string>
    <string>--with-mp3tag</string>
  </array>
  <key>Sockets</key>
  <dict>
    <key>Listener</key>
    <dict>
      <key>SockNodeName</key><string>127.0.0.1</string>
      <key>SockServiceName</key><string>$PORT</string>
      <key>SockType</key><string>stream</string>
      <key>SockFamily</key><string>IPv4</string>
    </dict>
  </dict>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
PLISTEOF
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
pkill -f "BeatportHelper/beatport_helper.py" 2>/dev/null || true
sleep 1
launchctl bootstrap "gui/$(id -u)" "$PLIST"
ok=0
for i in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS --max-time 5 --cacert "$CA" "https://127.0.0.1:$PORT/health" >/dev/null 2>&1; then ok=1; break; fi
  sleep 1
done
if [ "$ok" = 1 ]; then
  echo "Helper answers on https://127.0.0.1:$PORT (started on demand; it quits again when Mp3tag is closed)."
elif curl -fsS --max-time 5 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
  echo "Helper runs, but HTTPS does not answer yet. Check $LOG"
else
  echo "The helper did not start. Last log lines ($LOG):"; tail -n 20 "$LOG" || true; exit 1
fi

# ---- 6. Mp3tag scripts --------------------------------------------------------------
say "6/6  Installing the Mp3tag tag sources"
if [ "$PORT" != "9787" ]; then
  "$PY" "$HERE/tools/build_sources.py" --port "$PORT" >/dev/null
fi
SCRIPTS="$HERE/beatport-scripts"
OLD_CONT="$HOME/Library/Containers/app.mp3tag.Mp3tag/Data/Library/Application Support/Mp3tag/Sources"
# Remove stray copies that an earlier installer version (1.1.x) put into
# subfolders of Sources or into the Containers folder. Only our own
# "Beatport Helper*" files are touched.
find "$MP3TAG_SOURCES" -mindepth 2 -type f -name "Beatport Helper*" -delete 2>/dev/null || true
find "$OLD_CONT" -type f -name "Beatport Helper*" -delete 2>/dev/null || true

if mkdir -p "$MP3TAG_SOURCES" 2>/dev/null && { rm -f "$MP3TAG_SOURCES/Beatport Helper"* 2>/dev/null; cp "$SCRIPTS/"* "$MP3TAG_SOURCES/" 2>/dev/null; }; then
  echo "Copied $(ls "$SCRIPTS" | wc -l | tr -d ' ') files to: $MP3TAG_SOURCES"
else
  echo
  echo "Could not write to: $MP3TAG_SOURCES"
  echo "Two Finder windows open now: drag all files from 'beatport-scripts' into that Sources folder."
  open "$SCRIPTS"
  open "$MP3TAG_SOURCES" 2>/dev/null || open "$HOME/Library/Application Support" 2>/dev/null || true
fi

say "Done."
echo "Quit Mp3tag completely (Cmd+Q) and reopen it. You'll find the new sources under"
echo "Tag Sources > Beatport Helper."
echo
read -r -p "Run a quick test search now? Enter artist and release (or press Return to skip): " q
if [ -n "$q" ]; then "$PY" "$HELPER" test "$q" || true; fi
