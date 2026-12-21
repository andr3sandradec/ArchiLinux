#!/usr/bin/env python3
"""Instant-open Windows 11-style Start Menu daemon for CachyOS + Niri (GTK4 + gtk4-layer-shell).

Architecture for ZERO lag & ZERO text flash:
- Runs preloaded in memory (`--daemon` in autostart.kdl) with apps/icons already built.
- Calling `start_menu.py toggle` (from Windows key / hand button) pings a Unix socket
  BEFORE importing GTK (~12ms), making the prebuilt window appear instantaneously!
- If the daemon is not running yet, it automatically starts itself and shows the menu.
"""

import os
import socket
import sys

SOCK_PATH = "/tmp/niri_start_menu.sock"


def try_ping_daemon(cmd: str = "toggle") -> bool:
    if not os.path.exists(SOCK_PATH):
        return False
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(0.35)
        s.connect(SOCK_PATH)
        s.sendall(cmd.encode("utf-8"))
        s.close()
        return True
    except Exception:
        try:
            os.remove(SOCK_PATH)
        except OSError:
            pass
        return False


# Fast-path BEFORE importing GTK or ctypes (~12ms response!)
if len(sys.argv) > 1 and sys.argv[1] == "toggle":
    if try_ping_daemon("toggle"):
        raise SystemExit(0)
elif len(sys.argv) > 1 and sys.argv[1] == "--daemon":
    if try_ping_daemon("noop"):
        raise SystemExit(0)
else:
    if try_ping_daemon("toggle"):
        raise SystemExit(0)

# Ensure libgtk4-layer-shell is preloaded if we need to start the daemon ourselves
if "libgtk4-layer-shell" not in os.environ.get("LD_PRELOAD", ""):
    env = os.environ.copy()
    env["LD_PRELOAD"] = "/usr/lib/libgtk4-layer-shell.so"
    os.execvpe(sys.executable, [sys.executable, __file__, *sys.argv[1:]], env)

from ctypes import CDLL

try:
    CDLL("libgtk4-layer-shell.so")
except OSError:
    pass

import glob
import re
import shutil
import subprocess
import threading
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango
from gi.repository import Gtk4LayerShell as LayerShell

DESKTOP_DIR = os.path.expanduser("~/Escritorio")
SCRIPTS_DIR = os.path.expanduser("~/.config/niri/scripts")
SETTINGS_APP = os.path.join(SCRIPTS_DIR, "settings_app.py")
GITHUB_HUB = os.path.join(SCRIPTS_DIR, "github_hub.py")
LAUNCH_SPINNER = os.path.join(SCRIPTS_DIR, "launch_spinner.py")
MENU_W = 660
MENU_H = 600

CSS = b"""
window.start-backdrop, window.start-backdrop.background {
    background-color: rgba(0, 0, 0, 0.004);
    background-image: none;
    box-shadow: none;
}
.start-panel {
    background-color: rgba(32, 32, 32, 0.95);
    color: #ffffff;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 12px;
    box-shadow: 0 16px 48px rgba(0, 0, 0, 0.65);
}
.start-header {
    padding: 18px 22px 10px 22px;
}
entry.start-search {
    background-color: #2b2b2b;
    color: #ffffff;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-bottom: 2px solid #60cdff;
    border-radius: 20px;
    padding: 9px 16px;
    font-size: 14px;
}
entry.start-search:focus {
    background-color: #1f1f1f;
    border-color: rgba(96, 205, 255, 0.55);
    border-bottom: 2px solid #60cdff;
}
.section-hdr {
    font-size: 13px;
    font-weight: 700;
    color: #e8e8e8;
    padding: 4px 24px 6px 24px;
}
button.app-tile {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 8px 6px;
    color: #ffffff;
    min-width: 96px;
    min-height: 86px;
}
button.app-tile:hover {
    background-color: rgba(255, 255, 255, 0.07);
    border-color: rgba(255, 255, 255, 0.08);
}
.tile-lbl {
    font-size: 11px;
    font-weight: 400;
    color: #f3f3f3;
}
.start-footer {
    background-color: rgba(24, 24, 24, 0.96);
    border-top: 1px solid rgba(255, 255, 255, 0.07);
    border-bottom-left-radius: 11px;
    border-bottom-right-radius: 11px;
    padding: 10px 22px;
}
.avatar-sm {
    background-color: #0067c0;
    color: #ffffff;
    border-radius: 999px;
    min-width: 32px;
    min-height: 32px;
    font-size: 12px;
    font-weight: 700;
}
.footer-name {
    font-size: 13px;
    font-weight: 600;
    color: #ffffff;
}
button.footer-btn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    color: #ffffff;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 500;
}
button.footer-btn:hover {
    background-color: rgba(255, 255, 255, 0.08);
    border-color: rgba(255, 255, 255, 0.08);
}
button.power-btn {
    background-color: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 6px;
    color: #ffffff;
    padding: 6px 14px;
    font-size: 13px;
    font-weight: 600;
}
button.power-btn:hover {
    background-color: rgba(96, 205, 255, 0.22);
    border-color: rgba(96, 205, 255, 0.55);
}
popover.start-pop contents {
    background-color: #2c2c2c;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 8px;
    padding: 6px;
    color: #ffffff;
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.55);
}
button.pop-item {
    background: transparent;
    border: none;
    border-radius: 5px;
    color: #ffffff;
    padding: 8px 14px;
    font-size: 13px;
    font-weight: 400;
}
button.pop-item:hover {
    background-color: rgba(255, 255, 255, 0.08);
}
button.pop-danger:hover {
    background-color: #c42b1c;
}
"""


def safe_filename(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9._ -]+", "", name).strip()
    clean = re.sub(r"\s+", "_", clean)
    return (clean or "app") + ".desktop"


def discover_apps() -> list[dict]:
    apps = []
    seen = set()

    for info in Gio.AppInfo.get_all():
        try:
            if not isinstance(info, Gio.DesktopAppInfo):
                continue
            if info.get_nodisplay() or info.get_is_hidden():
                continue
            name = (info.get_name() or "").strip()
            if not name or name.lower() in seen:
                continue
            seen.add(name.lower())
            fpath = info.get_filename() or ""
            fname = os.path.basename(fpath) if fpath else safe_filename(name)
            apps.append({
                "name": name,
                "subtitle": info.get_description() or "Aplicación",
                "gicon": info.get_icon() or Gio.ThemedIcon.new("application-x-executable"),
                "app_info": info,
                "src_path": fpath,
                "desktop_name": fname,
                "exec_cmd": None,
            })
        except Exception:
            continue

    steam_dirs = [
        os.path.expanduser("~/.local/share/Steam/steamapps"),
        os.path.expanduser("~/.steam/steam/steamapps"),
        "/mnt/Crucial240/SteamLibrary/steamapps",
    ]
    for sdir in steam_dirs:
        if not os.path.isdir(sdir):
            continue
        for acf in glob.glob(os.path.join(sdir, "appmanifest_*.acf")):
            try:
                with open(acf, "r", encoding="utf-8", errors="ignore") as f:
                    txt = f.read()
                m_id = re.search(r'"appid"\s+"(\d+)"', txt)
                m_name = re.search(r'"name"\s+"([^"]+)"', txt)
                if not m_id or not m_name:
                    continue
                appid, gname = m_id.group(1), m_name.group(1).strip()
                low = gname.lower()
                if any(skip in low for skip in ("proton", "steam linux runtime", "steamworks common")):
                    continue
                if low in seen:
                    continue
                seen.add(low)
                apps.append({
                    "name": gname,
                    "subtitle": "Juego de Steam",
                    "gicon": Gio.ThemedIcon.new("steam"),
                    "app_info": None,
                    "src_path": None,
                    "desktop_name": f"steam_game_{appid}.desktop",
                    "exec_cmd": f"steam steam://rungameid/{appid}",
                })
            except Exception:
                continue

    apps.sort(key=lambda a: a["name"].lower())
    return apps


def desktop_target_path(item: dict) -> str:
    return os.path.join(DESKTOP_DIR, item["desktop_name"])


def add_to_desktop(item: dict):
    os.makedirs(DESKTOP_DIR, exist_ok=True)
    target = desktop_target_path(item)
    if item["src_path"] and os.path.exists(item["src_path"]):
        shutil.copy2(item["src_path"], target)
    else:
        content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={item['name']}\n"
            f"Exec={item['exec_cmd']}\n"
            "Icon=steam\n"
            "Terminal=false\n"
            "Categories=Game;\n"
        )
        with open(target, "w", encoding="utf-8") as f:
            f.write(content)
    os.chmod(target, 0o755)
    subprocess.Popen(
        ["notify-send", "-a", "Escritorio", "Añadido al escritorio", f"{item['name']} ya está en tu escritorio"],
        start_new_session=True,
    )


def remove_from_desktop(item: dict):
    target = desktop_target_path(item)
    if os.path.exists(target):
        try:
            os.remove(target)
        except OSError:
            pass
    subprocess.Popen(
        ["notify-send", "-a", "Escritorio", "Quitado del escritorio", f"Se quitó {item['name']} del escritorio"],
        start_new_session=True,
    )


def launch_app(item: dict):
    subprocess.Popen(["python3", LAUNCH_SPINNER, item.get("name", "aplicación")], start_new_session=True)
    if item["app_info"] is not None:
        try:
            item["app_info"].launch([], None)
            return
        except Exception:
            pass
    if item["exec_cmd"]:
        subprocess.Popen(["bash", "-c", item["exec_cmd"]], start_new_session=True)


def find_primary_monitor():
    display = Gdk.Display.get_default()
    if not display:
        return None
    monitors = display.get_monitors()
    for i in range(monitors.get_n_items()):
        m = monitors.get_item(i)
        if m and m.get_connector() == "HDMI-A-2":
            return m
    return monitors.get_item(0) if monitors.get_n_items() > 0 else None


class StartMenuDaemon(Gtk.Application):
    def __init__(self, start_hidden: bool):
        super().__init__(
            application_id="local.niri.StartMenuDaemon",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.start_hidden = start_hidden
        self.all_apps: list[dict] = discover_apps()
        self.tile_entries: list[tuple[Gtk.FlowBoxChild, dict]] = []
        self.filtered_apps: list[dict] = list(self.all_apps)
        self.win: Gtk.Window | None = None
        self.flow: Gtk.FlowBox | None = None
        self.search: Gtk.Entry | None = None
        self.scroll: Gtk.ScrolledWindow | None = None
        self.panel_pos = (0, 0)
        self.active_popover = None
        self.is_shown = False
        self.srv_sock = None

    def close_popover(self):
        if self.active_popover is not None:
            try:
                self.active_popover.popdown()
                self.active_popover.unparent()
            except Exception:
                pass
            self.active_popover = None

    def hide_menu(self):
        self.close_popover()
        self.is_shown = False
        if self.win is not None:
            LayerShell.set_keyboard_mode(self.win, LayerShell.KeyboardMode.NONE)
            self.win.set_visible(False)

    def show_menu(self):
        if self.win is None:
            return
        self.close_popover()
        if self.search is not None and self.search.get_text():
            self.search.set_text("")
        if self.scroll is not None:
            vadj = self.scroll.get_vadjustment()
            if vadj:
                vadj.set_value(0)
        LayerShell.set_keyboard_mode(self.win, LayerShell.KeyboardMode.EXCLUSIVE)
        self.is_shown = True
        self.win.set_visible(True)
        self.win.present()
        if self.search is not None:
            GLib.idle_add(lambda: (self.search.grab_focus(), False)[1])

    def toggle_menu(self):
        if self.is_shown:
            self.hide_menu()
        else:
            self.show_menu()

    def start_socket_listener(self):
        try:
            if os.path.exists(SOCK_PATH):
                os.remove(SOCK_PATH)
        except OSError:
            pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(SOCK_PATH)
        srv.listen(8)
        srv.setblocking(False)
        self.srv_sock = srv

        def on_conn(_fd, _cond):
            try:
                conn, _ = srv.accept()
                data = conn.recv(64).decode("utf-8", errors="ignore").strip()
                conn.close()
                if data == "toggle":
                    self.toggle_menu()
                elif data == "show":
                    self.show_menu()
                elif data == "hide":
                    self.hide_menu()
            except Exception:
                pass
            return True

        GLib.io_add_watch(srv.fileno(), GLib.IO_IN, on_conn)

    def show_app_context_menu(self, widget: Gtk.Widget, item: dict):
        self.close_popover()
        pop = Gtk.Popover()
        pop.add_css_class("start-pop")
        pop.set_has_arrow(False)
        pop.set_autohide(True)
        pop.set_parent(widget)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        def mk(label: str, cb, danger: bool = False):
            b = Gtk.Button(label=label)
            b.add_css_class("pop-item")
            if danger:
                b.add_css_class("pop-danger")
            ch = b.get_child()
            if isinstance(ch, Gtk.Label):
                ch.set_xalign(0.0)
            b.connect("clicked", lambda _x: (self.close_popover(), cb()))
            box.append(b)

        mk("▶   Abrir aplicación", lambda: (launch_app(item), self.hide_menu()))
        if os.path.exists(desktop_target_path(item)):
            mk("✕   Quitar del escritorio", lambda: remove_from_desktop(item), danger=True)
        else:
            mk("📌  Añadir al escritorio", lambda: add_to_desktop(item))

        pop.set_child(box)
        self.active_popover = pop
        pop.popup()

    def show_power_popover(self, anchor_btn: Gtk.Widget):
        self.close_popover()
        pop = Gtk.Popover()
        pop.add_css_class("start-pop")
        pop.set_has_arrow(False)
        pop.set_autohide(True)
        pop.set_position(Gtk.PositionType.TOP)
        pop.set_parent(anchor_btn)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        def mk(label: str, cmd: list[str], danger: bool = False):
            b = Gtk.Button(label=label)
            b.add_css_class("pop-item")
            if danger:
                b.add_css_class("pop-danger")
            ch = b.get_child()
            if isinstance(ch, Gtk.Label):
                ch.set_xalign(0.0)

            def run_it(_x):
                self.hide_menu()
                subprocess.Popen(cmd, start_new_session=True)

            b.connect("clicked", run_it)
            box.append(b)

        mk("🔒   Bloquear pantalla", ["noctalia", "msg", "session", "lock"])
        mk("🌙   Suspender", ["systemctl", "suspend"])
        mk("👥   Cambiar de usuario / Cerrar sesión", ["niri", "msg", "action", "quit", "--skip-confirmation"])
        mk("↻   Reiniciar", ["systemctl", "reboot"])
        mk("⏻   Apagar equipo", ["systemctl", "poweroff"], danger=True)

        pop.set_child(box)
        self.active_popover = pop
        pop.popup()

    def build_all_tiles_once(self):
        """Build every tile ONCE so filtering & opening take < 2ms (zero flicker!)."""
        if self.flow is None:
            return
        self.tile_entries.clear()
        for item in self.all_apps:
            btn = Gtk.Button()
            btn.add_css_class("app-tile")
            btn.set_tooltip_text(f"{item['name']} (Clic derecho para añadir al escritorio)")

            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            vb.set_halign(Gtk.Align.CENTER)
            vb.set_valign(Gtk.Align.CENTER)

            img = Gtk.Image.new_from_gicon(item["gicon"])
            img.set_pixel_size(36)
            vb.append(img)

            lbl = Gtk.Label(label=item["name"])
            lbl.add_css_class("tile-lbl")
            lbl.set_justify(Gtk.Justification.CENTER)
            lbl.set_wrap(True)
            lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lbl.set_lines(2)
            lbl.set_max_width_chars(12)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            vb.append(lbl)

            btn.set_child(vb)
            btn.connect("clicked", lambda _b, it=item: (launch_app(it), self.hide_menu()))

            rclick = Gtk.GestureClick.new()
            rclick.set_button(3)
            rclick.connect("pressed", lambda _g, _n, _x, _y, w=btn, it=item: self.show_app_context_menu(w, it))
            btn.add_controller(rclick)

            self.flow.insert(btn, -1)
            fbc = btn.get_parent()
            self.tile_entries.append((fbc, item))

    def filter_tiles(self, query: str):
        q = query.strip().lower()
        self.filtered_apps = []
        for fbc, item in self.tile_entries:
            matched = (not q) or (q in item["name"].lower()) or (q in item["subtitle"].lower())
            fbc.set_visible(matched)
            if matched:
                self.filtered_apps.append(item)

    def do_activate(self):
        self.hold()  # Keep daemon alive while hidden!

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 1,
        )

        win = Gtk.Window(application=self)
        win.add_css_class("start-backdrop")
        win.set_decorated(False)
        win.connect("close-request", lambda _w: (self.hide_menu(), True)[1])
        self.win = win

        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "niri-start-menu")
        LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(win, -1)

        mon = find_primary_monitor()
        sw, sh = 1920, 1080
        if mon is not None:
            LayerShell.set_monitor(win, mon)
            geom = mon.get_geometry()
            sw = max(800, geom.width)
            sh = max(600, geom.height)

        LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
        LayerShell.set_anchor(win, LayerShell.Edge.BOTTOM, True)
        LayerShell.set_anchor(win, LayerShell.Edge.LEFT, True)
        LayerShell.set_anchor(win, LayerShell.Edge.RIGHT, True)

        key_ctrl = Gtk.EventControllerKey.new()

        def on_key(_c, keyval, _kc, _st):
            if keyval == Gdk.KEY_Escape:
                self.hide_menu()
                return True
            return False

        key_ctrl.connect("key-pressed", on_key)
        win.add_controller(key_ctrl)

        fixed = Gtk.Fixed()
        fixed.set_hexpand(True)
        fixed.set_vexpand(True)

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.add_css_class("start-panel")
        panel.set_size_request(MENU_W, MENU_H)

        hdr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        hdr.add_css_class("start-header")
        search = Gtk.Entry()
        search.add_css_class("start-search")
        search.set_placeholder_text("🔍  Escribe aquí para buscar aplicaciones y juegos...")
        self.search = search
        hdr.append(search)
        panel.append(hdr)

        sec_lbl = Gtk.Label(label="Todas las aplicaciones y juegos  ·  Clic derecho para añadir al escritorio")
        sec_lbl.add_css_class("section-hdr")
        sec_lbl.set_xalign(0.0)
        panel.append(sec_lbl)

        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.set_vexpand(True)
        self.scroll = sc

        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_max_children_per_line(5)
        flow.set_min_children_per_line(5)
        flow.set_homogeneous(True)
        flow.set_row_spacing(6)
        flow.set_column_spacing(6)
        flow.set_margin_start(16)
        flow.set_margin_end(16)
        flow.set_margin_top(4)
        flow.set_margin_bottom(12)
        self.flow = flow
        sc.set_child(flow)
        panel.append(sc)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        footer.add_css_class("start-footer")

        av = Gtk.Label(label="AA")
        av.add_css_class("avatar-sm")
        av.set_valign(Gtk.Align.CENTER)
        uname = Gtk.Label(label="Andres Andrade")
        uname.add_css_class("footer-name")
        uname.set_valign(Gtk.Align.CENTER)
        footer.append(av)
        footer.append(uname)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        footer.append(spacer)

        btn_gh = Gtk.Button(label="🐙  GitHub")
        btn_gh.add_css_class("footer-btn")
        btn_gh.connect("clicked", lambda _b: (self.hide_menu(), subprocess.Popen(["python3", GITHUB_HUB], start_new_session=True)))
        footer.append(btn_gh)

        btn_cfg = Gtk.Button(label="⚙️  Configuración")
        btn_cfg.add_css_class("footer-btn")
        btn_cfg.connect("clicked", lambda _b: (self.hide_menu(), subprocess.Popen(["python3", SETTINGS_APP], start_new_session=True)))
        footer.append(btn_cfg)

        btn_pwr = Gtk.Button(label="⏻  Energía ▴")
        btn_pwr.add_css_class("power-btn")
        btn_pwr.connect("clicked", lambda b: self.show_power_popover(b))
        footer.append(btn_pwr)

        panel.append(footer)

        px = max(16, (sw - MENU_W) // 2)
        py = max(16, sh - MENU_H - 60)
        self.panel_pos = (px, py)
        fixed.put(panel, px, py)

        for bnum in (1, 2, 3):
            click = Gtk.GestureClick.new()
            click.set_button(bnum)

            def on_bg(_g, _n, cx, cy):
                mx, my = self.panel_pos
                if not (mx <= cx <= mx + MENU_W and my <= cy <= my + MENU_H):
                    self.hide_menu()

            click.connect("pressed", on_bg)
            fixed.add_controller(click)

        search.connect("changed", lambda e: self.filter_tiles(e.get_text()))

        def on_enter(_e):
            if self.filtered_apps:
                launch_app(self.filtered_apps[0])
                self.hide_menu()

        search.connect("activate", on_enter)

        self.build_all_tiles_once()
        win.set_child(fixed)
        self.start_socket_listener()

        if self.start_hidden:
            win.set_visible(False)
        else:
            self.show_menu()


if __name__ == "__main__":
    StartMenuDaemon(start_hidden=("--daemon" in sys.argv)).run(None)
