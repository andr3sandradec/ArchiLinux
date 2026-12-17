#!/usr/bin/env python3
"""Crimson-black GTK4 GUI to customize PS5 notifications: custom GIF/image, custom MP3/WAV/OGG sounds, and special event triggers."""

import json
import os
import subprocess
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, Gio, Gtk

CONFIG_FILE = os.path.expanduser("~/.config/niri/scripts/ps5_notif_config.json")

DEFAULT_CONFIG = {
    "normal_media": "",
    "special_media": "",
    "normal_sound": "",
    "special_sound": "",
    "mute_normal": False,
    "mute_special": False,
    "special_keywords": "trofeo, platino, platinum, trophy, achievement, logro, desbloqueado, unlocked, steam, heroic, descarga",
    "special_tag": "TROFEO PLATINO",
}

CSS = b"""
window {
    background-color: #09090e;
    color: #ffffff;
}
.hdr {
    font-size: 18px;
    font-weight: 700;
    color: #ff2e55;
}
.sec-title {
    font-size: 13px;
    font-weight: 700;
    color: #ff4d6d;
    margin-top: 6px;
}
.sub-lbl {
    font-size: 12px;
    color: #c8c8d4;
}
entry {
    background-color: #14141d;
    color: #ffffff;
    border: 1px solid rgba(220, 20, 60, 0.45);
    border-radius: 8px;
    padding: 6px 10px;
}
button.pick-btn {
    background-color: #191924;
    color: #ffffff;
    border: 1px solid rgba(220, 20, 60, 0.55);
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 12px;
}
button.pick-btn:hover {
    background-color: rgba(220, 20, 60, 0.35);
}
button.crimson-btn {
    background-color: #dc143c;
    color: #ffffff;
    border-radius: 9px;
    padding: 8px 16px;
    font-weight: 700;
}
button.crimson-btn:hover {
    background-color: #ff1e4d;
}
"""


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                cfg.update(data)
    except Exception:
        pass
    return cfg


def save_config(cfg: dict):
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


class NotifCustomizerApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="local.niri.PS5NotifCustomizer")

    def do_activate(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        cfg = load_config()
        win = Gtk.Window(application=self)
        win.set_title("Personalizar Notificaciones PS5 (GIF / Imagen / Sonido)")
        win.set_default_size(540, 560)
        win.set_resizable(False)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(16)
        root.set_margin_bottom(16)
        root.set_margin_start(18)
        root.set_margin_end(18)

        hdr = Gtk.Label(label="🔔  Personalizar Notificaciones PS5")
        hdr.add_css_class("hdr")
        hdr.set_xalign(0.0)
        root.append(hdr)

        def make_picker_row(label_text: str, initial: str, is_audio: bool):
            lbl = Gtk.Label(label=label_text)
            lbl.add_css_class("sub-lbl")
            lbl.set_xalign(0.0)
            root.append(lbl)

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            entry = Gtk.Entry()
            entry.set_hexpand(True)
            entry.set_text(initial)
            entry.set_placeholder_text("Elige un archivo o déjalo vacío..." if not is_audio else "Elige un .mp3 / .wav / .ogg (vacío = sin sonido)")

            btn_pick = Gtk.Button(label="Elegir…")
            btn_pick.add_css_class("pick-btn")

            btn_clear = Gtk.Button(label="✕")
            btn_clear.add_css_class("pick-btn")
            btn_clear.connect("clicked", lambda _b: entry.set_text(""))

            def on_pick(_b):
                dlg = Gtk.FileDialog()
                dlg.set_title(label_text)
                f = Gtk.FileFilter()
                if is_audio:
                    f.set_name("Audio (MP3, WAV, OGG, FLAC)")
                    for pat in ("*.mp3", "*.wav", "*.ogg", "*.flac", "*.m4a", "*.opus"):
                        f.add_pattern(pat)
                else:
                    f.set_name("Imágenes y GIFs (GIF, PNG, JPG, WEBP)")
                    for pat in ("*.gif", "*.png", "*.jpg", "*.jpeg", "*.webp"):
                        f.add_pattern(pat)
                filters = Gio.ListStore.new(Gtk.FileFilter)
                filters.append(f)
                dlg.set_filters(filters)

                def on_done(d, res):
                    try:
                        gfile = d.open_finish(res)
                        if gfile and gfile.get_path():
                            entry.set_text(gfile.get_path())
                    except Exception:
                        pass

                dlg.open(win, None, on_done)

            btn_pick.connect("clicked", on_pick)
            row.append(entry)
            row.append(btn_pick)
            row.append(btn_clear)
            root.append(row)
            return entry

        s1 = Gtk.Label(label="Notificación normal")
        s1.add_css_class("sec-title")
        s1.set_xalign(0.0)
        root.append(s1)

        e_norm_media = make_picker_row("Imagen o GIF animado (normal):", cfg["normal_media"], False)
        e_norm_sound = make_picker_row("Sonido personalizado (MP3 / WAV / OGG):", cfg["normal_sound"], True)

        s2 = Gtk.Label(label="Evento especial / Trofeo Platino")
        s2.add_css_class("sec-title")
        s2.set_xalign(0.0)
        root.append(s2)

        e_spec_media = make_picker_row("Imagen o GIF animado (especial / Trofeo):", cfg["special_media"], False)
        e_spec_sound = make_picker_row("Sonido especial (ej. Trofeo Platino PS5 real .mp3/.wav):", cfg["special_sound"], True)

        lbl_tag = Gtk.Label(label="Texto de cabecera del evento especial:")
        lbl_tag.add_css_class("sub-lbl")
        lbl_tag.set_xalign(0.0)
        root.append(lbl_tag)
        e_tag = Gtk.Entry()
        e_tag.set_text(cfg["special_tag"])
        root.append(e_tag)

        lbl_kw = Gtk.Label(label="Palabras clave o apps que activan el evento especial (separadas por coma):")
        lbl_kw.add_css_class("sub-lbl")
        lbl_kw.set_xalign(0.0)
        root.append(lbl_kw)
        e_kw = Gtk.Entry()
        e_kw.set_text(cfg["special_keywords"])
        root.append(e_kw)

        def collect_and_save():
            new_cfg = {
                "normal_media": e_norm_media.get_text().strip(),
                "special_media": e_spec_media.get_text().strip(),
                "normal_sound": e_norm_sound.get_text().strip(),
                "special_sound": e_spec_sound.get_text().strip(),
                "mute_normal": False,
                "mute_special": False,
                "special_tag": e_tag.get_text().strip() or "TROFEO PLATINO",
                "special_keywords": e_kw.get_text().strip(),
            }
            save_config(new_cfg)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.set_halign(Gtk.Align.END)
        actions.set_margin_top(10)

        btn_test_norm = Gtk.Button(label="▶ Probar Normal")
        btn_test_norm.add_css_class("pick-btn")
        btn_test_norm.connect(
            "clicked",
            lambda _b: (
                collect_and_save(),
                subprocess.Popen(["notify-send", "-a", "Sistema", "Notificación de prueba", "Así se ve tu estilo normal"], start_new_session=True),
            ),
        )

        btn_test_spec = Gtk.Button(label="🏆 Probar Especial")
        btn_test_spec.add_css_class("pick-btn")
        btn_test_spec.connect(
            "clicked",
            lambda _b: (
                collect_and_save(),
                subprocess.Popen(["notify-send", "-a", "PlayStation 5", "Trofeo Platino Desbloqueado", "Con tu GIF y sonido personalizado"], start_new_session=True),
            ),
        )

        btn_save = Gtk.Button(label="Guardar")
        btn_save.add_css_class("crimson-btn")
        btn_save.connect("clicked", lambda _b: (collect_and_save(), win.close()))

        actions.append(btn_test_norm)
        actions.append(btn_test_spec)
        actions.append(btn_save)
        root.append(actions)

        win.set_child(root)
        win.present()


if __name__ == "__main__":
    NotifCustomizerApp().run(None)
