#!/usr/bin/env python3
"""Pomodoro timer for Waybar (custom/pomodoro). The popup is pomodoro-popup.py.

  pomodoro.py            print Waybar JSON (run every second by Waybar)
  pomodoro.py toggle     start / pause
  pomodoro.py reset      back to a fresh focus session
  pomodoro.py skip       jump to the next phase
  pomodoro.py up|down    focus length +/- 5 min (only while stopped)
"""
import fcntl, json, os, subprocess, sys, time
from contextlib import contextmanager
from datetime import date

STATE_DIR = os.path.expanduser("~/.local/state/pomodoro")
STATE = os.path.join(STATE_DIR, "state.json")
SOUND = "/usr/share/sounds/freedesktop/stereo/complete.oga"
DEFAULTS = {"work_min": 25, "short_min": 5, "long_min": 15, "every": 4,
            "auto_break": True, "auto_work": False, "sound": True}
LIMITS = {"work_min": (1, 180), "short_min": (1, 60), "long_min": (1, 90), "every": (1, 12)}
PHASE_KEY = {"work": "work_min", "short": "short_min", "long": "long_min"}
PHASE_NAME = {"work": "Focus", "short": "Short break", "long": "Long break"}
ICON = {"work": "󰔟", "paused": "󰏤", "idle": "󰔛", "break": "󰅶"}


def phase_len(s, phase=None):
    return s["cfg"][PHASE_KEY[phase or s["phase"]]] * 60


def fresh(cfg=None, done=0, day=None):
    s = {"cfg": {**DEFAULTS, **(cfg or {})}, "phase": "work", "running": False, "ends": 0,
         "cycle": 0, "done": done, "day": day or str(date.today())}
    s["remaining"] = s["total"] = phase_len(s)
    return s


def load():
    try:
        with open(STATE) as f:
            old = json.load(f)
    except (OSError, ValueError):
        return fresh()
    cfg = {**DEFAULTS, **old.get("cfg", {})}
    if "cfg" not in old and "work_min" in old:        # state from the first version
        cfg["work_min"] = old["work_min"]
    s = {**fresh(cfg), **{k: v for k, v in old.items() if k not in ("cfg", "work_min")}, "cfg": cfg}
    if s["phase"] == "break":
        s["phase"] = "short"
    s.setdefault("total", phase_len(s))
    if s["day"] != str(date.today()):
        s["day"], s["done"] = str(date.today()), 0
    return s


def save(s):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f)
    os.replace(tmp, STATE)


@contextmanager
def locked():
    """Load, let the caller change, process a finished timer, save: all under a lock."""
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(STATE + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        s = load()
        before = json.dumps(s, sort_keys=True)
        yield s
        tick(s)
        if json.dumps(s, sort_keys=True) != before:    # Waybar polls every second: don't rewrite an unchanged file
            save(s)


def refresh_bar():
    subprocess.run(["pkill", "-RTMIN+12", "-x", "waybar"], stderr=subprocess.DEVNULL)


def alert(s, title, body):
    subprocess.Popen(["notify-send", "-a", "Pomodoro", "-i", "alarm-symbolic", title, body],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if s["cfg"]["sound"] and os.path.exists(SOUND):
        subprocess.Popen(["pw-play", SOUND], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def left(s):
    return max(0, round(s["ends"] - time.time())) if s["running"] else s["remaining"]


def untouched(s):
    return not s["running"] and s["remaining"] == s["total"]


def set_phase(s, phase, run):
    s["phase"] = phase
    s["remaining"] = s["total"] = phase_len(s)
    s["running"] = run
    s["ends"] = time.time() + s["total"] if run else 0


def next_phase(s, finished):
    """finished=True when the timer ran out (counts the pomodoro and notifies)."""
    was_running = s["running"]
    if s["phase"] == "work":
        if finished:
            s["done"] += 1
            s["cycle"] += 1
        long_break = s["cycle"] > 0 and s["cycle"] % s["cfg"]["every"] == 0 and finished
        set_phase(s, "long" if long_break else "short",
                  s["cfg"]["auto_break"] if finished else was_running)
        if finished:
            mins = s["total"] // 60
            alert(s, "Pomodoro done 🍅",
                  f"Time for a {mins} minute {'long ' if long_break else ''}break." +
                  ("" if s["running"] else " Click the timer to start it."))
    else:
        set_phase(s, "work", s["cfg"]["auto_work"] if finished else was_running)
        if finished:
            alert(s, "Break over", "Focus time!" if s["running"]
                  else "Click the timer to start the next pomodoro.")


def tick(s):
    if s["running"] and time.time() >= s["ends"]:
        next_phase(s, finished=True)


def toggle(s):
    if s["running"]:
        s.update(running=False, remaining=left(s))
    else:
        s.update(running=True, ends=time.time() + s["remaining"])


def reset(s):
    s.update(fresh(s["cfg"], s["done"], s["day"]))


def set_cfg(s, key, value):
    if key in LIMITS:
        lo, hi = LIMITS[key]
        value = min(hi, max(lo, int(value)))
    s["cfg"][key] = value
    # a timer that hasn't started yet follows the new length right away
    if key == PHASE_KEY.get(s["phase"]) and untouched(s):
        s["remaining"] = s["total"] = phase_len(s)


def status(s):
    secs = left(s)
    if s["phase"] != "work":
        icon, cls = ICON["break"], ["break"] + ([] if s["running"] else ["paused"])
    elif s["running"]:
        icon, cls = ICON["work"], ["work"]
    elif untouched(s):
        icon, cls = ICON["idle"], ["idle"]
    else:
        icon, cls = ICON["paused"], ["paused"]
    state = "running" if s["running"] else ("ready" if untouched(s) else "paused")
    tip = (f"{PHASE_NAME[s['phase']]} · {state}\n"
           f"Done today: {s['done']} 🍅\n\n"
           "Left click: open timer\nRight click: start / pause\n"
           "Middle click: skip\nScroll: focus length ±5 min (when stopped)")
    return {"text": f"{icon} {secs // 60:02d}:{secs % 60:02d}", "class": cls, "tooltip": tip}


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    with locked() as s:
        if cmd == "toggle":
            toggle(s)
        elif cmd == "reset":
            reset(s)
        elif cmd == "skip":
            next_phase(s, finished=False)
        elif cmd in ("up", "down") and s["phase"] == "work" and untouched(s):
            set_cfg(s, "work_min", s["cfg"]["work_min"] + (5 if cmd == "up" else -5))
    if cmd == "status":
        print(json.dumps(status(s), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
