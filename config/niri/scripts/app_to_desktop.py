#!/usr/bin/env python3
"""Crimson-themed searchable browser for ALL installed apps & Steam games to add/remove to ~/Escritorio."""

import os
import re
import shutil
import subprocess
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, Gtk, Pango

DESKTOP_DIR = os.path.expanduser("~/Escritorio")
APP_DIRS = [
    "/usr/share/applications",
    "/usr/local/share/applications",
    "/var/lib/flatpak/exports/share/applications",
    os.path.expanduser("~/.local/share/applications"),
    os.path.expanduser("~/.local/share/flatpak/exports/share/applications"),
]
STEAM_LIB_DIRS = [
    os.path.expanduser("~/.local/share/Steam/steamapps"),
    "/mnt/Crucial240/SteamLibrary/steamapps",
    "/mnt/Crucial240/steamapps",
]

CSS = b"""
window {
    background-color: #09090d;
    color: #ffffff;
}
.hdr {
    font-size: 18px;
    font-weight: 700;
    color: #ff2e55;
}
entry.search-box {
    background-color: #14141d;
    color: #ffffff;
    border: 1px solid rgba(220, 20, 60, 0.55);
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 14px;
}
.app-row {
    background-color: #111118;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 12px;
    padding: 8px 12px;
}
.app-row:hover {
    border-color: rgba(220, 20, 60, 0.65);
    background-color: #18121a;
}
.app-name {
    font-size: 14px;
    font-weight: 600;
    color: #ffffff;
}
.app-desc {
    font-size: 11px;
    color: #9a9aa8;
}
button.add-btn {
    background-color: #dc143c;
    color: #ffffff;
    border-radius: 8px;
    padding: 5px 12px;
    font-weight: 700;
    font-size: 12px;
}
button.add-btn:hover {
    background-color: #ff1e4d;
}
button.added-btn {
    background-color: #1b2820;
    border: 1px solid #2ecc71;
    color: #5ee395;
    border-radius: 8px;
    padding: 5px 12px;
    font-weight: 700;
    font-size: 12px;
}
button.added-btn:hover {
    background-color: #3a121a;
    border-color: #dc143c;
    color: #ff4d6d;
}
"""


def discover_apps() -> list[dict]:
    seen_ids: set[str] = set()
    seen_names: set[str] = set()
    apps: list[dict] = []

    for base in APP_DIRS:
        if not os.path.isdir(base):
            continue
        for fname in sorted(os.listdir(base)):
            if not fname.endswith(".desktop") or fname in seen_ids:
                continue
            full = os.path.join(base, fname)
            if not os.path.isfile(full):
                continue
            try:
                info = Gio.DesktopAppInfo.new_from_filename(full)
            except Exception:
                continue
            if info is None or not info.should_show():
                continue
            name = (info.get_name() or "").strip()
            if not name:
                continue
            seen_ids.add(fname)
            seen_names.add(name.lower())
            apps.append(
                {
                    "fname": fname,
                    "path": full,
                    "steam_appid": None,
                    "name": name,
                    "desc": (info.get_description() or info.get_generic_name() or "").strip(),
                    "icon": info.get_icon() or Gio.ThemedIcon.new("application-x-executable"),
                }
            )

    # Also discover installed Steam games directly from Steam manifests (e.g., Among Us!)
    for sdir in STEAM_LIB_DIRS:
        if not os.path.isdir(sdir):
            continue
        for fname in sorted(os.listdir(sdir)):
            if not (fname.startswith("appmanifest_") and fname.endswith(".acf")):
                continue
            full = os.path.join(sdir, fname)
            try:
                txt = open(full, "r", encoding="utf-8", errors="ignore").read()
            except Exception:
                continue
            m_id = re.search(r'"appid"\s+"(\d+)"', txt)
            m_name = re.search(r'"name"\s+"([^"]+)"', txt)
            if not m_id or not m_name:
                continue
            appid = m_id.group(1)
            gname = m_name.group(1).strip()
            # Skip Proton / Steam Linux Runtime internal tools
            low = gname.lower()
            if any(k in low for k in ("proton ", "steamworks", "steam linux runtime")):
                continue
            if gname.lower() in seen_names:
                continue
            safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", gname).strip("_") or f"steam_{appid}"
            dfname = f"steam_game_{safe}_{appid}.desktop"
            seen_names.add(gname.lower())
            icon_name = f"steam_icon_{appid}"
            apps.append(
                {
                    "fname": dfname,
                    "path": None,
                    "steam_appid": appid,
                    "name": gname,
                    "desc": f"Juego de Steam (ID {appid})",
                    "icon": Gio.ThemedIcon.new_from_names([icon_name, "steam"]),
                }
            )

    apps.sort(key=lambda a: a["name"].lower())
    return apps


def install_to_desktop(app: dict, dst: str):
    if app.get("path") and os.path.isfile(app["path"]):
        shutil.copyfile(app["path"], dst)
    elif app.get("steam_appid"):
        appid = app["steam_appid"]
        content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={app['name']}\n"
            f"Exec=steam steam://rungameid/{appid}\n"
            f"Icon=steam_icon_{appid}\n"
            "Categories=Game;\n"
            "Terminal=false\n"
        )
        with open(dst, "w", encoding="utf-8") as f:
            f.write(content)
    os.chmod(dst, 0o755)


class AppToDesktopWindow(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="local.niri.AppToDesktop")
        self.all_apps: list[dict] = []
        self.list_box = None

    def do_activate(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        os.makedirs(DESKTOP_DIR, exist_ok=True)
        self.all_apps = discover_apps()

        win = Gtk.Window(application=self)
        win.set_title("Añadir aplicaciones y juegos al escritorio")
        win.set_default_size(540, 640)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(16)
        root.set_margin_bottom(16)
        root.set_margin_start(16)
        root.set_margin_end(16)

        hdr = Gtk.Label(label=f"📲  Añadir apps y juegos al escritorio ({len(self.all_apps)})")
        hdr.add_css_class("hdr")
        hdr.set_xalign(0.0)
        root.append(hdr)

        search = Gtk.Entry()
        search.add_css_class("search-box")
        search.set_placeholder_text("Buscar app o juego (Among Us, Steam, Edge, Spotify, VS Code...)")
        search.connect("changed", self.on_filter_changed)
        root.append(search)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.list_box = vbox
        scrolled.set_child(vbox)
        root.append(scrolled)

        win.set_child(root)
        self.render_list("")
        win.present()
        search.grab_focus()

    def on_filter_changed(self, entry):
        self.render_list(entry.get_text().strip().lower())

    def render_list(self, query: str):
        child = self.list_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.list_box.remove(child)
            child = nxt

        for app in self.all_apps:
            if (
                query
                and query not in app["name"].lower()
                and query not in app["desc"].lower()
                and query not in app["fname"].lower()
            ):
                continue

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("app-row")

            img = Gtk.Image.new_from_gicon(app["icon"])
            img.set_pixel_size(36)
            row.append(img)

            txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            txt.set_hexpand(True)
            txt.set_valign(Gtk.Align.CENTER)

            l_name = Gtk.Label(label=app["name"])
            l_name.add_css_class("app-name")
            l_name.set_xalign(0.0)
            l_name.set_ellipsize(Pango.EllipsizeMode.END)
            txt.append(l_name)

            if app["desc"]:
                l_desc = Gtk.Label(label=app["desc"])
                l_desc.add_css_class("app-desc")
                l_desc.set_xalign(0.0)
                l_desc.set_ellipsize(Pango.EllipsizeMode.END)
                txt.append(l_desc)

            row.append(txt)

            target = os.path.join(DESKTOP_DIR, app["fname"])
            btn = Gtk.Button()
            btn.set_valign(Gtk.Align.CENTER)

            def sync_btn(b=btn, dst=target):
                if os.path.exists(dst):
                    b.set_label("✓ En escritorio")
                    b.remove_css_class("add-btn")
                    b.add_css_class("added-btn")
                else:
                    b.set_label("+ Añadir")
                    b.remove_css_class("added-btn")
                    b.add_css_class("add-btn")

            sync_btn()

            def on_toggle(_b, a=app, dst=target, b=btn):
                if os.path.exists(dst):
                    try:
                        os.remove(dst)
                    except Exception:
                        pass
                else:
                    try:
                        install_to_desktop(a, dst)
                        subprocess.Popen(
                            [
                                "notify-send",
                                "-a",
                                "Escritorio",
                                f"{a['name']} añadida",
                                "Acceso directo creado en tu escritorio",
                            ],
                            start_new_session=True,
                        )
                    except Exception:
                        pass
                sync_btn(b, dst)

            btn.connect("clicked", on_toggle)
            row.append(btn)
            self.list_box.append(row)


if __name__ == "__main__":
    AppToDesktopWindow().run(None)
