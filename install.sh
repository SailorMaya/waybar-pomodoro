#!/usr/bin/env bash
# Copies the pomodoro scripts to ~/.config/waybar/pomodoro
set -euo pipefail
cd "$(dirname "$0")"
DEST="${XDG_CONFIG_HOME:-$HOME/.config}/waybar/pomodoro"
mkdir -p "$DEST/modules"
install -m 755 scripts/pomodoro.py scripts/pomodoro-popup.py "$DEST/"
[ -e "$DEST/modules/pomodoro.jsonc" ] || install -m 644 modules/pomodoro.jsonc "$DEST/modules/"
install -m 644 style.css "$DEST/"
echo "Installed to $DEST"
echo "Next: add the module to your waybar config and style (see README), then: pkill -SIGUSR2 waybar"
