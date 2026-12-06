#!/usr/bin/env bash
# Removes the LCARS Console service and the bundled wallpaper plugin.
# Your config.json and these files are left alone.
systemctl --user disable --now lcars-console.service 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/lcars-console.service"
systemctl --user daemon-reload
rm -rf "$HOME/.local/share/plasma/wallpapers/de.unkn0wn.htmlwallpaper"
echo "LCARS Console removed. Pick another wallpaper type in Desktop and Wallpaper."
echo "(Electricity totals are kept in ~/.local/state/lcars-console/ - delete that folder too if you like.)"
