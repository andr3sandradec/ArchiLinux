#!/usr/bin/env python3
"""Universal crimson-black right-click window action menu for Niri (Alt + Right-Click).

Uses gtk4-layer-shell OVERLAY on every connected monitor so:
- Captures the EXACT Wayland pointer coordinates on whichever monitor the cursor is on
- Opens directly BELOW the click (flips up/left only near screen edges)
- Clicking ANYWHERE outside the menu on EITHER monitor immediately closes it
- Pressing Escape immediately closes it
"""

from ctypes import CDLL

try:
    CDLL("libgtk4-layer-shell.so")
except OSError:
    pass

import json
import os
import signal
import subprocess
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk
from gi.repository import Gtk4LayerShell as LayerShell

MINIMIZE_SCRIPT = os.path.expanduser("~/.config/niri/scripts/minimize.py")
PID_FILE = "/tmp/niri_window_menu.pid"
MENU_W = 264
MENU_H = 316

CSS = b"""
window.menu-backdrop, window.menu-backdrop.background {
    background-color: rgba(0, 0, 0, 0.004);
    background-image: none;
    box-shadow: none;
}
.menu-card {
    background-color: rgba(44, 44, 44, 0.96);
    color: #ffffff;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 8px;
    padding: 6px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.58);
}
.win-hdr {
    font-size: 13px;
    font-weight: 600;
    color: #60cdff;
    padding: 4px 8px;
}
separator.menu-sep {
    background-color: rgba(255, 255, 255, 0.09);
    min-height: 1px;
    margin-top: 3px;
    margin-bottom: 3px;
}
button.act-btn {
    background: transparent;
    border: none;
    border-radius: 5px;
    color: #ffffff;
    padding: 7px 12px;
    font-size: 13px;
    font-weight: 400;
}
button.act-btn:hover {
    background-color: rgba(255, 255, 255, 0.08);
    color: #ffffff;
}
button.act-danger:hover {
    background-color: #c42b1c;
    color: #ffffff;
}
"""


def niri_json(*args: str):
    out = subprocess.check_output(["niri", "msg", "--json", *args], text=True)
    return json.loads(out)


def niri_action(*args: str):
    subprocess.run(["niri", "msg", "action", *args], check=False)


def read_proc_cmdline(pid: int) -> list[str]:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            raw = f.read().split(b"\x00")
            return [p.decode("utf-8", errors="ignore") for p in raw if p]
    except Exception:
        return []


def replace_previous_instance():
    try:
        if os.path.exists(PID_FILE):
            with open(PID_FILE, "r", encoding="utf-8") as f:
                old_pid = int(f.read().strip())
            if old_pid != os.getpid():
                os.kill(old_pid, signal.SIGTERM)
    except Exception:
        pass
    try:
        with open(PID_FILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass


class WindowMenuApp(Gtk.Application):
    def __init__(self, target_win: dict, target_output: str):
        super().__init__(
            application_id="local.niri.WindowActionMenu",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.target = target_win
        self.target_output = target_output
        self.windows: list[dict] = []
        self.placed_real = False
        self.active_card = None
        self.active_fixed = None
        self.active_win_entry = None
        self.menu_pos = (0, 0)
        self.closing = False

    def dismiss_all(self):
        if self.closing:
            return
        self.closing = True
        for entry in list(self.windows):
            try:
                entry["win"].close()
            except Exception:
                pass
        self.quit()

    def build_card(self) -> Gtk.Box:
        wid = self.target["id"]
        wid_str = str(wid)
        pid = self.target.get("pid")
        title = (self.target.get("title") or self.target.get("app_id") or "Ventana").strip()
        if len(title) > 26:
            title = title[:25] + "…"

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        card.add_css_class("menu-card")
        card.set_size_request(MENU_W, -1)

        hdr = Gtk.Label(label=f"🪟  {title}")
        hdr.add_css_class("win-hdr")
        hdr.set_xalign(0.0)
        card.append(hdr)

        def add_sep():
            s = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            s.add_css_class("menu-sep")
            card.append(s)

        def run_for_target(fn):
            self.dismiss_all()
            niri_action("focus-window", "--id", wid_str)
            fn()

        def do_minimize():
            subprocess.Popen(["python3", MINIMIZE_SCRIPT, "hide"], start_new_session=True)

        def do_maximize():
            subprocess.Popen(["python3", MINIMIZE_SCRIPT, "toggle-max"], start_new_session=True)

        def do_fullscreen():
            subprocess.Popen(["python3", MINIMIZE_SCRIPT, "toggle-fullscreen"], start_new_session=True)

        def do_move_other_screen():
            other = "HDMI-A-1" if self.target_output == "HDMI-A-2" else "HDMI-A-2"
            niri_action("move-window-to-monitor", "--id", wid_str, other)
            niri_action("focus-window", "--id", wid_str)

        def do_reload_app():
            cmd = read_proc_cmdline(int(pid)) if pid else []
            niri_action("close-window", "--id", wid_str)
            if cmd:
                subprocess.Popen(
                    [
                        "python3",
                        "-c",
                        f"import time, subprocess; time.sleep(0.6); subprocess.Popen({cmd!r}, start_new_session=True)",
                    ],
                    start_new_session=True,
                )

        def do_close():
            niri_action("close-window", "--id", wid_str)

        def do_force_kill():
            if pid:
                try:
                    os.kill(int(pid), signal.SIGKILL)
                except Exception:
                    pass

        other_label = "Samsung (Derecha)" if self.target_output == "HDMI-A-2" else "LG UltraGear (Izquierda)"

        entries = [
            None,
            ("—   Minimizar ventana", lambda: run_for_target(do_minimize), False),
            ("□   Maximizar / Restaurar", lambda: run_for_target(do_maximize), False),
            ("⛶   Pantalla completa real", lambda: run_for_target(do_fullscreen), False),
            (f"⇄   Mover a {other_label}", lambda: run_for_target(do_move_other_screen), False),
            None,
            ("↻   Recargar / Reiniciar app", lambda: run_for_target(do_reload_app), False),
            ("✕   Cerrar ventana", lambda: run_for_target(do_close), True),
            ("☠   Forzar cierre (Matar)", lambda: run_for_target(do_force_kill), True),
        ]

        for item in entries:
            if item is None:
                add_sep()
                continue
            label, cb, danger = item
            btn = Gtk.Button(label=label)
            btn.add_css_class("act-btn")
            if danger:
                btn.add_css_class("act-danger")
            btn.set_halign(Gtk.Align.FILL)
            ch = btn.get_child()
            if isinstance(ch, Gtk.Label):
                ch.set_xalign(0.0)
            btn.connect("clicked", lambda _b, fn=cb: fn())
            card.append(btn)

        return card

    def place_menu(self, entry: dict, x: float, y: float, is_real: bool):
        if self.closing:
            return
        if is_real and self.placed_real:
            return
        if not is_real and (self.placed_real or self.active_card is not None):
            return

        if is_real:
            self.placed_real = True

        # Remove any previous fallback card if real pointer coordinates arrived later
        if self.active_card is not None and self.active_fixed is not None:
            try:
                self.active_fixed.remove(self.active_card)
            except Exception:
                pass
            self.active_card = None
            self.active_fixed = None

        sw = entry["w"]
        sh = entry["h"]
        fixed = entry["fixed"]

        card = self.build_card()
        _, nat_h, _, _ = card.measure(Gtk.Orientation.VERTICAL, MENU_W)
        ch = nat_h if nat_h > 40 else MENU_H

        # Position DIRECTLY BELOW the click point (just like Windows context menus)
        px = int(x)
        py = int(y) + 4

        # Flip left only if it would overflow the right edge
        if px + MENU_W > sw - 10:
            px = max(10, int(x) - MENU_W)
        else:
            px = max(10, px)

        # Flip above only if it would overflow the bottom taskbar area
        if py + ch > sh - 54:
            py = max(10, int(y) - ch - 4)
        else:
            py = max(10, py)

        self.menu_pos = (px, py)
        self.active_card = card
        self.active_fixed = fixed
        self.active_win_entry = entry

        fixed.put(card, px, py)

    def poll_device_position(self):
        if self.closing or self.placed_real:
            return False
        display = Gdk.Display.get_default()
        if not display:
            return False
        seat = display.get_default_seat()
        pointer = seat.get_pointer() if seat else None
        if not pointer:
            return False

        for entry in self.windows:
            surface = entry["win"].get_surface()
            if surface is None:
                continue
            try:
                ok, px, py, _mask = surface.get_device_position(pointer)
            except Exception:
                ok = False
            if ok and 0 <= px <= entry["w"] and 0 <= py <= entry["h"]:
                self.place_menu(entry, px, py, is_real=True)
                return False

        self.poll_tries += 1
        if self.poll_tries >= 30:
            # Ultimate safety fallback (~450ms after map) only if pointer is somehow off all outputs
            if not self.placed_real and self.active_card is None and self.windows:
                fallback = next(
                    (e for e in self.windows if e["connector"] == self.target_output),
                    self.windows[0],
                )
                self.place_menu(
                    fallback,
                    fallback["w"] / 2 - MENU_W / 2,
                    fallback["h"] / 2 - MENU_H / 2,
                    is_real=False,
                )
            return False
        return True

    def do_activate(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        display = Gdk.Display.get_default()
        Gtk.StyleContext.add_provider_for_display(
            display,
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        self.poll_tries = 0
        monitors_model = display.get_monitors() if display else None
        monitors = []
        if monitors_model:
            for i in range(monitors_model.get_n_items()):
                m = monitors_model.get_item(i)
                if m is not None:
                    monitors.append(m)

        if not monitors:
            monitors = [None]

        for mon in monitors:
            win = Gtk.Window(application=self)
            win.add_css_class("menu-backdrop")
            win.set_decorated(False)

            LayerShell.init_for_window(win)
            LayerShell.set_namespace(win, "niri-window-action-menu")
            LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
            LayerShell.set_exclusive_zone(win, -1)

            connector = ""
            sw, sh = 1920, 1080
            if mon is not None:
                LayerShell.set_monitor(win, mon)
                connector = mon.get_connector() or ""
                geom = mon.get_geometry()
                sw = max(800, geom.width)
                sh = max(600, geom.height)

            # Give keyboard exclusivity to target monitor (or first) so Escape always works
            if connector == self.target_output or len(monitors) == 1:
                LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
            else:
                LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.ON_DEMAND)

            LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
            LayerShell.set_anchor(win, LayerShell.Edge.BOTTOM, True)
            LayerShell.set_anchor(win, LayerShell.Edge.LEFT, True)
            LayerShell.set_anchor(win, LayerShell.Edge.RIGHT, True)

            key_ctrl = Gtk.EventControllerKey.new()

            def on_key(_c, keyval, _keycode, _state):
                if keyval == Gdk.KEY_Escape:
                    self.dismiss_all()
                    return True
                return False

            key_ctrl.connect("key-pressed", on_key)
            win.add_controller(key_ctrl)

            fixed = Gtk.Fixed()
            fixed.set_hexpand(True)
            fixed.set_vexpand(True)
            win.set_child(fixed)

            entry = {
                "win": win,
                "fixed": fixed,
                "connector": connector,
                "w": sw,
                "h": sh,
            }
            self.windows.append(entry)

            # Capture exact cursor coordinates on Wayland pointer enter / motion
            motion = Gtk.EventControllerMotion.new()
            motion.connect("enter", lambda _c, x, y, e=entry: self.place_menu(e, x, y, is_real=True))
            motion.connect("motion", lambda _c, x, y, e=entry: self.place_menu(e, x, y, is_real=True))
            fixed.add_controller(motion)

            # Clicking anywhere outside the menu card immediately closes the menu
            for btn_num in (1, 2, 3):
                click = Gtk.GestureClick.new()
                click.set_button(btn_num)

                def on_bg_click(_g, _n, cx, cy, e=entry):
                    if self.active_card is None or self.active_win_entry is not e:
                        self.dismiss_all()
                        return
                    mx, my = self.menu_pos
                    alloc = self.active_card.get_allocation()
                    cw = alloc.width if alloc.width > 0 else MENU_W
                    ch = alloc.height if alloc.height > 0 else MENU_H
                    if not (mx <= cx <= mx + cw and my <= cy <= my + ch):
                        self.dismiss_all()

                click.connect("pressed", on_bg_click)
                fixed.add_controller(click)

            win.present()

        # Poll Wayland pointer position right after map in case enter fired before handler
        GLib.timeout_add(15, self.poll_device_position)


def main():
    replace_previous_instance()
    try:
        target = niri_json("focused-window")
    except Exception:
        return
    if not target:
        return
    target_out = "HDMI-A-2"
    try:
        workspaces = niri_json("workspaces")
        ws = next((w for w in workspaces if w.get("id") == target.get("workspace_id")), None)
        if ws and ws.get("output"):
            target_out = ws["output"]
    except Exception:
        pass
    WindowMenuApp(target, target_out).run(None)


if __name__ == "__main__":
    main()
