# waybar-pomodoro

<img src="assets/banner.png" alt="waybar-pomodoro">

A Pomodoro timer for [Waybar](https://github.com/Alexays/Waybar) on Hyprland. It has a countdown in the bar, a popup with controls and settings, and a big full-window timer.

## Screenshots

| In the bar | Tooltip | Popup (left click) |
|---|---|---|
| <img src="screenshots/bar.png" width="110" alt="Timer in the bar"> | <img src="screenshots/tooltip.png" width="300" alt="Tooltip with status and controls"> | <img src="screenshots/popup.png" width="300" alt="Popup with ring, Pause, presets and settings"> |

**Big window** (the pop-out button in the popup):

<img src="screenshots/big-window.png" width="720" alt="Big maximized timer window">

## What it does

- **Classic Pomodoro cycle:** 25 min focus, 5 min break, and every 4th break is a 15 min long break. All of these can be changed.
- **In the bar:** the time left and an icon for the phase. Each state has its own CSS class: `idle`, `work`, `paused` and `break`.
- **Bar controls:**
  - **Left click:** open or close the popup
  - **Right click:** start or pause
  - **Middle click:** skip to the next phase
  - **Scroll:** change the focus length by ±5 min, while the timer is stopped
- **Popup:** a progress ring with the time left, and dots for where you are in the cycle. It has Start/Pause, reset and skip buttons, quick presets (25/5, 50/10, 90/20), and two sections you can expand:
  - **Durations:** focus, short break and long break length, and how many pomodoros until a long break.
  - **Behaviour:** auto-start breaks, auto-start focus, and sound.

  The popup closes on Esc, a click outside it, or a second click on the timer.
- **Big window:** a maximized window with a large ring and timer, which scales with the window. Space starts or pauses, F11 toggles fullscreen, and Esc leaves fullscreen.
- **Alerts:** a desktop notification when a phase ends, plus a sound if that's turned on.
- **Today's count:** how many pomodoros you've finished today. It resets at midnight.
- **One shared state:** the bar, popup and big window all read and write `~/.local/state/pomodoro/state.json`, so they always match. The timer keeps running when no popup is open, and through Waybar restarts.

## Requirements

- Waybar and Hyprland. The popup uses `hyprctl` to open next to the cursor, and the big window uses it to maximize itself.
- Python 3 with PyGObject, GTK 4 and libadwaita 1.4 or newer
- gtk4-layer-shell, so the popup can sit right under the bar
- `notify-send` (libnotify) and a notification daemon such as dunst, mako or swaync
- `pw-play` (PipeWire) and the freedesktop sound theme, for the alert sound
- A Nerd Font for the bar icons

Arch:

```sh
sudo pacman -S python-gobject gtk4 libadwaita gtk4-layer-shell libnotify pipewire sound-theme-freedesktop
```

## Install

1. Clone and run the installer. It copies the scripts to `~/.config/waybar/pomodoro/`.

   ```sh
   git clone https://github.com/SailorMaya/waybar-pomodoro.git
   cd waybar-pomodoro
   ./install.sh
   ```

2. Add the module to your Waybar config, for example `~/.config/waybar/config.jsonc`:

   ```jsonc
   {
     "include": ["~/.config/waybar/pomodoro/modules/pomodoro.jsonc"],
     "modules-left": ["custom/pomodoro"]
   }
   ```

   If your config already has an `include` list or `modules-left`, add these entries to the existing ones.

3. Optionally, copy the rules from `style.css` into your Waybar `style.css`, or paste them into your HyDE `user-style.css`.

4. Reload Waybar:

   ```sh
   pkill -SIGUSR2 waybar
   ```

To update later, pull and run `./install.sh` again. It replaces the scripts but keeps your module file, and your timer settings stay in the state file.

## Command line

```
pomodoro.py            print the Waybar JSON (Waybar runs this every second)
pomodoro.py toggle     start / pause
pomodoro.py reset      back to a fresh focus session
pomodoro.py skip       jump to the next phase
pomodoro.py up|down    focus length ±5 min (only while stopped)
pomodoro-popup.py      open or close the popup
pomodoro-popup.py --big  open the big window
```

You can bind these to keys in Hyprland, for example to start or pause with a shortcut.

## Notes

- **Signal 12:** the scripts refresh the bar with `pkill -RTMIN+12 waybar`. If another module already uses signal 12, change it in `modules/pomodoro.jsonc` and in `refresh_bar()` in `pomodoro.py`.
- **Sound:** to use a different sound, change `SOUND` at the top of `pomodoro.py`.
- **Popup never appears and python3 sits at 100% CPU:** check for a stray `settings.ini` in your GTK theme's `gtk-4.0` folder (`~/.config/gtk-4.0/settings.ini` is often a symlink into the theme). KDE's GTK settings module or nwg-look can write one. Some GTK 4.24 versions hang on it; moving the file away fixes it.

## Credits

Made by [SailorMaya](https://github.com/SailorMaya) together with [Claude](https://claude.com/claude-code) (Anthropic), which wrote much of the code.

## License

[MIT](LICENSE)
