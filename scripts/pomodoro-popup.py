#!/usr/bin/env python3
"""Pomodoro popup for Waybar: click the timer to open, click again / Esc / click away to close."""
import json, math, os, subprocess, sys

LS = next((p for p in ("/usr/lib/libgtk4-layer-shell.so", "/usr/lib64/libgtk4-layer-shell.so",
                        "/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so",
                        "/usr/lib/aarch64-linux-gnu/libgtk4-layer-shell.so") if os.path.exists(p)), None)
# gtk4-layer-shell has to be loaded before libwayland, so re-run ourselves with it preloaded
if "--big" not in sys.argv and LS and LS not in os.environ.get("LD_PRELOAD", ""):
    env = dict(os.environ, LD_PRELOAD=(LS + " " + os.environ.get("LD_PRELOAD", "")).strip(),
               LAYER_SHELL_ORIG_PRELOAD=os.environ.get("LD_PRELOAD", ""))
    os.execve(sys.executable, [sys.executable] + sys.argv, env)
if "LAYER_SHELL_ORIG_PRELOAD" in os.environ:
    # Loaded at startup now. Don't pass it on to the programs this script starts (hyprctl & co.):
    # it would load GTK4 into each of them.
    _orig_preload = os.environ.pop("LAYER_SHELL_ORIG_PRELOAD")
    if _orig_preload:
        os.environ["LD_PRELOAD"] = _orig_preload
    else:
        os.environ.pop("LD_PRELOAD", None)

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import pomodoro as P  # noqa: E402

import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402
try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as Layer
except (ValueError, ImportError):
    Layer = None

APP_ID = "io.github.sailormaya.Pomodoro"
WIDTH = 340
BREAK_RGB = (0.56, 0.84, 0.58)
PRESETS = [("25 / 5", 25, 5, 15), ("50 / 10", 50, 10, 20), ("90 / 20", 90, 20, 30)]

CSS = b"""
window.pomo, window.pomo.background, window.pomo.csd, window.pomo.solid-csd,
window.pomo > contents, window.pomo decoration {
  background: none; background-color: transparent; box-shadow: none; border: none; outline: none;
}
.pomo-card {
  background: alpha(@window_bg_color, 0.97);
  border-radius: 20px;
  border: 1px solid alpha(@accent_color, 0.35);
  box-shadow: 0 6px 18px rgba(0,0,0,0.35);
  padding: 16px;
  margin: 4px 10px 14px 10px;
}
.pomo-time { font-size: 40px; font-weight: 700; font-feature-settings: "tnum"; }
.pomo-phase { font-weight: 700; letter-spacing: 1px; }
.pomo-dot { min-width: 10px; min-height: 10px; border-radius: 99px; background: alpha(@window_fg_color, 0.18); }
.pomo-dot.filled { background: @accent_color; }
.pomo-main { min-width: 110px; min-height: 40px; border-radius: 99px; font-weight: 700; }
.pomo-round { min-width: 40px; min-height: 40px; border-radius: 99px; }
.pomo-preset { border-radius: 99px; padding: 2px 12px; }
.pomo-popout { min-width: 28px; min-height: 28px; padding: 0; border-radius: 99px; }
window.pomo-big .pomo-main { min-width: 180px; min-height: 60px; font-size: 22px; }
window.pomo-big .pomo-round { min-width: 60px; min-height: 60px; }
window.pomo-big .pomo-today { font-size: 16px; }
"""


def hypr_json(*args):
    try:
        return json.loads(subprocess.run(["hyprctl", *args, "-j"], capture_output=True,
                                         text=True, timeout=1).stdout)
    except Exception:
        return None


class Popup(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Pomodoro")
        self.add_css_class("pomo")
        self.set_default_size(WIDTH, -1)
        self.set_resizable(False)
        self._was_active = False
        self._building = True
        self.layer = Layer is not None and Layer.is_supported()
        if self.layer:
            self.setup_layer()

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.add_css_class("pomo-card")
        self.set_content(card)

        # header: phase + today count
        head = Gtk.Box(spacing=8)
        self.phase_lbl = Gtk.Label(xalign=0, hexpand=True)
        self.phase_lbl.add_css_class("pomo-phase")
        self.today_lbl = Gtk.Label(xalign=1)
        self.today_lbl.add_css_class("dim-label")
        head.append(self.phase_lbl)
        head.append(self.today_lbl)
        pop = Gtk.Button(icon_name="view-fullscreen-symbolic",
                         tooltip_text="Pop out: big timer window (stays in sync)")
        pop.add_css_class("flat")
        pop.add_css_class("pomo-popout")
        pop.connect("clicked", self.on_popout)
        head.append(pop)
        card.append(head)

        # ring with time
        self.ring = Gtk.DrawingArea(content_width=190, content_height=190, halign=Gtk.Align.CENTER)
        self.ring.set_draw_func(self.draw_ring)
        over = Gtk.Overlay(halign=Gtk.Align.CENTER)
        over.set_child(self.ring)
        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                      halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.time_lbl = Gtk.Label()
        self.time_lbl.add_css_class("pomo-time")
        self.dots = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        mid.append(self.time_lbl)
        mid.append(self.dots)
        over.add_overlay(mid)
        card.append(over)

        # controls
        ctl = Gtk.Box(spacing=14, halign=Gtk.Align.CENTER)
        reset = self.round_button("view-refresh-symbolic", "Reset", lambda *_: self.act(P.reset))
        self.main_btn = Gtk.Button()
        self.main_btn.add_css_class("pomo-main")
        self.main_btn.add_css_class("suggested-action")
        self.main_btn.connect("clicked", lambda *_: self.act(P.toggle))
        skip = self.round_button("media-skip-forward-symbolic", "Skip to next phase",
                                 lambda *_: self.act(lambda s: P.next_phase(s, finished=False)))
        for w in (reset, self.main_btn, skip):
            ctl.append(w)
        card.append(ctl)

        # presets
        pre = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        for label, w, sh, lo in PRESETS:
            b = Gtk.Button(label=label)
            b.add_css_class("pomo-preset")
            b.set_tooltip_text(f"{w} min focus, {sh} min breaks, {lo} min long break")
            b.connect("clicked", self.on_preset, w, sh, lo)
            pre.append(b)
        card.append(pre)

        # settings
        with P.locked() as s:
            cfg = dict(s["cfg"])
        settings = Adw.PreferencesGroup()
        self.dur_row = Adw.ExpanderRow(title="Durations")
        self.dur_row.add_prefix(Gtk.Image(icon_name="alarm-symbolic"))
        settings.add(self.dur_row)
        self.spins = {}
        for key, title, sub in (("work_min", "Focus", "minutes"),
                                ("short_min", "Short break", "minutes"),
                                ("long_min", "Long break", "minutes"),
                                ("every", "Long break every", "pomodoros")):
            lo, hi = P.LIMITS[key]
            row = Adw.SpinRow.new_with_range(lo, hi, 1)
            row.set_title(title)
            row.set_subtitle(sub)
            row.set_value(cfg[key])
            row.connect("notify::value", self.on_spin, key)
            self.dur_row.add_row(row)
            self.spins[key] = row
        beh = Adw.ExpanderRow(title="Behaviour", subtitle="Auto-start and sound")
        beh.add_prefix(Gtk.Image(icon_name="emblem-system-symbolic"))
        settings.add(beh)
        for key, title in (("auto_break", "Start breaks automatically"),
                           ("auto_work", "Start focus after a break"),
                           ("sound", "Play a sound")):
            row = Adw.SwitchRow(title=title, active=cfg[key])
            row.connect("notify::active", self.on_switch, key)
            beh.add_row(row)
        card.append(settings)
        # hidden label: its text colour is the theme accent, used for the ring
        self.accent_probe = Gtk.Label(visible=False)
        self.accent_probe.add_css_class("accent")
        card.append(self.accent_probe)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)
        self.connect("notify::is-active", self.on_active)

        self._building = False
        self.state = None
        self.refresh()
        GLib.timeout_add(250, self.refresh)

    # ---------- layer shell placement: under the bar, centred on the mouse ----------
    def setup_layer(self):
        Layer.init_for_window(self)
        Layer.set_namespace(self, "pomodoro")
        Layer.set_layer(self, Layer.Layer.OVERLAY)
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.ON_DEMAND)
        Layer.set_anchor(self, Layer.Edge.TOP, True)
        Layer.set_anchor(self, Layer.Edge.LEFT, True)
        x = 8
        cur, mons = hypr_json("cursorpos"), hypr_json("monitors")

        def size(m):                      # logical size; rotated monitors swap width/height
            w, h = m["width"] / m["scale"], m["height"] / m["scale"]
            return (h, w) if m.get("transform", 0) % 2 else (w, h)
        if cur and mons:
            mon = next((m for m in mons if m["x"] <= cur["x"] < m["x"] + size(m)[0]
                        and m["y"] <= cur["y"] < m["y"] + size(m)[1]),
                       next((m for m in mons if m.get("focused")), mons[0]))
            mw = size(mon)[0]
            x = int(min(max(8, cur["x"] - mon["x"] - WIDTH / 2), mw - WIDTH - 8))
            disp = Gdk.Display.get_default()
            for i in range(disp.get_monitors().get_n_items()):
                gm = disp.get_monitors().get_item(i)
                if gm.get_connector() == mon["name"]:
                    Layer.set_monitor(self, gm)
        Layer.set_margin(self, Layer.Edge.LEFT, x)
        Layer.set_margin(self, Layer.Edge.TOP, 0)

    def round_button(self, icon, tip, cb):
        b = Gtk.Button(icon_name=icon, tooltip_text=tip, valign=Gtk.Align.CENTER)
        b.add_css_class("pomo-round")
        b.add_css_class("flat")
        b.connect("clicked", cb)
        return b

    # ---------- actions ----------
    def act(self, fn):
        with P.locked() as s:
            fn(s)
        P.refresh_bar()
        self.refresh()

    def on_spin(self, row, _p, key):
        if not self._building:
            self.act(lambda s: P.set_cfg(s, key, row.get_value()))

    def on_switch(self, row, _p, key):
        if not self._building:
            self.act(lambda s: P.set_cfg(s, key, row.get_active()))

    def on_preset(self, _b, work, short, long_):
        self._building = True
        for key, v in (("work_min", work), ("short_min", short), ("long_min", long_)):
            self.spins[key].set_value(v)
        self._building = False

        def apply(s):
            for key, v in (("work_min", work), ("short_min", short), ("long_min", long_)):
                P.set_cfg(s, key, v)
        self.act(apply)

    def on_popout(self, *_):
        subprocess.Popen([sys.executable, os.path.realpath(__file__), "--big"],
                         start_new_session=True)
        mark_closed()
        self.close()

    def on_key(self, _c, keyval, _code, _mods):
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        if keyval == Gdk.KEY_space and not isinstance(self.get_focus(), Gtk.Text):
            self.act(P.toggle)
            return True
        return False

    def on_active(self, *_):
        if self.is_active():
            self._was_active = True
        elif self._was_active and self.layer:   # clicked somewhere else
            mark_closed()
            self.close()

    # ---------- display ----------
    def refresh(self):
        try:
            with P.locked() as s:
                pass
        except OSError:
            return True
        self.state = s
        secs = P.left(s)
        self.time_lbl.set_label(f"{secs // 60:02d}:{secs % 60:02d}")
        self.phase_lbl.set_label(P.PHASE_NAME[s["phase"]].upper())
        self.today_lbl.set_label(f"{s['done']} 🍅 today")
        c = s["cfg"]
        self.dur_row.set_subtitle(f"{c['work_min']} / {c['short_min']} / {c['long_min']} min · "
                                  f"long break every {c['every']}")
        if s["running"]:
            self.main_btn.set_label("Pause")
        else:
            self.main_btn.set_label("Start" if P.untouched(s) else "Resume")
        every, done_in_set = s["cfg"]["every"], s["cycle"] % s["cfg"]["every"]
        if s["phase"] == "long":
            done_in_set = every
        self.ring.queue_draw()
        if getattr(self, "_dots", None) == (every, done_in_set):   # refresh runs 4x a second
            return True
        self._dots = (every, done_in_set)
        child = self.dots.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            self.dots.remove(child)
            child = nxt
        for i in range(min(every, 12)):
            d = Gtk.Box()
            d.add_css_class("pomo-dot")
            if i < done_in_set:
                d.add_css_class("filled")
            self.dots.append(d)
        self.dots.set_tooltip_text(f"{done_in_set} of {every} until the long break")
        self.ring.queue_draw()
        return True

    def draw_ring(self, _area, cr, w, h):
        s = self.state
        if not s:
            return
        frac = 1 - P.left(s) / s["total"] if s["total"] else 0
        cx, cy, r, lw = w / 2, h / 2, min(w, h) / 2 - 8, 10
        fg = self.get_color()
        cr.set_line_width(lw)
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.12)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        if s["phase"] == "work":
            a = self.accent_probe.get_color()
            rgb = (a.red, a.green, a.blue)
        else:
            rgb = BREAK_RGB
        cr.set_source_rgba(*rgb, 1 if s["running"] else 0.55)
        cr.set_line_cap(1)  # round
        if frac > 0:
            cr.arc(cx, cy, r, -math.pi / 2, -math.pi / 2 + 2 * math.pi * frac)
            cr.stroke()


class BigWindow(Adw.ApplicationWindow):
    """Maximized timer window. It reads the same state file as the bar, so it's always in sync."""

    def __init__(self, app):
        super().__init__(application=app, title="Pomodoro")
        self.add_css_class("pomo-big")
        self.set_default_size(960, 700)
        self.state = None

        view = Adw.ToolbarView()
        bar = Adw.HeaderBar()
        bar.add_css_class("flat")
        full = Gtk.Button(icon_name="view-fullscreen-symbolic", tooltip_text="Fullscreen (F11)")
        full.add_css_class("flat")
        full.connect("clicked", lambda *_: self.toggle_fullscreen())
        bar.pack_end(full)
        view.add_top_bar(bar)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=28,
                      margin_start=40, margin_end=40, margin_bottom=48)
        self.area = Gtk.DrawingArea(hexpand=True, vexpand=True)
        self.area.set_draw_func(self.draw)
        box.append(self.area)

        ctl = Gtk.Box(spacing=28, halign=Gtk.Align.CENTER)
        reset = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Reset",
                           valign=Gtk.Align.CENTER)
        reset.connect("clicked", lambda *_: self.act(P.reset))
        self.main_btn = Gtk.Button()
        self.main_btn.connect("clicked", lambda *_: self.act(P.toggle))
        skip = Gtk.Button(icon_name="media-skip-forward-symbolic", tooltip_text="Skip to next phase",
                          valign=Gtk.Align.CENTER)
        skip.connect("clicked", lambda *_: self.act(lambda s: P.next_phase(s, finished=False)))
        for b in (reset, skip):
            b.add_css_class("pomo-round")
            b.add_css_class("flat")
        self.main_btn.add_css_class("pomo-main")
        self.main_btn.add_css_class("suggested-action")
        for w in (reset, self.main_btn, skip):
            ctl.append(w)
        box.append(ctl)
        self.today_lbl = Gtk.Label()
        self.today_lbl.add_css_class("dim-label")
        self.today_lbl.add_css_class("pomo-today")
        box.append(self.today_lbl)
        self.accent_probe = Gtk.Label(visible=False)
        self.accent_probe.add_css_class("accent")
        box.append(self.accent_probe)
        view.set_content(box)
        self.set_content(view)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)
        self.maximize()
        GLib.timeout_add(400, self.hypr_maximize)
        self.refresh()
        GLib.timeout_add(250, self.refresh)

    def hypr_maximize(self):
        """Hyprland tiles new windows; ask it to maximize this one (like Super+F)."""
        cmd = ('hl.dsp.window.fullscreen({ mode = "maximized", action = "set", '
               f'window = "pid:{os.getpid()}" }})')
        try:
            out = subprocess.run(["hyprctl", "dispatch", cmd], capture_output=True,
                                 text=True, timeout=2).stdout.strip()
            if out != "ok":   # Hyprland before 0.57 (no Lua config): old dispatcher syntax
                subprocess.run(["hyprctl", "dispatch", "fullscreen", "1"], capture_output=True, timeout=2)
        except Exception:
            pass
        return False

    def toggle_fullscreen(self):
        if self.is_fullscreen():
            self.unfullscreen()
        else:
            self.fullscreen()

    def on_key(self, _c, keyval, _code, _mods):
        if keyval == Gdk.KEY_space:
            self.act(P.toggle)
        elif keyval == Gdk.KEY_F11:
            self.toggle_fullscreen()
        elif keyval == Gdk.KEY_Escape and self.is_fullscreen():
            self.unfullscreen()
        else:
            return False
        return True

    def act(self, fn):
        with P.locked() as s:
            fn(s)
        P.refresh_bar()
        self.refresh()

    def refresh(self):
        try:
            with P.locked() as s:
                pass
        except OSError:
            return True
        self.state = s
        if s["running"]:
            self.main_btn.set_label("Pause")
        else:
            self.main_btn.set_label("Start" if P.untouched(s) else "Resume")
        self.today_lbl.set_label(f"{s['done']} 🍅 today")
        secs = P.left(s)
        self.set_title(f"{secs // 60:02d}:{secs % 60:02d} · {P.PHASE_NAME[s['phase']]}")
        self.area.queue_draw()
        return True

    def text(self, cr, txt, size, cx, cy, rgba, weight="Bold"):
        lay = PangoCairo.create_layout(cr)
        lay.set_font_description(Pango.FontDescription.from_string(f"Sans {weight} {max(1, size):.0f}px"))
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_font_features_new("tnum"))
        attrs.insert(Pango.attr_letter_spacing_new(int(size * 0.04 * Pango.SCALE)))
        lay.set_attributes(attrs)
        lay.set_text(txt, -1)
        _ink, log = lay.get_pixel_extents()
        cr.set_source_rgba(*rgba)
        cr.move_to(cx - log.width / 2, cy - log.height / 2)
        PangoCairo.show_layout(cr, lay)

    def draw(self, _area, cr, w, h):
        s = self.state
        if not s:
            return
        secs = P.left(s)
        frac = 1 - secs / s["total"] if s["total"] else 0
        r = min(w, h) / 2 - 10
        lw = max(6, r * 0.055)
        r -= lw / 2
        cx, cy = w / 2, h / 2
        fg = self.get_color()
        fgc = (fg.red, fg.green, fg.blue)
        cr.set_line_width(lw)
        cr.set_source_rgba(*fgc, 0.10)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        if s["phase"] == "work":
            a = self.accent_probe.get_color()
            rgb = (a.red, a.green, a.blue)
        else:
            rgb = BREAK_RGB
        if frac > 0:
            cr.set_source_rgba(*rgb, 1 if s["running"] else 0.55)
            cr.set_line_cap(1)
            cr.arc(cx, cy, r, -math.pi / 2, -math.pi / 2 + 2 * math.pi * frac)
            cr.stroke()
        state = "" if s["running"] else ("  ·  ready" if P.untouched(s) else "  ·  paused")
        self.text(cr, P.PHASE_NAME[s["phase"]].upper() + state, r * 0.085, cx, cy - r * 0.36,
                  (*rgb, 1))
        self.text(cr, f"{secs // 60:02d}:{secs % 60:02d}", r * 0.42, cx, cy + r * 0.02, (*fgc, 1))
        every = s["cfg"]["every"]
        filled = every if s["phase"] == "long" else s["cycle"] % every
        n = min(every, 12)
        dr, gap = r * 0.025, r * 0.09
        x0 = cx - gap * (n - 1) / 2
        for i in range(n):
            cr.arc(x0 + i * gap, cy + r * 0.38, dr, 0, 2 * math.pi)
            if i < filled:
                a = self.accent_probe.get_color()
                cr.set_source_rgba(a.red, a.green, a.blue, 1)
            else:
                cr.set_source_rgba(*fgc, 0.18)
            cr.fill()


class BigApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID + ".Big", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.win = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        App.load_style()

    def do_activate(self):
        if not self.win:
            self.win = BigWindow(self)
        self.win.present()


CLOSED_MARK = os.path.join(P.STATE_DIR, "popup-closed")


def mark_closed():
    """Remember when the popup closed itself, so the click on the bar that caused it
    doesn't immediately open it again."""
    try:
        open(CLOSED_MARK, "w").close()
    except OSError:
        pass


def just_closed():
    try:
        import time
        return time.time() - os.path.getmtime(CLOSED_MARK) < 0.6
    except OSError:
        return False


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.win = None

    @staticmethod
    def load_style():
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.PREFER_DARK)
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)

    def do_startup(self):
        Adw.Application.do_startup(self)
        App.load_style()

    def do_activate(self):
        if self.win:                 # clicked the bar again: close
            self.win.close()
            return
        if just_closed():
            return
        self.win = Popup(self)
        self.win.connect("close-request", lambda *_: setattr(self, "win", None) or False)
        self.win.present()


if __name__ == "__main__":
    sys.exit((BigApp() if "--big" in sys.argv else App()).run(sys.argv[:1]))
