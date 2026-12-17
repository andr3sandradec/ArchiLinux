#!/usr/bin/env python3
"""Smart Alt+F4 handler for Niri (Windows-style behavior):
- If an application window is focused -> closes that window immediately.
- If on the Desktop (no focused window or desktop surface active) -> opens a
  crimson-black Windows-style Shutdown / Restart / Suspend / Switch User dialog.
"""

import json
import os
import shutil
import subprocess
import sys

DESKTOP_FOCUS_FLAG = "/tmp/niri_desktop_focused"


def desktop_is_active() -> bool:
    try:
        with open(DESKTOP_FOCUS_FLAG, "r", encoding="utf-8") as f:
            return f.read().strip() == "1"
    except Exception:
        return False


def get_focused_window():
    try:
        out = subprocess.check_output(["niri", "msg", "--json", "focused-window"], text=True, timeout=1.5)
        return json.loads(out)
    except Exception:
        return None


# Fast path BEFORE importing GTK (~10ms) when closing a normal focused app window
if "--dialog" not in sys.argv:
    focused = get_focused_window()
    if focused is not None and not desktop_is_active():
        subprocess.run(["niri", "msg", "action", "close-window"], check=False)
        raise SystemExit(0)

# Otherwise, we are on the Desktop -> show the Windows-style Power / Session dialog!
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, Gio, GLib, Gtk

CSS = b"""
window.power-dlg {
    background-color: #0e0e14;
    color: #f4f4f8;
    border: 1px solid #dc143c;
    border-radius: 14px;
}
.dlg-banner {
    background-color: #15151f;
    border-bottom: 1px solid rgba(220, 20, 60, 0.35);
    padding: 18px 22px;
}
.dlg-brand {
    font-size: 22px;
    font-weight: 800;
    color: #ffffff;
}
.dlg-accent {
    color: #ff2e55;
    font-size: 12px;
    font-weight: 700;
}
.dlg-body {
    padding: 18px 22px 20px 22px;
}
.dlg-q {
    font-size: 14px;
    font-weight: 700;
    color: #ffffff;
}
.dlg-desc {
    font-size: 12px;
    color: #a6a6b6;
}
button.opt-row {
    background-color: #181822;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
    color: #ffffff;
    padding: 9px 14px;
    font-size: 13px;
    font-weight: 600;
}
button.opt-row:hover {
    background-color: rgba(220, 20, 60, 0.22);
    border-color: rgba(220, 20, 60, 0.65);
}
button.opt-row.selected {
    background-color: rgba(220, 20, 60, 0.32);
    border: 1.5px solid #dc143c;
    color: #ffffff;
}
button.btn-cancel {
    background-color: #23232e;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 8px;
    color: #ffffff;
    padding: 8px 18px;
    font-size: 13px;
    font-weight: 600;
}
button.btn-cancel:hover {
    background-color: #303040;
}
button.btn-ok {
    background-color: #dc143c;
    border: none;
    border-radius: 8px;
    color: #ffffff;
    padding: 8px 22px;
    font-size: 13px;
    font-weight: 700;
}
button.btn-ok:hover {
    background-color: #ff1e4d;
}
"""


class PowerDialogApp(Gtk.Application):
    def __init__(self):
        super().__init__(
            application_id="local.niri.AltF4PowerDialog",
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self.win: Gtk.Window | None = None
        self.selected_idx = 0
        self.opt_buttons: list[Gtk.Button] = []
        self.desc_lbl: Gtk.Label | None = None

        self.options = [
            (
                "⏻   Apagar",
                "Cierra todas las aplicaciones y apaga el equipo por completo.",
                ["systemctl", "poweroff"],
            ),
            (
                "↻   Reiniciar",
                "Cierra todas las aplicaciones y vuelve a iniciar CachyOS.",
                ["systemctl", "reboot"],
            ),
            (
                "🌙   Suspender",
                "El equipo entra en bajo consumo y mantiene tus aplicaciones abiertas.",
                ["systemctl", "suspend"],
            ),
            (
                "🔒   Bloquear pantalla",
                "Bloquea tu sesión actual inmediatamente.",
                ["noctalia", "msg", "session", "lock"],
            ),
            (
                "👥   Cambiar de usuario / Cerrar sesión",
                "Cierra tu sesión de Niri y vuelve a la pantalla de inicio de sesión.",
                ["niri", "msg", "action", "quit", "--skip-confirmation"],
            ),
        ]
        if shutil.which("eac-setup"):
            self.options.insert(
                2,
                (
                    "🎮   Reiniciar en modo Easy Anti-Cheat (Fortnite)",
                    "Reinicia el equipo directamente en el kernel firmado CachyOS EAC.",
                    ["alacritty", "-e", "bash", "-c", "sudo eac-setup boot"],
                ),
            )

    def select_index(self, idx: int):
        idx = idx % len(self.options)
        self.selected_idx = idx
        for i, b in enumerate(self.opt_buttons):
            if i == idx:
                b.add_css_class("selected")
            else:
                b.remove_css_class("selected")
        if self.desc_lbl is not None:
            self.desc_lbl.set_text(self.options[idx][1])

    def execute_selected(self):
        cmd = self.options[self.selected_idx][2]
        if self.win is not None:
            self.win.close()
        subprocess.Popen(cmd, start_new_session=True)

    def do_activate(self):
        if self.win is not None:
            self.win.present()
            return

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        win = Gtk.Window(application=self)
        win.set_title("Cerrar CachyOS")
        win.set_default_size(440, -1)
        win.set_resizable(False)
        win.add_css_class("power-dlg")
        self.win = win

        key_ctrl = Gtk.EventControllerKey.new()

        def on_key(_c, keyval, _kc, _st):
            if keyval == Gdk.KEY_Escape:
                win.close()
                return True
            if keyval in (Gdk.KEY_Down, Gdk.KEY_Tab):
                self.select_index(self.selected_idx + 1)
                return True
            if keyval in (Gdk.KEY_Up, Gdk.KEY_ISO_Left_Tab):
                self.select_index(self.selected_idx - 1)
                return True
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                self.execute_selected()
                return True
            return False

        key_ctrl.connect("key-pressed", on_key)
        win.add_controller(key_ctrl)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Header banner (Windows-style)
        banner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        banner.add_css_class("dlg-banner")
        b_title = Gtk.Label(label="⏻   CachyOS · Niri")
        b_title.add_css_class("dlg-brand")
        b_title.set_xalign(0.0)
        b_sub = Gtk.Label(label="andresa@Chester  ·  Menú rápido de energía (Alt + F4)")
        b_sub.add_css_class("dlg-accent")
        b_sub.set_xalign(0.0)
        banner.append(b_title)
        banner.append(b_sub)
        root.append(banner)

        # Body
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("dlg-body")

        q = Gtk.Label(label="¿Qué deseas que haga el equipo?")
        q.add_css_class("dlg-q")
        q.set_xalign(0.0)
        body.append(q)

        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.opt_buttons.clear()
        for idx, (label, _desc, _cmd) in enumerate(self.options):
            btn = Gtk.Button(label=label)
            btn.add_css_class("opt-row")
            btn.set_halign(Gtk.Align.FILL)
            ch = btn.get_child()
            if isinstance(ch, Gtk.Label):
                ch.set_xalign(0.0)

            def on_opt_click(_b, i=idx):
                if self.selected_idx == i:
                    self.execute_selected()
                else:
                    self.select_index(i)

            btn.connect("clicked", on_opt_click)
            list_box.append(btn)
            self.opt_buttons.append(btn)
        body.append(list_box)

        desc = Gtk.Label(label="")
        desc.add_css_class("dlg-desc")
        desc.set_xalign(0.0)
        desc.set_wrap(True)
        desc.set_margin_top(4)
        self.desc_lbl = desc
        body.append(desc)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_row.set_halign(Gtk.Align.END)
        btn_row.set_margin_top(8)

        b_cancel = Gtk.Button(label="Cancelar")
        b_cancel.add_css_class("btn-cancel")
        b_cancel.connect("clicked", lambda _b: win.close())

        b_ok = Gtk.Button(label="Aceptar")
        b_ok.add_css_class("btn-ok")
        b_ok.connect("clicked", lambda _b: self.execute_selected())

        btn_row.append(b_cancel)
        btn_row.append(b_ok)
        body.append(btn_row)

        root.append(body)
        self.select_index(0)

        win.set_child(root)
        win.present()


if __name__ == "__main__":
    PowerDialogApp().run(None)
