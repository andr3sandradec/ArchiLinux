#!/usr/bin/env python3
"""Interactive transparent single-monitor desktop icons overlay for Niri (GTK4 + gtk4-layer-shell).

Features:
- Renders ~/Escritorio ONLY on LG UltraGear (HDMI-A-2) on LAYER_BOTTOM with 100% transparent background
- Smooth hover lift animation + crimson glow
- Freeform drag-and-drop (with optional snap-to-grid + radial Norbanner-style crimson grid)
- Automatically avoids Noctalia desktop widgets
- Full Windows 11-style right-click menu with smooth slide submenus:
  * Ver -> Iconos grandes / medianos / pequeños, Alinear a cuadrícula, Mostrar iconos del escritorio
  * Ordenar por -> Nombre, Tamaño, Tipo, Fecha de modificación
  * Actualizar
  * Nuevo -> Carpeta, Archivo ZIP, Hoja de cálculo (.xlsx), Documento Word (.docx), Texto (.txt), Acceso directo (.desktop)
  * Configuración de pantalla
  * Personalizar -> Wallpaper Engine, Refrescar fondo, Fondos Noctalia, Colores y tema, Widgets, Letras superiores
  * Abrir en Terminal
  * Mostrar más opciones -> Panel de NVIDIA, Mission Center, Especificaciones (Fastfetch), Atajos, Archivos, Ajustes Noctalia
"""

from ctypes import CDLL

try:
    CDLL("libgtk4-layer-shell.so")
except OSError:
    pass

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tomllib
import zipfile
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango
from gi.repository import Gtk4LayerShell as LayerShell

DESKTOP_DIR = os.path.expanduser("~/Escritorio")
POSITIONS_FILE = os.path.expanduser("~/.config/niri/scripts/desktop_positions.json")
PREFS_FILE = os.path.expanduser("~/.config/niri/scripts/desktop_prefs.json")
WALLPAPER_PICKER = os.path.expanduser("~/.config/niri/scripts/wallpaper_picker.py")
LYRICS_EDITOR = os.path.expanduser("~/.config/niri/scripts/lyrics_editor.py")
TV_LYRICS_RADAR = "/home/andresa/.gemini/antigravity/scratch/tv-lyrics-radar/run.sh"
APP_TO_DESKTOP = os.path.expanduser("~/.config/niri/scripts/app_to_desktop.py")
NOTIF_CUSTOMIZER = os.path.expanduser("~/.config/niri/scripts/notif_customizer.py")
SETTINGS_APP = os.path.expanduser("~/.config/niri/scripts/settings_app.py")
GITHUB_HUB = os.path.expanduser("~/.config/niri/scripts/github_hub.py")
LAUNCH_SPINNER = os.path.expanduser("~/.config/niri/scripts/launch_spinner.py")
SYNC_GITHUB = os.path.expanduser("~/.config/niri/scripts/sync_github.sh")
NOCTALIA_SETTINGS = os.path.expanduser("~/.local/state/noctalia/settings.toml")
DISPLAY_KDL = os.path.expanduser("~/.config/niri/cfg/display.kdl")
TARGET_CONNECTOR = "HDMI-A-2"

SIZE_PRESETS = {
    "small": {"icon_w": 66, "icon_h": 66, "img": 30, "cell_w": 76, "cell_h": 76, "font": 10},
    "medium": {"icon_w": 78, "icon_h": 78, "img": 40, "cell_w": 88, "cell_h": 88, "font": 11},
    "large": {"icon_w": 98, "icon_h": 98, "img": 56, "cell_w": 110, "cell_h": 110, "font": 12},
}

PAD_X = 22
PAD_Y = 66
BAR_RESERVE_BOTTOM = 56

DEFAULT_WIDGET_SIZES = {
    "sysmon": (180, 96),
    "audio_visualizer": (240, 96),
    "fancy_audio_visualizer": (240, 240),
    "volume": (130, 130),
    "clock": (200, 112),
    "calendar": (400, 256),
}

CSS = b"""
window.desktop-surface, window.desktop-surface.background {
    background-color: rgba(0, 0, 0, 0.002);
    background-image: none;
    box-shadow: none;
}
.desktop-icon-wrap {
    padding-top: 5px;
    padding-bottom: 0px;
    transition: padding 140ms ease-out;
}
.desktop-icon-wrap:hover {
    padding-top: 0px;
    padding-bottom: 5px;
}
.desktop-icon-box {
    background-color: transparent;
    border-radius: 6px;
    border: 1px solid transparent;
    padding: 5px;
    transition: background-color 140ms ease-out, border-color 140ms ease-out;
}
.desktop-icon-wrap:hover .desktop-icon-box {
    background-color: rgba(255, 255, 255, 0.10);
    border: 1px solid rgba(255, 255, 255, 0.14);
}
.desktop-icon-box.selected {
    background-color: rgba(96, 205, 255, 0.22);
    border: 1px solid rgba(96, 205, 255, 0.72);
}
.desktop-icon-box.dragging {
    background-color: rgba(96, 205, 255, 0.34);
    border: 1px solid #60cdff;
    opacity: 0.92;
}
.desktop-label {
    color: #ffffff;
    font-weight: 500;
    text-shadow: 0 1px 3px rgba(0, 0, 0, 0.95), 0 0 6px rgba(0, 0, 0, 0.85);
}
.desktop-label-small { font-size: 10px; }
.desktop-label-medium { font-size: 11px; }
.desktop-label-large { font-size: 12px; }

popover.desktop-menu contents {
    background-color: rgba(44, 44, 44, 0.96);
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 8px;
    padding: 5px;
    color: #ffffff;
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.58);
}
separator.ctx-sep {
    background-color: rgba(255, 255, 255, 0.09);
    min-height: 1px;
    margin-top: 4px;
    margin-bottom: 4px;
}
button.ctx-item {
    background: transparent;
    border: none;
    border-radius: 5px;
    color: #ffffff;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 400;
}
button.ctx-item:hover {
    background-color: rgba(255, 255, 255, 0.08);
    color: #ffffff;
}
button.ctx-back {
    background-color: rgba(96, 205, 255, 0.14);
    border: none;
    border-radius: 5px;
    color: #60cdff;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 600;
}
button.ctx-back:hover {
    background-color: rgba(96, 205, 255, 0.25);
    color: #ffffff;
}
button.ctx-danger:hover {
    background-color: #c42b1c;
    color: #ffffff;
}
window.input-dialog {
    background-color: #202020;
    color: #ffffff;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 8px;
}
button.crimson-btn {
    background-color: #60cdff;
    color: #000000;
    border-radius: 5px;
    padding: 6px 16px;
    font-weight: 600;
}
button.crimson-btn:hover {
    background-color: #4cc2ff;
}
"""


def load_json_file(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json_file(path: str, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    except Exception:
        pass


def load_prefs() -> dict:
    p = load_json_file(PREFS_FILE, {})
    if not isinstance(p, dict):
        p = {}
    return {
        "icon_size": p.get("icon_size", "medium") if p.get("icon_size") in SIZE_PRESETS else "medium",
        "snap_grid": bool(p.get("snap_grid", True)),
        "show_icons": bool(p.get("show_icons", True)),
        "sort_by": p.get("sort_by", "name"),
    }


def load_widget_rects() -> list[tuple[float, float, float, float]]:
    rects: list[tuple[float, float, float, float]] = []
    try:
        with open(NOCTALIA_SETTINGS, "rb") as f:
            data = tomllib.load(f)
    except Exception:
        return rects

    widgets = (data.get("desktop_widgets") or {}).get("widget") or {}
    if not isinstance(widgets, dict):
        return rects

    pad = 8.0
    for w in widgets.values():
        if not isinstance(w, dict) or w.get("enabled") is False:
            continue
        if w.get("output") != TARGET_CONNECTOR:
            continue
        cx = float(w.get("cx", 0.0))
        cy = float(w.get("cy", 0.0))
        bw = float(w.get("box_width", 0.0))
        bh = float(w.get("box_height", 0.0))
        if bw <= 0 or bh <= 0:
            dw, dh = DEFAULT_WIDGET_SIZES.get(str(w.get("type", "")), (180, 120))
            bw = bw if bw > 0 else dw
            bh = bh if bh > 0 else dh
        rects.append((cx - bw / 2.0 - pad, cy - bh / 2.0 - pad, cx + bw / 2.0 + pad, cy + bh / 2.0 + pad))
    return rects


def rect_overlaps_any(x: float, y: float, w: float, h: float, rects: list) -> bool:
    x2, y2 = x + w, y + h
    for rx1, ry1, rx2, ry2 in rects:
        if x < rx2 and x2 > rx1 and y < ry2 and y2 > ry1:
            return True
    return False


def notify(title: str, body: str):
    subprocess.Popen(["noctalia", "msg", "notification-show", title, body], start_new_session=True)


def create_minimal_docx(path: str):
    """Create a valid minimal Word (.docx) OOXML document."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t></w:t></w:r></w:p></w:body></w:document>",
        )


def create_minimal_xlsx(path: str):
    """Create a valid minimal Excel (.xlsx) OOXML spreadsheet."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Hoja1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>',
        )


def find_target_monitor():
    display = Gdk.Display.get_default()
    if not display:
        return None
    monitors = display.get_monitors()
    for i in range(monitors.get_n_items()):
        mon = monitors.get_item(i)
        if mon and mon.get_connector() == TARGET_CONNECTOR:
            return mon
    return monitors.get_item(0) if monitors.get_n_items() > 0 else None


def launch_item(path: str, app_info):
    disp = read_desktop_display_name(path)
    subprocess.Popen(["python3", LAUNCH_SPINNER, disp], start_new_session=True)
    if app_info is not None:
        try:
            app_info.launch([], None)
            return
        except Exception:
            pass
    subprocess.Popen(["xdg-open", path], start_new_session=True)


def open_text_file(path: str):
    if shutil.which("kate"):
        subprocess.Popen(["kate", path], start_new_session=True)
    elif shutil.which("code"):
        subprocess.Popen(["code", path], start_new_session=True)
    else:
        subprocess.Popen(["alacritty", "-e", "micro", path], start_new_session=True)


def read_desktop_display_name(path: str) -> str:
    base = os.path.basename(path)
    if base.endswith(".desktop"):
        app_info = Gio.DesktopAppInfo.new_from_filename(path)
        if app_info is not None and app_info.get_name():
            return app_info.get_name()
        return base[:-8]
    return base


def rename_desktop_entry(path: str, new_name: str):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()

    in_entry = False
    replaced = False
    out_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("["):
            in_entry = stripped == "[Desktop Entry]"
        if in_entry and re.match(r"^Name(\[[^\]]+\])?=", stripped):
            if stripped.startswith("Name="):
                out_lines.append(f"Name={new_name}\n")
                replaced = True
            continue
        out_lines.append(line)

    if not replaced:
        out_lines.append(f"Name={new_name}\n")

    with open(path, "w", encoding="utf-8") as f:
        f.writelines(out_lines)


class DesktopIconsApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="local.niri.DesktopIcons")
        self.window = None
        self.fixed = None
        self.monitor = None
        self.settings_monitor = None
        self._reload_id = None
        self.prefs = load_prefs()
        self.positions = load_json_file(POSITIONS_FILE, {})
        if not isinstance(self.positions, dict):
            self.positions = {}
        self.widget_rects = load_widget_rects()
        self.items: dict[str, dict] = {}
        self.selected_names: set[str] = set()
        self._pending_collapse: str | None = None
        self.active_popover = None
        self.drag_info = None
        self.marquee = None
        self.grid_area = None
        self.marquee_area = None
        self.drag_target_slot = None
        self.drag_center = None
        self.area_w = 1920
        self.area_h = 1080 - BAR_RESERVE_BOTTOM

    @property
    def sz(self) -> dict:
        return SIZE_PRESETS[self.prefs["icon_size"]]

    def save_prefs(self):
        save_json_file(PREFS_FILE, self.prefs)

    def do_activate(self):
        if self.window is not None:
            self.window.present()
            return

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 1,
        )

        win = Gtk.Window(application=self)
        win.add_css_class("desktop-surface")
        win.set_decorated(False)
        self.window = win

        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "niri-desktop-icons")
        LayerShell.set_layer(win, LayerShell.Layer.BOTTOM)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.ON_DEMAND)
        LayerShell.set_exclusive_zone(win, 0)

        target_mon = find_target_monitor()
        if target_mon is not None:
            LayerShell.set_monitor(win, target_mon)
            geom = target_mon.get_geometry()
            self.area_w = max(800, geom.width)
            self.area_h = max(600, geom.height - BAR_RESERVE_BOTTOM)

        LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
        LayerShell.set_anchor(win, LayerShell.Edge.LEFT, True)
        LayerShell.set_anchor(win, LayerShell.Edge.BOTTOM, True)
        LayerShell.set_anchor(win, LayerShell.Edge.RIGHT, True)
        LayerShell.set_margin(win, LayerShell.Edge.BOTTOM, BAR_RESERVE_BOTTOM)

        fixed = Gtk.Fixed()
        fixed.set_hexpand(True)
        fixed.set_vexpand(True)
        self.fixed = fixed

        grid_area = Gtk.DrawingArea()
        grid_area.set_hexpand(True)
        grid_area.set_vexpand(True)
        grid_area.set_can_target(False)
        grid_area.set_draw_func(self.draw_drag_grid)
        self.grid_area = grid_area

        marquee_area = Gtk.DrawingArea()
        marquee_area.set_hexpand(True)
        marquee_area.set_vexpand(True)
        marquee_area.set_can_target(False)
        marquee_area.set_draw_func(self.draw_marquee)
        self.marquee_area = marquee_area

        overlay = Gtk.Overlay()
        overlay.set_child(grid_area)
        overlay.add_overlay(fixed)
        overlay.add_overlay(marquee_area)

        drag = Gtk.GestureDrag.new()
        drag.set_button(1)
        drag.connect("drag-begin", self.on_canvas_drag_begin)
        drag.connect("drag-update", self.on_canvas_drag_update)
        drag.connect("drag-end", self.on_canvas_drag_end)
        fixed.add_controller(drag)

        dbl = Gtk.GestureClick.new()
        dbl.set_button(1)
        dbl.connect("pressed", self.on_canvas_left_click)
        fixed.add_controller(dbl)

        rclick = Gtk.GestureClick.new()
        rclick.set_button(3)
        rclick.connect("pressed", self.on_canvas_right_click)
        fixed.add_controller(rclick)

        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.connect("key-pressed", self.on_key_pressed)
        win.add_controller(key_ctrl)

        win.set_child(overlay)

        def on_desktop_focus(w, _pspec):
            try:
                with open("/tmp/niri_desktop_focused", "w", encoding="utf-8") as f:
                    f.write("1" if w.is_active() else "0")
            except Exception:
                pass

        win.connect("notify::is-active", on_desktop_focus)
        self.populate()
        self.watch_directory()
        win.present()

    def hit_test_item(self, x: float, y: float) -> str | None:
        if not self.prefs["show_icons"]:
            return None
        iw, ih = self.sz["icon_w"], self.sz["icon_h"] + 6
        for fname in self.items:
            px, py = self.positions.get(fname, [PAD_X, PAD_Y])
            if px <= x <= px + iw and py <= y <= py + ih:
                return fname
        return None

    def on_key_pressed(self, _ctrl, keyval, _keycode, state):
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if keyval == Gdk.KEY_Escape:
            self.close_popover()
            self.clear_selection()
            return True
        if ctrl and keyval in (Gdk.KEY_a, Gdk.KEY_A):
            self.set_selection(set(self.items.keys()))
            return True
        if keyval in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete) and self.selected_names:
            self.trash_items(list(self.selected_names))
            return True
        return False

    def trash_items(self, names: list[str]):
        changed = False
        for fname in names:
            info = self.items.get(fname)
            if not info:
                continue
            try:
                Gio.File.new_for_path(info["path"]).trash(None)
                self.positions.pop(fname, None)
                changed = True
            except Exception:
                pass
        if changed:
            self.clear_selection()
            save_json_file(POSITIONS_FILE, self.positions)
            self.schedule_reload()

    def is_multi_modifier(self, gesture) -> bool:
        state = gesture.get_current_event_state()
        try:
            display = Gdk.Display.get_default()
            seat = display.get_default_seat() if display else None
            kb = seat.get_keyboard() if seat else None
            if kb is not None:
                state |= kb.get_modifier_state()
        except Exception:
            pass
        return bool(state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK))

    def on_canvas_left_click(self, gesture, n_press, x, y):
        self.close_popover()
        mod_multi = self.is_multi_modifier(gesture)
        hit = self.hit_test_item(x, y)
        self._pending_collapse = None

        if hit is None:
            if not mod_multi:
                self.clear_selection()
            return

        info = self.items[hit]
        if mod_multi:
            self.toggle_select(hit)
            return

        if n_press == 2:
            self.select_only(hit)
            launch_item(info["path"], info["app_info"])
            return

        if hit in self.selected_names and len(self.selected_names) > 1:
            # Keep multi-selection intact in case the user drags the whole group
            self._pending_collapse = hit
        else:
            self.select_only(hit)

    def on_canvas_drag_begin(self, gesture, sx, sy):
        mod_multi = self.is_multi_modifier(gesture)
        hit = self.hit_test_item(sx, sy)

        if hit is None:
            self.drag_info = None
            self.marquee = {
                "sx": sx,
                "sy": sy,
                "cx": sx,
                "cy": sy,
                "base": set(self.selected_names) if mod_multi else set(),
                "mod": mod_multi,
                "active": False,
            }
            return

        self.marquee = None
        if mod_multi:
            # Don't drag when Shift/Ctrl clicking to toggle selection cleanly
            self.drag_info = None
            return

        if hit not in self.selected_names:
            self.select_only(hit)

        drag_items = []
        for fname in sorted(self.selected_names):
            info = self.items.get(fname)
            if not info:
                continue
            ox, oy = self.positions.get(fname, [PAD_X, PAD_Y])
            drag_items.append({
                "fname": fname,
                "wrap": info["wrap"],
                "box": info["box"],
                "ox": ox,
                "oy": oy,
            })

        primary = next((d for d in drag_items if d["fname"] == hit), drag_items[0] if drag_items else None)
        if primary is None:
            self.drag_info = None
            return

        self.drag_info = {
            "primary": primary,
            "items": drag_items,
            "moved": False,
        }

    def draw_marquee(self, _area, cr, _width, _height):
        if not self.marquee or not self.marquee.get("active"):
            return
        x1 = min(self.marquee["sx"], self.marquee["cx"])
        y1 = min(self.marquee["sy"], self.marquee["cy"])
        rw = abs(self.marquee["cx"] - self.marquee["sx"])
        rh = abs(self.marquee["cy"] - self.marquee["sy"])
        if rw < 2 and rh < 2:
            return
        cr.rectangle(x1, y1, rw, rh)
        cr.set_source_rgba(0.38, 0.80, 1.0, 0.22)
        cr.fill_preserve()
        cr.set_source_rgba(0.38, 0.80, 1.0, 0.92)
        cr.set_line_width(1.8)
        cr.stroke()

    def draw_drag_grid(self, _area, cr, width, height):
        # Draw proximity-growing crimson grid while dragging icons
        if not self.prefs["snap_grid"]:
            return
        if not self.drag_info or not self.drag_info.get("moved") or not self.drag_center:
            return

        cw, ch = self.sz["cell_w"], self.sz["cell_h"]
        iw, ih = self.sz["icon_w"], self.sz["icon_h"]
        mx, my = self.drag_center
        radius = 300.0
        max_cols = max(1, (int(width) - PAD_X * 2) // cw)
        max_rows = max(1, (int(height) - PAD_Y - 12) // ch)

        def rounded_rect(x, y, w, h, r):
            cr.new_sub_path()
            cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
            cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()

        for col in range(max_cols):
            for row in range(max_rows):
                cx = PAD_X + col * cw
                cy = PAD_Y + row * ch
                cell_mid_x = cx + iw * 0.5
                cell_mid_y = cy + ih * 0.5
                dist = math.hypot(cell_mid_x - mx, cell_mid_y - my)
                if dist >= radius:
                    continue
                if rect_overlaps_any(cx, cy, iw, ih, self.widget_rects):
                    continue

                p = (1.0 - dist / radius) ** 1.45
                is_target = self.drag_target_slot == (cx, cy)

                scale = 1.0 if is_target else (0.52 + 0.48 * p)
                rw = iw * scale
                rh = ih * scale
                rx = cell_mid_x - rw * 0.5
                ry = cell_mid_y - rh * 0.5
                rr = max(6.0, 12.0 * scale)

                rounded_rect(rx, ry, rw, rh, rr)
                if is_target:
                    cr.set_source_rgba(0.38, 0.80, 1.0, 0.28)
                    cr.fill_preserve()
                    cr.set_source_rgba(0.38, 0.80, 1.0, 0.95)
                    cr.set_line_width(2.0)
                    cr.stroke()
                else:
                    cr.set_source_rgba(0.38, 0.80, 1.0, 0.12 * p)
                    cr.fill_preserve()
                    cr.set_source_rgba(0.38, 0.80, 1.0, 0.65 * p)
                    cr.set_line_width(1.0 + 0.8 * p)
                    cr.stroke()

    def nearest_valid_slot(self, x: float, y: float, occupied: set[tuple[int, int]]) -> tuple[int, int]:
        cw, ch = self.sz["cell_w"], self.sz["cell_h"]
        iw, ih = self.sz["icon_w"], self.sz["icon_h"]
        max_cols = max(1, (self.area_w - PAD_X * 2) // cw)
        max_rows = max(1, (self.area_h - PAD_Y - 12) // ch)
        best = None
        best_dist = float("inf")
        for col in range(max_cols):
            for row in range(max_rows):
                cx = PAD_X + col * cw
                cy = PAD_Y + row * ch
                if (cx, cy) in occupied:
                    continue
                if rect_overlaps_any(cx, cy, iw, ih, self.widget_rects):
                    continue
                d = math.hypot(cx - x, cy - y)
                if d < best_dist:
                    best_dist = d
                    best = (cx, cy)
        return best if best is not None else (PAD_X, PAD_Y)

    def on_canvas_drag_update(self, _gesture, dx, dy):
        # Rubber-band box selection on empty desktop
        if self.marquee is not None:
            if not self.marquee["active"] and (abs(dx) > 4 or abs(dy) > 4):
                self.marquee["active"] = True
                self.close_popover()
            if not self.marquee["active"]:
                return
            self.marquee["cx"] = self.marquee["sx"] + dx
            self.marquee["cy"] = self.marquee["sy"] + dy
            x1 = min(self.marquee["sx"], self.marquee["cx"])
            y1 = min(self.marquee["sy"], self.marquee["cy"])
            x2 = max(self.marquee["sx"], self.marquee["cx"])
            y2 = max(self.marquee["sy"], self.marquee["cy"])
            iw, ih = self.sz["icon_w"], self.sz["icon_h"] + 6
            inside = set()
            for fname in self.items:
                px, py = self.positions.get(fname, [PAD_X, PAD_Y])
                if px < x2 and px + iw > x1 and py < y2 and py + ih > y1:
                    inside.add(fname)
            if self.marquee["mod"]:
                # Shift/Ctrl + box drag toggles icons inside the box against existing selection
                self.set_selection(self.marquee["base"] ^ inside)
            else:
                self.set_selection(inside)
            if self.marquee_area is not None:
                self.marquee_area.queue_draw()
            return

        d = self.drag_info
        if not d:
            return
        if not d["moved"] and (abs(dx) > 5 or abs(dy) > 5):
            d["moved"] = True
            self._pending_collapse = None
            for it in d["items"]:
                it["box"].add_css_class("dragging")
            self.widget_rects = load_widget_rects()
            self.close_popover()
        if not d["moved"]:
            return

        iw, ih = self.sz["icon_w"], self.sz["icon_h"]
        for it in d["items"]:
            nx = max(PAD_X, min(self.area_w - iw - PAD_X, it["ox"] + dx))
            ny = max(PAD_Y, min(self.area_h - ih - 8, it["oy"] + dy))
            self.fixed.move(it["wrap"], nx, ny)

        p = d["primary"]
        pnx = max(PAD_X, min(self.area_w - iw - PAD_X, p["ox"] + dx))
        pny = max(PAD_Y, min(self.area_h - ih - 8, p["oy"] + dy))
        self.drag_center = (pnx + iw * 0.5, pny + ih * 0.5)
        if self.prefs["snap_grid"]:
            dragged_names = {it["fname"] for it in d["items"]}
            occupied = {tuple(pos) for k, pos in self.positions.items() if k not in dragged_names}
            self.drag_target_slot = self.nearest_valid_slot(pnx, pny, occupied)
        else:
            self.drag_target_slot = None
        if self.grid_area is not None:
            self.grid_area.queue_draw()

    def on_canvas_drag_end(self, _gesture, dx, dy):
        if self.marquee is not None:
            self.marquee = None
            if self.marquee_area is not None:
                self.marquee_area.queue_draw()
            return

        d = self.drag_info
        self.drag_info = None
        self.drag_target_slot = None
        self.drag_center = None
        if self.grid_area is not None:
            self.grid_area.queue_draw()
        if not d:
            return
        for it in d["items"]:
            it["box"].remove_css_class("dragging")
        if not d["moved"]:
            if self._pending_collapse is not None:
                self.select_only(self._pending_collapse)
                self._pending_collapse = None
            return

        iw, ih = self.sz["icon_w"], self.sz["icon_h"]
        dragged_names = {it["fname"] for it in d["items"]}
        occupied = {tuple(pos) for k, pos in self.positions.items() if k not in dragged_names}

        for it in d["items"]:
            nx = max(PAD_X, min(self.area_w - iw - PAD_X, it["ox"] + dx))
            ny = max(PAD_Y, min(self.area_h - ih - 8, it["oy"] + dy))
            if self.prefs["snap_grid"] or rect_overlaps_any(nx, ny, iw, ih, self.widget_rects):
                sx, sy = self.nearest_valid_slot(nx, ny, occupied)
            else:
                sx, sy = int(round(nx)), int(round(ny))
            self.fixed.move(it["wrap"], sx, sy)
            self.positions[it["fname"]] = [sx, sy]
            occupied.add((sx, sy))

        save_json_file(POSITIONS_FILE, self.positions)

    def on_canvas_right_click(self, _gesture, _n_press, x, y):
        hit = self.hit_test_item(x, y)
        if hit is not None:
            self.open_icon_menu(hit, x, y)
        else:
            self.open_desktop_menu(x, y)

    def close_popover(self):
        if self.active_popover is not None:
            try:
                self.active_popover.popdown()
                self.active_popover.unparent()
            except Exception:
                pass
            self.active_popover = None

    def clear_selection(self):
        for fname in list(self.selected_names):
            info = self.items.get(fname)
            if info is not None:
                info["box"].remove_css_class("selected")
        self.selected_names.clear()

    def set_selection(self, names: set[str]):
        valid = {n for n in names if n in self.items}
        for fname, info in self.items.items():
            if fname in valid:
                info["box"].add_css_class("selected")
            else:
                info["box"].remove_css_class("selected")
        self.selected_names = valid

    def select_only(self, fname: str):
        self.set_selection({fname})

    def toggle_select(self, fname: str):
        if fname in self.selected_names:
            self.selected_names.discard(fname)
            info = self.items.get(fname)
            if info is not None:
                info["box"].remove_css_class("selected")
        elif fname in self.items:
            self.selected_names.add(fname)
            self.items[fname]["box"].add_css_class("selected")

    def snap_to_grid(self, x: float, y: float) -> tuple[int, int]:
        cw, ch = self.sz["cell_w"], self.sz["cell_h"]
        max_cols = max(1, (self.area_w - PAD_X * 2) // cw)
        max_rows = max(1, (self.area_h - PAD_Y - 12) // ch)
        col = max(0, min(max_cols - 1, round((x - PAD_X) / cw)))
        row = max(0, min(max_rows - 1, round((y - PAD_Y) / ch)))
        return PAD_X + col * cw, PAD_Y + row * ch

    def first_free_slot(self, occupied: set[tuple[int, int]]) -> tuple[int, int]:
        cw, ch = self.sz["cell_w"], self.sz["cell_h"]
        iw, ih = self.sz["icon_w"], self.sz["icon_h"]
        max_cols = max(1, (self.area_w - PAD_X * 2) // cw)
        max_rows = max(1, (self.area_h - PAD_Y - 12) // ch)
        for col in range(max_cols):
            for row in range(max_rows):
                pos = (PAD_X + col * cw, PAD_Y + row * ch)
                if pos in occupied:
                    continue
                if rect_overlaps_any(pos[0], pos[1], iw, ih, self.widget_rects):
                    continue
                return pos
        return (PAD_X, PAD_Y)

    def show_paged_menu(self, x: float, y: float, pages: dict[str, list]):
        """Smooth slide-navigated multi-level popover menu (zero Wayland sub-popup glitches)."""
        self.close_popover()
        pop = Gtk.Popover()
        pop.add_css_class("desktop-menu")
        pop.set_has_arrow(False)
        pop.set_autohide(True)
        pop.set_parent(self.fixed)

        rect = Gdk.Rectangle()
        rect.x = int(x)
        rect.y = int(y)
        rect.width = 1
        rect.height = 1
        pop.set_pointing_to(rect)

        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        stack.set_transition_duration(140)
        stack.set_vhomogeneous(False)
        stack.set_hhomogeneous(False)

        for page_name, entries in pages.items():
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            if page_name != "main":
                back_btn = Gtk.Button(label="←  Volver")
                back_btn.add_css_class("ctx-back")
                back_btn.set_halign(Gtk.Align.FILL)
                ch = back_btn.get_child()
                if isinstance(ch, Gtk.Label):
                    ch.set_xalign(0.0)
                back_btn.connect("clicked", lambda _b: stack.set_visible_child_name("main"))
                box.append(back_btn)
                sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
                sep.add_css_class("ctx-sep")
                box.append(sep)

            for entry in entries:
                if entry is None:
                    sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
                    sep.add_css_class("ctx-sep")
                    box.append(sep)
                    continue

                label_text, action, is_danger = entry
                btn = Gtk.Button(label=label_text)
                btn.add_css_class("ctx-item")
                if is_danger:
                    btn.add_css_class("ctx-danger")
                btn.set_halign(Gtk.Align.FILL)
                ch = btn.get_child()
                if isinstance(ch, Gtk.Label):
                    ch.set_xalign(0.0)

                if isinstance(action, str):
                    btn.connect("clicked", lambda _b, target=action: stack.set_visible_child_name(target))
                else:
                    def on_click(_b, cb=action):
                        self.close_popover()
                        cb()
                    btn.connect("clicked", on_click)

                box.append(btn)

            stack.add_named(box, page_name)

        stack.set_visible_child_name("main")
        pop.set_child(stack)
        self.active_popover = pop
        pop.popup()

    def ask_text_dialog(self, title: str, initial_text: str, on_confirm):
        dlg = Gtk.Window(application=self)
        dlg.add_css_class("input-dialog")
        dlg.set_title(title)
        dlg.set_default_size(360, 120)
        dlg.set_resizable(False)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        vbox.set_margin_top(16)
        vbox.set_margin_bottom(16)
        vbox.set_margin_start(16)
        vbox.set_margin_end(16)

        lbl = Gtk.Label(label=title)
        lbl.set_xalign(0.0)
        vbox.append(lbl)

        entry = Gtk.Entry()
        entry.set_text(initial_text)
        entry.select_region(0, -1)
        vbox.append(entry)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_halign(Gtk.Align.END)

        cancel_btn = Gtk.Button(label="Cancelar")
        cancel_btn.connect("clicked", lambda _b: dlg.close())

        ok_btn = Gtk.Button(label="Aceptar")
        ok_btn.add_css_class("crimson-btn")

        def submit(*_args):
            val = entry.get_text().strip()
            dlg.close()
            if val:
                on_confirm(val)

        ok_btn.connect("clicked", submit)
        entry.connect("activate", submit)

        btn_row.append(cancel_btn)
        btn_row.append(ok_btn)
        vbox.append(btn_row)

        dlg.set_child(vbox)
        dlg.present()
        entry.grab_focus()

    def ask_shortcut_dialog(self, click_pos: tuple[int, int]):
        dlg = Gtk.Window(application=self)
        dlg.add_css_class("input-dialog")
        dlg.set_title("Nuevo acceso directo")
        dlg.set_default_size(400, 190)
        dlg.set_resizable(False)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        vbox.set_margin_top(16)
        vbox.set_margin_bottom(16)
        vbox.set_margin_start(16)
        vbox.set_margin_end(16)

        l1 = Gtk.Label(label="Nombre del acceso directo:")
        l1.set_xalign(0.0)
        e_name = Gtk.Entry()
        e_name.set_placeholder_text("Ej: YouTube, Mi App, Juego...")

        l2 = Gtk.Label(label="Comando o enlace web (URL / ruta):")
        l2.set_xalign(0.0)
        e_cmd = Gtk.Entry()
        e_cmd.set_placeholder_text("Ej: https://youtube.com  o  steam  o  firefox")

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_halign(Gtk.Align.END)
        cancel_btn = Gtk.Button(label="Cancelar")
        cancel_btn.connect("clicked", lambda _b: dlg.close())
        ok_btn = Gtk.Button(label="Crear")
        ok_btn.add_css_class("crimson-btn")

        def submit(*_args):
            name = e_name.get_text().strip()
            cmd = e_cmd.get_text().strip()
            dlg.close()
            if not name or not cmd:
                return
            safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", name).strip("_") or "acceso"
            fname = f"{safe}.desktop"
            target = os.path.join(DESKTOP_DIR, fname)
            if cmd.startswith(("http://", "https://")):
                exec_line = f"xdg-open {cmd}"
                icon_name = "web-browser"
            else:
                exec_line = cmd
                icon_name = "application-x-executable"
            content = (
                "[Desktop Entry]\n"
                "Type=Application\n"
                f"Name={name}\n"
                f"Exec={exec_line}\n"
                f"Icon={icon_name}\n"
                "Terminal=false\n"
            )
            with open(target, "w", encoding="utf-8") as f:
                f.write(content)
            os.chmod(target, 0o755)
            self.positions[fname] = [click_pos[0], click_pos[1]]
            save_json_file(POSITIONS_FILE, self.positions)
            self.schedule_reload()

        ok_btn.connect("clicked", submit)
        e_cmd.connect("activate", submit)

        for w in (l1, e_name, l2, e_cmd, btn_row):
            vbox.append(w)
        btn_row.append(cancel_btn)
        btn_row.append(ok_btn)

        dlg.set_child(vbox)
        dlg.present()
        e_name.grab_focus()

    def open_desktop_menu(self, x: float, y: float):
        self.clear_selection()
        occupied = {tuple(pos) for pos in self.positions.values()}
        click_pos = self.nearest_valid_slot(x, y, occupied)

        def set_size(mode: str):
            self.prefs["icon_size"] = mode
            self.save_prefs()
            self.populate()

        def toggle_snap():
            self.prefs["snap_grid"] = not self.prefs["snap_grid"]
            self.save_prefs()
            if self.prefs["snap_grid"]:
                self.populate()

        def toggle_show_icons():
            self.prefs["show_icons"] = not self.prefs["show_icons"]
            self.save_prefs()
            self.populate()

        def sort_icons(by: str):
            self.prefs["sort_by"] = by
            self.save_prefs()
            self.positions = {}
            save_json_file(POSITIONS_FILE, self.positions)
            self.populate()

        def make_new_item(title: str, default_name: str, ext: str, creator):
            def on_confirm(name: str):
                safe = name.replace("/", "_")
                if ext and not safe.lower().endswith(ext):
                    safe += ext
                target = os.path.join(DESKTOP_DIR, safe)
                if not os.path.exists(target):
                    creator(target)
                self.positions[safe] = [click_pos[0], click_pos[1]]
                save_json_file(POSITIONS_FILE, self.positions)
                self.schedule_reload()

            self.ask_text_dialog(title, default_name, on_confirm)

        def create_txt(path: str):
            with open(path, "w", encoding="utf-8") as f:
                f.write("")
            open_text_file(path)

        def create_zip(path: str):
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED):
                pass

        def open_mission_center():
            if shutil.which("missioncenter"):
                subprocess.Popen(["missioncenter"], start_new_session=True)
            else:
                notify("Mission Center", "Instálalo con: sudo pacman -S mission-center")

        def open_nvidia():
            if shutil.which("nvidia-settings"):
                subprocess.Popen(["nvidia-settings"], start_new_session=True)
            else:
                notify("NVIDIA", "nvidia-settings no está instalado.")

        def open_fastfetch():
            subprocess.Popen(
                [
                    "alacritty",
                    "-e",
                    "sh",
                    "-c",
                    'fastfetch; echo ""; printf "Presiona Enter para cerrar..."; read _',
                ],
                start_new_session=True,
            )

        def open_display_cfg():
            open_text_file(DISPLAY_KDL)

        cur_sz = self.prefs["icon_size"]
        chk_snap = "✓ " if self.prefs["snap_grid"] else "   "
        chk_show = "✓ " if self.prefs["show_icons"] else "   "

        pages = {
            "main": [
                ("👁️  Ver  ▸", "view", False),
                ("⇅   Ordenar por  ▸", "sort", False),
                ("↻   Actualizar", self.populate, False),
                None,
                ("➕  Nuevo  ▸", "new", False),
                ("📲  Añadir aplicación al escritorio...", lambda: subprocess.Popen(["python3", APP_TO_DESKTOP], start_new_session=True), False),
                None,
                ("🎙️  TV Lyrics Radar (Letras por micrófono)", lambda: subprocess.Popen([TV_LYRICS_RADAR], start_new_session=True), False),
                ("📂  Explorador de archivos", lambda: subprocess.Popen(["nautilus"], start_new_session=True), False),
                ("🖥️  Configuración de pantalla", open_display_cfg, False),
                ("⚙️  Configuración del sistema", lambda: subprocess.Popen(["python3", SETTINGS_APP], start_new_session=True), False),
                ("🎨  Personalizar  ▸", "personalize", False),
                ("💻  Abrir en Terminal", lambda: subprocess.Popen(["alacritty", "--working-directory", DESKTOP_DIR], start_new_session=True), False),
                None,
                ("⋯   Mostrar más opciones  ▸", "more", False),
            ],
            "view": [
                (("✓ " if cur_sz == "large" else "   ") + "Iconos grandes", lambda: set_size("large"), False),
                (("✓ " if cur_sz == "medium" else "   ") + "Iconos medianos", lambda: set_size("medium"), False),
                (("✓ " if cur_sz == "small" else "   ") + "Iconos pequeños", lambda: set_size("small"), False),
                None,
                (chk_snap + "Alinear iconos a la cuadrícula", toggle_snap, False),
                (chk_show + "Mostrar iconos del escritorio", toggle_show_icons, False),
            ],
            "sort": [
                ("🔤  Nombre", lambda: sort_icons("name"), False),
                ("📏  Tamaño", lambda: sort_icons("size"), False),
                ("🧩  Tipo de archivo", lambda: sort_icons("type"), False),
                ("🕒  Fecha de modificación", lambda: sort_icons("date"), False),
            ],
            "new": [
                ("📁  Carpeta", lambda: make_new_item("Nueva carpeta", "Nueva carpeta", "", lambda p: os.makedirs(p, exist_ok=True)), False),
                ("📲  Aplicación instalada al escritorio...", lambda: subprocess.Popen(["python3", APP_TO_DESKTOP], start_new_session=True), False),
                ("🔗  Acceso directo (.desktop)", lambda: self.ask_shortcut_dialog(click_pos), False),
                None,
                ("📝  Documento de texto (.txt)", lambda: make_new_item("Nuevo documento de texto", "Nota.txt", ".txt", create_txt), False),
                ("📄  Documento de Word (.docx)", lambda: make_new_item("Nuevo documento de Word", "Documento.docx", ".docx", create_minimal_docx), False),
                ("📊  Hoja de cálculo (.xlsx)", lambda: make_new_item("Nueva hoja de cálculo", "Hoja.xlsx", ".xlsx", create_minimal_xlsx), False),
                ("📦  Carpeta comprimida (.zip)", lambda: make_new_item("Nuevo archivo ZIP", "Archivo.zip", ".zip", create_zip), False),
            ],
            "personalize": [
                ("🪟  Fondo oficial Windows 11 Bloom", lambda: subprocess.Popen(["sh", "-c", "pkill -f linux-wallpaperengine; noctalia msg wallpaper-set /home/andresa/Imágenes/Wallpapers/win11-bloom-dark.png"], start_new_session=True), False),
                ("🎬  Fondos animados (Wallpaper Engine)", lambda: subprocess.Popen(["python3", WALLPAPER_PICKER], start_new_session=True), False),
                ("🔄  Refrescar fondo animado actual", lambda: subprocess.Popen(["python3", WALLPAPER_PICKER, "apply"], start_new_session=True), False),
                ("🖼️  Fondos estáticos (Noctalia)", lambda: subprocess.Popen(["noctalia", "msg", "panel-toggle", "wallpaper"], start_new_session=True), False),
                None,
                ("🎨  Colores y tema de pantalla", lambda: subprocess.Popen(["noctalia", "msg", "settings-open", "theme"], start_new_session=True), False),
                ("🧩  Editar Widgets del escritorio", lambda: subprocess.Popen(["noctalia", "msg", "desktop-widgets-edit"], start_new_session=True), False),
                ("🎵  Personalizar letras superiores", lambda: subprocess.Popen(["python3", LYRICS_EDITOR], start_new_session=True), False),
                ("🔔  Personalizar notificaciones (GIF / Imagen / Sonido)", lambda: subprocess.Popen(["python3", NOTIF_CUSTOMIZER], start_new_session=True), False),
                ("🏆  Probar Trofeo Platino PS5", lambda: subprocess.Popen(["notify-send", "-a", "PlayStation 5", "Trofeo Platino Desbloqueado", "Tu sistema CachyOS + Niri quedó épico"], start_new_session=True), False),
            ],
            "more": [
                ("🟢  Panel de control de NVIDIA", open_nvidia, False),
                ("📊  Administrador de tareas (Mission Center)", open_mission_center, False),
                ("🖥️  Especificaciones del PC (Fastfetch)", open_fastfetch, False),
                ("⌨️  Ver todos mis atajos y comandos", lambda: subprocess.Popen(["niri", "msg", "action", "show-hotkey-overlay"], start_new_session=True), False),
                None,
                ("📂  Abrir Escritorio en Archivos", lambda: subprocess.Popen(["nautilus", DESKTOP_DIR], start_new_session=True), False),
                ("🐙  Abrir GitHub Hub (Repos y Cuentas)", lambda: subprocess.Popen(["python3", GITHUB_HUB], start_new_session=True), False),
                ("☁️  Guardar y subir config a GitHub", lambda: subprocess.Popen(["alacritty", "-e", "bash", "-c", f'"{SYNC_GITHUB}"; echo ""; printf "Presiona Enter para cerrar..."; read _'], start_new_session=True), False),
                ("⚙️  Ajustes generales (Noctalia)", lambda: subprocess.Popen(["noctalia", "msg", "settings-toggle"], start_new_session=True), False),
            ],
        }
        self.show_paged_menu(x, y, pages)

    def open_icon_menu(self, filename: str, x: float, y: float):
        if filename in self.selected_names and len(self.selected_names) > 1:
            sel = sorted(self.selected_names)
            count = len(sel)

            def open_all():
                for fn in sel:
                    inf = self.items.get(fn)
                    if inf:
                        launch_item(inf["path"], inf["app_info"])

            items = [
                (f"▶   Abrir seleccionados ({count})", open_all, False),
                ("✕   Quitar selección", self.clear_selection, False),
                None,
                (f"🗑   Mover a la papelera ({count} elementos)", lambda: self.trash_items(sel), True),
            ]
            self.show_paged_menu(x, y, {"main": items})
            return

        info = self.items[filename]
        path = info["path"]
        app_info = info["app_info"]
        display_name = info["display_name"]
        self.select_only(filename)

        def do_rename():
            def apply_rename(new_name: str):
                if filename.endswith(".desktop"):
                    try:
                        rename_desktop_entry(path, new_name)
                    except Exception:
                        pass
                else:
                    safe = new_name.replace("/", "_")
                    new_path = os.path.join(DESKTOP_DIR, safe)
                    if new_path != path and not os.path.exists(new_path):
                        os.rename(path, new_path)
                        if filename in self.positions:
                            self.positions[safe] = self.positions.pop(filename)
                            save_json_file(POSITIONS_FILE, self.positions)
                self.schedule_reload()

            self.ask_text_dialog("Cambiar nombre", display_name, apply_rename)

        def do_trash():
            try:
                Gio.File.new_for_path(path).trash(None)
                self.positions.pop(filename, None)
                save_json_file(POSITIONS_FILE, self.positions)
                self.schedule_reload()
            except Exception:
                pass

        items = [
            ("▶   Abrir", lambda: launch_item(path, app_info), False),
            ("✎   Cambiar nombre", do_rename, False),
        ]
        if filename.endswith(".txt") or (os.path.isfile(path) and not filename.endswith(".desktop")):
            items.insert(1, ("📝  Editar texto", lambda: open_text_file(path), False))
        items.extend([None, ("🗑   Mover a la papelera", do_trash, True)])
        self.show_paged_menu(x, y, {"main": items})

    def build_icon_widget(self, path: str):
        filename = os.path.basename(path)
        app_info = None
        gicon = None
        display_name = read_desktop_display_name(path)

        if filename.endswith(".desktop"):
            app_info = Gio.DesktopAppInfo.new_from_filename(path)
            if app_info is not None:
                gicon = app_info.get_icon()

        if gicon is None:
            try:
                gfile = Gio.File.new_for_path(path)
                info = gfile.query_info("standard::icon", Gio.FileQueryInfoFlags.NONE, None)
                gicon = info.get_icon()
            except Exception:
                gicon = Gio.ThemedIcon.new("application-x-executable")

        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        wrap.add_css_class("desktop-icon-wrap")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.add_css_class("desktop-icon-box")
        box.set_size_request(self.sz["icon_w"], self.sz["icon_h"])
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.START)

        img = Gtk.Image.new_from_gicon(gicon)
        img.set_pixel_size(self.sz["img"])
        box.append(img)

        lbl = Gtk.Label(label=display_name)
        lbl.add_css_class("desktop-label")
        lbl.add_css_class(f"desktop-label-{self.prefs['icon_size']}")
        lbl.set_justify(Gtk.Justification.CENTER)
        lbl.set_wrap(True)
        lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        lbl.set_lines(2)
        lbl.set_max_width_chars(11)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        box.append(lbl)

        wrap.append(box)
        return wrap, box, app_info, display_name

    def sort_entries(self, entries: list[str]) -> list[str]:
        by = self.prefs.get("sort_by", "name")

        def key_fn(fname: str):
            p = os.path.join(DESKTOP_DIR, fname)
            try:
                st = os.stat(p)
            except Exception:
                return (1, fname.lower())
            if by == "size":
                return (-st.st_size, fname.lower())
            if by == "date":
                return (-st.st_mtime, fname.lower())
            if by == "type":
                is_dir = 0 if os.path.isdir(p) else 1
                ext = os.path.splitext(fname)[1].lower()
                return (is_dir, ext, fname.lower())
            return (0 if os.path.isdir(p) else 1, fname.lower())

        return sorted(entries, key=key_fn)

    def populate(self):
        if self.fixed is None:
            return
        self.close_popover()
        self.clear_selection()
        self.items.clear()

        child = self.fixed.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.fixed.remove(child)
            child = nxt

        if not self.prefs["show_icons"] or not os.path.isdir(DESKTOP_DIR):
            return

        entries = self.sort_entries([e for e in os.listdir(DESKTOP_DIR) if not e.startswith(".")])
        existing_set = set(entries)
        self.positions = {k: v for k, v in self.positions.items() if k in existing_set}
        self.widget_rects = load_widget_rects()

        iw, ih = self.sz["icon_w"], self.sz["icon_h"]
        occupied: set[tuple[int, int]] = set()
        for fname in entries:
            if fname in self.positions:
                raw_x, raw_y = self.positions[fname]
                if self.prefs["snap_grid"]:
                    px, py = self.snap_to_grid(raw_x, raw_y)
                    if (px, py) in occupied or rect_overlaps_any(px, py, iw, ih, self.widget_rects):
                        px, py = self.nearest_valid_slot(px, py, occupied)
                else:
                    px, py = int(raw_x), int(raw_y)
                    if rect_overlaps_any(px, py, iw, ih, self.widget_rects):
                        px, py = self.nearest_valid_slot(px, py, occupied)
                self.positions[fname] = [px, py]
                occupied.add((px, py))

        for fname in entries:
            if fname not in self.positions:
                px, py = self.first_free_slot(occupied)
                self.positions[fname] = [px, py]
                occupied.add((px, py))

        save_json_file(POSITIONS_FILE, self.positions)

        for fname in entries:
            path = os.path.join(DESKTOP_DIR, fname)
            px, py = self.positions[fname]
            wrap, box, app_info, display_name = self.build_icon_widget(path)
            self.items[fname] = {
                "wrap": wrap,
                "box": box,
                "path": path,
                "app_info": app_info,
                "display_name": display_name,
            }
            self.fixed.put(wrap, px, py)

    def schedule_reload(self, *_args):
        if self._reload_id is not None:
            GLib.source_remove(self._reload_id)
        self._reload_id = GLib.timeout_add(300, self._do_reload)

    def _do_reload(self):
        self._reload_id = None
        self.populate()
        return False

    def watch_directory(self):
        os.makedirs(DESKTOP_DIR, exist_ok=True)
        gdir = Gio.File.new_for_path(DESKTOP_DIR)
        self.monitor = gdir.monitor_directory(Gio.FileMonitorFlags.NONE, None)
        self.monitor.connect("changed", self.schedule_reload)
        if os.path.exists(NOCTALIA_SETTINGS):
            gs = Gio.File.new_for_path(NOCTALIA_SETTINGS)
            self.settings_monitor = gs.monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.settings_monitor.connect("changed", self.schedule_reload)


if __name__ == "__main__":
    DesktopIconsApp().run(None)
