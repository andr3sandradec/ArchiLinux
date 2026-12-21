#!/usr/bin/env python3
"""Crimson-themed GTK4 GUI editor for the top Media Lyrics island (tranzem/media-lyrics)."""

import os
import re
import subprocess
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, Gtk

PLUGIN_DIR = os.path.expanduser(
    "~/.local/state/noctalia/plugins/materialized/community/media-lyrics"
)
OVERLAY_FILE = os.path.join(PLUGIN_DIR, "overlay.luau")
PLUGIN_TOML = os.path.join(PLUGIN_DIR, "plugin.toml")
SETTINGS_TOML = os.path.expanduser("~/.local/state/noctalia/settings.toml")

CSS = b"""
window {
    background-color: #202020;
    color: #ffffff;
}
.title-lbl {
    font-size: 18px;
    font-weight: 600;
    color: #60cdff;
}
.section-lbl {
    font-size: 13px;
    font-weight: 500;
    color: #f0f0f0;
}
button.apply-btn {
    background-color: #60cdff;
    color: #000000;
    font-weight: 600;
    border-radius: 6px;
    padding: 8px 20px;
}
button.apply-btn:hover {
    background-color: #4cc2ff;
}
button.preset-btn {
    background-color: #2b2b2b;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 6px;
    color: #ffffff;
    padding: 4px 10px;
    font-size: 12px;
}
button.preset-btn:hover {
    background-color: #363636;
    border-color: rgba(96, 205, 255, 0.55);
}
"""


def read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def write_text(path: str, content: str):
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def rgba_to_hex(rgba: Gdk.RGBA) -> str:
    r = max(0, min(255, int(round(rgba.red * 255))))
    g = max(0, min(255, int(round(rgba.green * 255))))
    b = max(0, min(255, int(round(rgba.blue * 255))))
    return f"#{r:02x}{g:02x}{b:02x}"


def parse_current_state() -> dict:
    ov = read_text(OVERLAY_FILE)
    pt = read_text(PLUGIN_TOML)
    st = read_text(SETTINGS_TOML)

    def grab_num(text, pat, default):
        m = re.search(pat, text)
        return int(m.group(1)) if m else default

    def grab_str(text, pat, default):
        m = re.search(pat, text)
        return m.group(1) if m else default

    font_size = grab_num(ov, r"local FONT_ACTIVE\s*=\s*(\d+)", 15)
    margin = grab_num(ov, r"local MARGIN\s*=\s*(\d+)", 10)
    base_color = grab_str(ov, r'color\s*=\s*"(#[0-9a-fA-F]{6})"', "#ffffff")
    fill_color = grab_str(ov, r'fillColor\s*=\s*"(#[0-9a-fA-F]{6})"', "#dc143c")
    border_color = grab_str(ov, r'border\s*=\s*"(#[0-9a-fA-F]{6})', "#dc143c")
    bg_fill = grab_str(ov, r'fill\s*=\s*"([^"]+)"', "#000000")

    if bg_fill == "#000000":
        bg_mode = 0
    elif "/0." in bg_fill:
        bg_mode = 1
    else:
        bg_mode = 2

    m_out = re.search(r'\[\[layer\]\][^\[]*output\s*=\s*"([^"]+)"', pt)
    output_val = m_out.group(1) if m_out else "HDMI-A-2"

    anchor = grab_str(st, r'overlay_anchor\s*=\s*"([^"]+)"', "top")
    lines = grab_num(st, r"overlay_lines\s*=\s*(\d+)", 1)
    enabled = not bool(re.search(r"overlay_enabled\s*=\s*false", st))

    return {
        "font_size": font_size,
        "margin": margin,
        "base_color": base_color,
        "fill_color": fill_color,
        "border_color": border_color,
        "bg_mode": bg_mode,
        "output": output_val,
        "anchor": anchor,
        "lines": lines,
        "enabled": enabled,
    }


def apply_changes(cfg: dict):
    # 1. Update overlay.luau
    ov = read_text(OVERLAY_FILE)
    if ov:
        island_h = max(36, cfg["font_size"] + 24)
        island_r = island_h // 2
        if cfg["bg_mode"] == 0:
            fill_str = "#000000"
            border_str = cfg["border_color"]
            border_w = 1
        elif cfg["bg_mode"] == 1:
            fill_str = "surface_container/0.75"
            border_str = cfg["border_color"]
            border_w = 1
        else:
            fill_str = "surface_container/0.0"
            border_str = "surface_container/0.0"
            border_w = 0

        ov = re.sub(r"local FONT_ACTIVE\s*=\s*\d+", f"local FONT_ACTIVE = {cfg['font_size']}", ov)
        ov = re.sub(r"local MARGIN\s*=\s*\d+", f"local MARGIN = {cfg['margin']}", ov)
        ov = re.sub(
            r'color\s*=\s*"#[0-9a-fA-F]{6}"\s*,\s*fillColor\s*=\s*"#[0-9a-fA-F]{6}"',
            f'color = "{cfg["base_color"]}", fillColor = "{cfg["fill_color"]}"',
            ov,
        )
        ov = re.sub(
            r'(name\s*=\s*"music",\s*size\s*=\s*\d+,\s*color\s*=\s*)"#[0-9a-fA-F]{6}"',
            rf'\1"{cfg["fill_color"]}"',
            ov,
        )
        ov = re.sub(r"height\s*=\s*\d+,", f"height = {island_h},", ov, count=1)
        ov = re.sub(r'fill\s*=\s*"[^"]+",', f'fill = "{fill_str}",', ov, count=1)
        ov = re.sub(r"radius\s*=\s*\d+,", f"radius = {island_r},", ov, count=1)
        ov = re.sub(r'border\s*=\s*"[^"]+",', f'border = "{border_str}",', ov, count=1)
        ov = re.sub(r"borderWidth\s*=\s*\d+,", f"borderWidth = {border_w},", ov, count=1)
        write_text(OVERLAY_FILE, ov)

    # 2. Update plugin.toml output
    pt = read_text(PLUGIN_TOML)
    if pt:
        if re.search(r'(\[\[layer\]\][^\[]*)output\s*=\s*"[^"]+"', pt):
            pt = re.sub(
                r'(\[\[layer\]\][^\[]*)output\s*=\s*"[^"]+"',
                rf'\1output = "{cfg["output"]}"',
                pt,
            )
        else:
            pt = re.sub(
                r'(\[\[layer\]\]\s*\nid\s*=\s*"overlay"\s*\nentry\s*=\s*"overlay\.luau"\s*\nlayer\s*=\s*"top")',
                rf'\1\noutput = "{cfg["output"]}"',
                pt,
            )
        write_text(PLUGIN_TOML, pt)

    # 3. Update settings.toml
    st = read_text(SETTINGS_TOML)
    if st:
        st = re.sub(r'overlay_anchor\s*=\s*"[^"]+"', f'overlay_anchor = "{cfg["anchor"]}"', st)
        st = re.sub(r"overlay_lines\s*=\s*\d+", f"overlay_lines = {cfg['lines']}", st)
        en_val = "true" if cfg["enabled"] else "false"
        if re.search(r"overlay_enabled\s*=\s*(true|false)", st):
            st = re.sub(r"overlay_enabled\s*=\s*(true|false)", f"overlay_enabled = {en_val}", st)
        write_text(SETTINGS_TOML, st)

    # 4. Restart Noctalia cleanly so updated Luau & plugin.toml apply immediately
    subprocess.Popen(
        ["sh", "-c", "pkill -x noctalia; sleep 0.25; niri msg action spawn -- noctalia"],
        start_new_session=True,
    )


class LyricsEditorApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="local.niri.LyricsEditor")

    def do_activate(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        cur = parse_current_state()

        win = Gtk.Window(application=self)
        win.set_title("Personalizar Letras de Música")
        win.set_default_size(440, 520)
        win.set_resizable(False)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(18)
        root.set_margin_bottom(18)
        root.set_margin_start(20)
        root.set_margin_end(20)

        hdr = Gtk.Label(label="🎵  Personalizar Letras Superiores")
        hdr.add_css_class("title-lbl")
        hdr.set_xalign(0.0)
        root.append(hdr)

        def add_row(label_text: str, widget: Gtk.Widget):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            l = Gtk.Label(label=label_text)
            l.add_css_class("section-lbl")
            l.set_xalign(0.0)
            l.set_hexpand(True)
            r.append(l)
            r.append(widget)
            root.append(r)

        # Enabled switch
        sw_enabled = Gtk.Switch()
        sw_enabled.set_active(cur["enabled"])
        sw_enabled.set_valign(Gtk.Align.CENTER)
        add_row("Mostrar letras flotantes", sw_enabled)

        # Screen selector
        dd_screen = Gtk.DropDown.new_from_strings([
            "Solo LG UltraGear (Principal)",
            "Solo Samsung (Secundaria)",
            "Ambas pantallas",
        ])
        out_map = {"HDMI-A-2": 0, "HDMI-A-1": 1, "all": 2}
        dd_screen.set_selected(out_map.get(cur["output"], 0))
        add_row("Pantalla", dd_screen)

        # Position selector
        dd_pos = Gtk.DropDown.new_from_strings(["Arriba", "Centro", "Abajo"])
        pos_map = {"top": 0, "center": 1, "bottom": 2}
        dd_pos.set_selected(pos_map.get(cur["anchor"], 0))
        add_row("Posición vertical", dd_pos)

        # Background style
        dd_bg = Gtk.DropDown.new_from_strings([
            "Píldora negra opaca",
            "Píldora translúcida",
            "Sin fondo (solo texto)",
        ])
        dd_bg.set_selected(cur["bg_mode"])
        add_row("Estilo de islita", dd_bg)

        # Font size slider
        sc_font = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 10, 34, 1)
        sc_font.set_value(cur["font_size"])
        sc_font.set_size_request(190, -1)
        sc_font.set_draw_value(True)
        add_row("Tamaño de letra (px)", sc_font)

        # Margin slider
        sc_margin = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 80, 2)
        sc_margin.set_value(cur["margin"])
        sc_margin.set_size_request(190, -1)
        sc_margin.set_draw_value(True)
        add_row("Margen desde el borde (px)", sc_margin)

        # Lines
        dd_lines = Gtk.DropDown.new_from_strings(["1 línea (compacto)", "2 líneas"])
        dd_lines.set_selected(0 if cur["lines"] <= 1 else 1)
        add_row("Cantidad de líneas", dd_lines)

        # Colors
        def make_color_btn(hex_col: str) -> Gtk.ColorDialogButton:
            rgba = Gdk.RGBA()
            rgba.parse(hex_col)
            btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
            btn.set_rgba(rgba)
            return btn

        col_base = make_color_btn(cur["base_color"])
        col_fill = make_color_btn(cur["fill_color"])
        col_border = make_color_btn(cur["border_color"])

        add_row("Color base de letra", col_base)
        add_row("Color karaoke (relleno)", col_fill)
        add_row("Color del borde", col_border)

        # Quick red presets
        preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        presets = [
            ("Windows 11 Azul", "#ffffff", "#60cdff", "#383838"),
            ("Celeste Fluent", "#e8f6ff", "#4cc2ff", "#60cdff"),
            ("Blanco Puro", "#b0b0b8", "#ffffff", "#383838"),
            ("Carmesí", "#ffffff", "#dc143c", "#dc143c"),
        ]
        for pname, c1, c2, c3 in presets:
            b = Gtk.Button(label=pname)
            b.add_css_class("preset-btn")

            def pick_preset(_btn, a=c1, bb=c2, cc=c3):
                for widget, hx in ((col_base, a), (col_fill, bb), (col_border, cc)):
                    r = Gdk.RGBA()
                    r.parse(hx)
                    widget.set_rgba(r)

            b.connect("clicked", pick_preset)
            preset_row.append(b)
        root.append(preset_row)

        # Bottom action buttons
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        actions.set_halign(Gtk.Align.END)
        actions.set_margin_top(8)

        btn_close = Gtk.Button(label="Cerrar")
        btn_close.connect("clicked", lambda _b: win.close())

        btn_apply = Gtk.Button(label="Aplicar cambios")
        btn_apply.add_css_class("apply-btn")

        def on_apply(_b):
            outputs = ["HDMI-A-2", "HDMI-A-1", "all"]
            anchors = ["top", "center", "bottom"]
            new_cfg = {
                "enabled": sw_enabled.get_active(),
                "output": outputs[dd_screen.get_selected()],
                "anchor": anchors[dd_pos.get_selected()],
                "bg_mode": dd_bg.get_selected(),
                "font_size": int(sc_font.get_value()),
                "margin": int(sc_margin.get_value()),
                "lines": 1 if dd_lines.get_selected() == 0 else 2,
                "base_color": rgba_to_hex(col_base.get_rgba()),
                "fill_color": rgba_to_hex(col_fill.get_rgba()),
                "border_color": rgba_to_hex(col_border.get_rgba()),
            }
            apply_changes(new_cfg)

        btn_apply.connect("clicked", on_apply)
        actions.append(btn_close)
        actions.append(btn_apply)
        root.append(actions)

        win.set_child(root)
        win.present()


if __name__ == "__main__":
    LyricsEditorApp().run(None)
