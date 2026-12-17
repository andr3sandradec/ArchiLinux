#!/usr/bin/env python3
"""Compact click-through spinning crimson loader shown while an app is launching.

Automatically closes the moment a new Niri window appears (or after 3.5s max).
"""

import os
import sys

if "libgtk4-layer-shell" not in os.environ.get("LD_PRELOAD", ""):
    env = os.environ.copy()
    env["LD_PRELOAD"] = "/usr/lib/libgtk4-layer-shell.so"
    os.execvpe(sys.executable, [sys.executable, __file__, *sys.argv[1:]], env)

from ctypes import CDLL

try:
    CDLL("libgtk4-layer-shell.so")
except OSError:
    pass

import json
import math
import subprocess
import time
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk
from gi.repository import Gtk4LayerShell as LayerShell

CSS = b"""
window.spin-win, window.spin-win.background {
    background-color: transparent;
    background-image: none;
    box-shadow: none;
}
.spin-pill {
    background-color: rgba(10, 10, 15, 0.94);
    border: 1.5px solid #dc143c;
    border-radius: 999px;
    padding: 8px 18px 8px 12px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.72);
}
.spin-lbl {
    color: #ffffff;
    font-size: 13px;
    font-weight: 700;
}
"""


def get_window_ids() -> set[int]:
    try:
        out = subprocess.check_output(["niri", "msg", "--json", "windows"], text=True, timeout=0.8)
        return {w["id"] for w in json.loads(out)}
    except Exception:
        return set()


class LaunchSpinnerApp(Gtk.Application):
    def __init__(self, app_name: str):
        super().__init__(
            application_id="local.niri.LaunchSpinner",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.app_name = (app_name or "aplicación").strip()
        if len(self.app_name) > 28:
            self.app_name = self.app_name[:27] + "…"
        self.initial_ids = get_window_ids()
        self.start_ts = time.monotonic()
        self.angle = 0.0
        self.win = None
        self.area = None

    def _draw_ring(self, _area, cr, w, h):
        cx, cy = w / 2.0, h / 2.0
        r = min(w, h) * 0.36
        cr.set_line_width(3.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
        cr.arc(cx, cy, r, 0, math.tau)
        cr.stroke()

        cr.set_line_cap(1)  # CAIRO_LINE_CAP_ROUND
        cr.set_source_rgba(0.95, 0.14, 0.32, 1.0)
        cr.arc(cx, cy, r, self.angle, self.angle + math.pi * 1.35)
        cr.stroke()

    def _tick(self):
        self.angle = (self.angle + 0.18) % math.tau
        if self.area is not None:
            self.area.queue_draw()
        elapsed = time.monotonic() - self.start_ts
        if elapsed >= 3.6:
            if self.win:
                self.win.close()
            self.quit()
            return False
        return True

    def _check_window(self):
        elapsed = time.monotonic() - self.start_ts
        if elapsed >= 0.45:
            cur = get_window_ids()
            if cur - self.initial_ids:
                if self.win:
                    self.win.close()
                self.quit()
                return False
        return elapsed < 3.6

    def do_activate(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        win = Gtk.Window(application=self)
        win.add_css_class("spin-win")
        win.set_decorated(False)
        self.win = win

        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "niri-launch-spinner")
        LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(win, -1)
        LayerShell.set_anchor(win, LayerShell.Edge.BOTTOM, True)
        LayerShell.set_margin(win, LayerShell.Edge.BOTTOM, 66)

        pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        pill.add_css_class("spin-pill")

        area = Gtk.DrawingArea()
        area.set_size_request(24, 24)
        area.set_draw_func(self._draw_ring)
        self.area = area

        lbl = Gtk.Label(label=f"Abriendo {self.app_name}...")
        lbl.add_css_class("spin-lbl")

        pill.append(area)
        pill.append(lbl)
        win.set_child(pill)

        # Make surface completely click-through once mapped
        def make_clickthrough(*_args):
            surf = win.get_surface()
            if surf is not None:
                try:
                    import cairo
                    surf.set_input_region(cairo.Region())
                except Exception:
                    pass

        win.connect("map", make_clickthrough)
        win.present()

        GLib.timeout_add(16, self._tick)
        GLib.timeout_add(180, self._check_window)


if __name__ == "__main__":
    name = " ".join(sys.argv[1:]).strip() if len(sys.argv) > 1 else "aplicación"
    LaunchSpinnerApp(name).run(None)
