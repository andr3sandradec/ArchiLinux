#!/usr/bin/env python3
"""Windows 11-style Start Menu for CachyOS + Niri (GTK4 + gtk4-layer-shell).

Features:
- Bound to Windows key (F24) and Super+Space (press again or click outside or Esc to close)
- Auto-focused instant search across ALL installed apps + Steam games
- Right-click any app -> 'Añadir al escritorio' / 'Quitar del escritorio'
- Bottom footer bar with User Profile, Settings button (Windows 11 Settings app),
  GitHub Backup shortcut, and Power/Session menu (Apagar, Reiniciar, Suspender,
  Bloquear, Cambiar de usuario / Cerrar sesión).
"""

from ctypes import CDLL

try:
    CDLL("libgtk4-layer-shell.so")
except OSError:
    pass

import glob
import os
import re
import shutil
import signal
import subprocess
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango
from gi.repository import Gtk4LayerShell as LayerShell

DESKTOP_DIR = os.path.expanduser("~/Escritorio")
SCRIPTS_DIR = os.path.expanduser("~/.config/niri/scripts")
SETTINGS_APP = os.path.join(SCRIPTS_DIR, "settings_app.py")
SYNC_GITHUB = os.path.join(SCRIPTS_DIR, "sync_github.sh")
PID_FILE = "/tmp/niri_start_menu.pid"
MENU_W = 660
MENU_H = 600

CSS = b"""
window.start-backdrop, window.start-backdrop.background {
    background-color: rgba(0, 0, 0, 0.004);
    background-image: none;
    box-shadow: none;
}
.start-panel {
    background-color: rgba(11, 11, 16, 0.96);
    color: #ffffff;
    border: 1px solid #dc143c;
    border-radius: 16px;
    box-shadow: 0 16px 44px rgba(0, 0, 0, 0.80);
}
.start-header {
    padding: 18px 20px 10px 20px;
}
entry.start-search {
    background-color: #181822;
    color: #ffffff;
    border: 1px solid rgba(220, 20, 60, 0.45);
    border-bottom: 2px solid #dc143c;
    border-radius: 20px;
    padding: 9px 16px;
    font-size: 14px;
}
entry.start-search:focus {
    border-color: #ff2e55;
}
.section-hdr {
    font-size: 12px;
    font-weight: 700;
    color: #b4b4c2;
    padding: 2px 22px 6px 22px;
}
button.app-tile {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 8px 6px;
    color: #ffffff;
    min-width: 96px;
    min-height: 86px;
}
button.app-tile:hover {
    background-color: rgba(220, 20, 60, 0.24);
    border-color: rgba(220, 20, 60, 0.65);
}
.tile-lbl {
    font-size: 11px;
    font-weight: 500;
    color: #f3f3f7;
}
.start-footer {
    background-color: rgba(18, 18, 25, 0.96);
    border-top: 1px solid rgba(220, 20, 60, 0.30);
    border-bottom-left-radius: 15px;
    border-bottom-right-radius: 15px;
    padding: 10px 18px;
}
.avatar-sm {
    background-color: #dc143c;
    color: #ffffff;
    border-radius: 999px;
    min-width: 32px;
    min-height: 32px;
    font-size: 12px;
    font-weight: 800;
}
.footer-name {
    font-size: 13px;
    font-weight: 600;
    color: #ffffff;
}
button.footer-btn {
    background-color: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
    color: #ffffff;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 600;
}
button.footer-btn:hover {
    background-color: rgba(220, 20, 60, 0.35);
    border-color: #dc143c;
}
button.power-btn {
    background-color: #dc143c;
    border: none;
    border-radius: 8px;
    color: #ffffff;
    padding: 6px 14px;
    font-size: 13px;
    font-weight: 700;
}
button.power-btn:hover {
    background-color: #ff1e4d;
}
popover.start-pop contents {
    background-color: #0b0b10;
    border: 1px solid #dc143c;
    border-radius: 12px;
    padding: 6px;
    color: #ffffff;
}
button.pop-item {
    background: transparent;
    border: none;
    border-radius: 8px;
    color: #ffffff;
    padding: 8px 14px;
    font-size: 13px;
    font-weight: 500;
}
button.pop-item:hover {
    background-color: rgba(220, 20, 60, 0.38);
}
button.pop-danger:hover {
    background-color: #dc143c;
}
"""


def toggle_existing_instance() -> bool:
    """If Start Menu is already open, close it and return True (toggle behavior)."""
    try:
        if os.path.exists(PID_FILE):
            with open(PID_FILE, "r", encoding="utf-8") as f:
                old_pid = int(f.read().strip())
            if old_pid != os.getpid():
                os.kill(old_pid, signal.SIGTERM)
                try:
                    os.remove(PID_FILE)
                except OSError:
                    pass
                return True
    except ProcessLookupError:
        pass
    except Exception:
        pass
    try:
        with open(PID_FILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    return False


def clear_pid_file():
    try:
        if os.path.exists(PID_FILE):
            with open(PID_FILE, "r", encoding="utf-8") as f:
                if int(f.read().strip()) == os.getpid():
                    os.remove(PID_FILE)
    except Exception:
        pass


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
                "steam_id": None,
                "exec_cmd": None,
            })
        except Exception:
            continue

    # Steam installed games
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
                    "steam_id": appid,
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


class StartMenuApp(Gtk.Application):
    def __init__(self):
        super().__init__(
            application_id="local.niri.StartMenu",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.all_apps = discover_apps()
        self.filtered_apps: list[dict] = list(self.all_apps)
        self.flow: Gtk.FlowBox | None = None
        self.win: Gtk.Window | None = None
        self.panel: Gtk.Box | None = None
        self.panel_pos = (0, 0)
        self.active_popover = None

    def close_menu(self):
        clear_pid_file()
        if self.win is not None:
            try:
                self.win.close()
            except Exception:
                pass
        self.quit()

    def close_popover(self):
        if self.active_popover is not None:
            try:
                self.active_popover.popdown()
                self.active_popover.unparent()
            except Exception:
                pass
            self.active_popover = None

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

        mk("▶   Abrir aplicación", lambda: (launch_app(item), self.close_menu()))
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
                self.close_menu()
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

    def populate_grid(self, query: str = ""):
        if self.flow is None:
            return
        child = self.flow.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.flow.remove(child)
            child = nxt

        q = query.strip().lower()
        self.filtered_apps = [
            a for a in self.all_apps
            if not q or q in a["name"].lower() or q in a["subtitle"].lower()
        ]

        for item in self.filtered_apps[:120]:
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
            btn.connect("clicked", lambda _b, it=item: (launch_app(it), self.close_menu()))

            rclick = Gtk.GestureClick.new()
            rclick.set_button(3)
            rclick.connect("pressed", lambda _g, _n, _x, _y, w=btn, it=item: self.show_app_context_menu(w, it))
            btn.add_controller(rclick)

            self.flow.insert(btn, -1)

    def do_activate(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        win = Gtk.Window(application=self)
        win.add_css_class("start-backdrop")
        win.set_decorated(False)
        self.win = win

        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "niri-start-menu")
        LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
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
                self.close_menu()
                return True
            return False

        key_ctrl.connect("key-pressed", on_key)
        win.add_controller(key_ctrl)

        fixed = Gtk.Fixed()
        fixed.set_hexpand(True)
        fixed.set_vexpand(True)

        # Panel anchored centered above the bottom taskbar (Windows 11 style)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.add_css_class("start-panel")
        panel.set_size_request(MENU_W, MENU_H)
        self.panel = panel

        # Top Search
        hdr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        hdr.add_css_class("start-header")
        search = Gtk.Entry()
        search.add_css_class("start-search")
        search.set_placeholder_text("🔍  Escribe aquí para buscar aplicaciones y juegos...")
        hdr.append(search)
        panel.append(hdr)

        sec_lbl = Gtk.Label(label="Todas las aplicaciones y juegos  ·  Clic derecho para añadir al escritorio")
        sec_lbl.add_css_class("section-hdr")
        sec_lbl.set_xalign(0.0)
        panel.append(sec_lbl)

        # Scrollable App Grid
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.set_vexpand(True)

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

        # Bottom Footer (Profile + Settings + GitHub + Power Menu)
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

        btn_gh = Gtk.Button(label="☁️  GitHub")
        btn_gh.add_css_class("footer-btn")
        btn_gh.set_tooltip_text("Guardar y subir tu configuración a GitHub (ArchiLinux)")

        def open_gh(_b):
            self.close_menu()
            subprocess.Popen(
                ["alacritty", "-e", "bash", "-c", f'"{SYNC_GITHUB}"; echo ""; printf "Presiona Enter para cerrar..."; read _'],
                start_new_session=True,
            )

        btn_gh.connect("clicked", open_gh)
        footer.append(btn_gh)

        btn_cfg = Gtk.Button(label="⚙️  Configuración")
        btn_cfg.add_css_class("footer-btn")
        btn_cfg.connect("clicked", lambda _b: (self.close_menu(), subprocess.Popen(["python3", SETTINGS_APP], start_new_session=True)))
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

        # Click anywhere outside the Start Menu panel closes it
        for bnum in (1, 2, 3):
            click = Gtk.GestureClick.new()
            click.set_button(bnum)

            def on_bg(_g, _n, cx, cy):
                mx, my = self.panel_pos
                if not (mx <= cx <= mx + MENU_W and my <= cy <= my + MENU_H):
                    self.close_menu()

            click.connect("pressed", on_bg)
            fixed.add_controller(click)

        search.connect("changed", lambda e: self.populate_grid(e.get_text()))

        def on_enter(_e):
            if self.filtered_apps:
                launch_app(self.filtered_apps[0])
                self.close_menu()

        search.connect("activate", on_enter)

        self.populate_grid("")
        win.set_child(fixed)
        win.present()
        GLib.idle_add(lambda: (search.grab_focus(), False)[1])


if __name__ == "__main__":
    if toggle_existing_instance():
        raise SystemExit(0)
    try:
        StartMenuApp().run(None)
    finally:
        clear_pid_file()
