#!/usr/bin/env bash
# Copies the pomodoro scripts to ~/.config/waybar/pomodoro
set -euo pipefail
cd "$(dirname "$0")"
DEST="${XDG_CONFIG_HOME:-$HOME/.config}/waybar/pomodoro"
mkdir -p "$DEST/modules"
install -m 755 scripts/pomodoro.py scripts/pomodoro-popup.py "$DEST/"
if [ ! -e "$DEST/modules/pomodoro.jsonc" ]; then          # keep your edited copy
    if [ "$DEST" = "$HOME/.config/waybar/pomodoro" ]; then
        install -m 644 modules/pomodoro.jsonc "$DEST/modules/"
    else                                                  # XDG_CONFIG_HOME elsewhere: point the module there
        sed "s|\$HOME/.config/waybar/pomodoro|$DEST|g" modules/pomodoro.jsonc > "$DEST/modules/pomodoro.jsonc"
        chmod 644 "$DEST/modules/pomodoro.jsonc"
    fi
fi
install -m 644 style.css "$DEST/"
echo "Installed to $DEST"
echo "Next: add the module to your waybar config and style (see README), then: pkill -SIGUSR2 waybar"
