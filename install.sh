#!/usr/bin/env bash
# LCARS Console installer - run from this folder in a normal terminal:
#   bash install.sh
# Safe to run again after changing config.json or updating the files.
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$(command -v python3 || true)"
[ -n "$PY" ] || { echo "Python 3 is required but was not found."; exit 1; }

echo "== 1/4  Settings"
if [ ! -f "$DIR/config.json" ]; then
  cp "$DIR/config.example.json" "$DIR/config.json"
  echo "   Created config.json - edit it to set your location, electricity rate and so on."
else
  echo "   Using your existing config.json"
fi

echo "== 2/4  Checking for Qt WebEngine (needed by the wallpaper plugin)"
FOUND=""
for d in /usr/lib64/qt6/qml/QtWebEngine /usr/lib/qt6/qml/QtWebEngine /usr/lib/*/qt6/qml/QtWebEngine; do
  [ -d "$d" ] && FOUND="$d" && break
done
if [ -n "$FOUND" ]; then
  echo "   OK ($FOUND)"
else
  echo "   NOT FOUND. Install it, then run this script again:"
  echo "     Fedora:              sudo dnf install qt6-qtwebengine"
  echo "     Bazzite/Silverblue:  rpm-ostree install qt6-qtwebengine   (then reboot)"
  echo "     Arch / SteamOS-like: sudo pacman -S qt6-webengine"
  echo "     Debian / Ubuntu:     sudo apt install qml6-module-qtwebengine"
  echo "     openSUSE:            sudo zypper install qt6-webengine-imports"
  echo "   (The helper and the page still work in a browser without it.)"
fi

echo "== 3/4  Installing the HTML Wallpaper plugin for KDE Plasma"
DEST="$HOME/.local/share/plasma/wallpapers/de.unkn0wn.htmlwallpaper"
mkdir -p "$(dirname "$DEST")"
rm -rf "$DEST"
cp -r "$DIR/plasma-plugin/htmlwallpaper" "$DEST"
echo "   Installed to $DEST"

echo "== 4/4  Starting the LCARS Console helper (starts automatically at login)"
UNIT="$HOME/.config/systemd/user/lcars-console.service"
mkdir -p "$(dirname "$UNIT")"
cat > "$UNIT" <<UNITEOF
[Unit]
Description=LCARS Console live wallpaper helper
After=default.target

[Service]
ExecStart=$PY $DIR/server.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
UNITEOF
systemctl --user daemon-reload
systemctl --user enable lcars-console.service >/dev/null
systemctl --user restart lcars-console.service
sleep 2
PORT="$(grep -o '"port"[^0-9]*[0-9]*' "$DIR/config.json" | grep -o '[0-9]*$' || echo 8047)"
if curl -s "http://127.0.0.1:${PORT:-8047}/stats.json" | grep -q cpu; then
  echo "   Running: http://127.0.0.1:${PORT:-8047}"
else
  echo "   The helper didn't answer yet. Check: systemctl --user status lcars-console"
fi

echo
echo "Almost done:"
echo "  1. Restart the desktop so it sees the plugin:  systemctl --user restart plasma-plasmashell"
echo "  2. Right-click the desktop > Desktop and Wallpaper > Wallpaper type: HTML Wallpaper > Apply"
