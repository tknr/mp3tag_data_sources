#!/bin/bash
# Removes the Beatport Helper for Mp3tag:   bash uninstall.sh
if [ -z "${BASH_VERSION:-}" ] || ( set -o | grep -q "posix.*on" ); then exec /bin/bash "$0" "$@"; fi
set -uo pipefail
APP_DIR="$HOME/Library/Application Support/BeatportHelper"
LABEL="local.beatport-helper"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
MP3TAG_SOURCES="$HOME/Library/Application Support/Mp3tag/Sources"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
rm -f "$PLIST"
echo "Stopped the helper and removed its launchd entry."

read -r -p "Also remove your Beatport password and token from the Keychain? [y/N] " a
if [[ "$a" =~ ^[Yy] ]]; then
  PY="$(command -v python3 || echo /usr/bin/python3)"
  "$PY" "$APP_DIR/beatport_helper.py" logout 2>/dev/null || true
fi

if [ -f "$APP_DIR/local-ca.pem" ]; then
  security remove-trusted-cert "$APP_DIR/local-ca.pem" 2>/dev/null
  security delete-certificate -c "Beatport Helper for Mp3tag local CA" "$HOME/Library/Keychains/login.keychain-db" 2>/dev/null
  echo "Removed the helper's certificate trust."
fi
rm -rf "$APP_DIR"
rm -f "$MP3TAG_SOURCES/Beatport Helper"*
find "$MP3TAG_SOURCES" "$HOME/Library/Containers/app.mp3tag.Mp3tag/Data/Library/Application Support/Mp3tag/Sources" -type f -name "Beatport Helper*" -delete 2>/dev/null
echo "Removed the helper files and the 'Beatport Helper' tag sources from Mp3tag."
