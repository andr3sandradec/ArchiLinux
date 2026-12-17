#!/usr/bin/env python3
"""PlayStation 5-inspired notification daemon supporting custom GIF/image emblems, custom MP3/WAV/OGG sounds, and custom special events."""

from ctypes import CDLL

try:
    CDLL("libgtk4-layer-shell.so")
except OSError:
    pass

import json
import math
import os
import shutil
import subprocess
import time
import cairo
import numpy as np
from PIL import Image, ImageSequence
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk
from gi.repository import Gtk4LayerShell as LayerShell

TARGET_CONNECTOR = "HDMI-A-2"
CONFIG_FILE = os.path.expanduser("~/.config/niri/scripts/ps5_notif_config.json")

CARD_W = 420
CARD_H = 86
CANVAS_W = 460
CANVAS_H = 116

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

DBUS_XML = """
<node>
  <interface name="org.freedesktop.Notifications">
    <method name="GetCapabilities">
      <arg type="as" name="capabilities" direction="out"/>
    </method>
    <method name="Notify">
      <arg type="s" name="app_name" direction="in"/>
      <arg type="u" name="replaces_id" direction="in"/>
      <arg type="s" name="app_icon" direction="in"/>
      <arg type="s" name="summary" direction="in"/>
      <arg type="s" name="body" direction="in"/>
      <arg type="as" name="actions" direction="in"/>
      <arg type="a{sv}" name="hints" direction="in"/>
      <arg type="i" name="expire_timeout" direction="in"/>
      <arg type="u" name="id" direction="out"/>
    </method>
    <method name="CloseNotification">
      <arg type="u" name="id" direction="in"/>
    </method>
    <method name="GetServerInformation">
      <arg type="s" name="name" direction="out"/>
      <arg type="s" name="vendor" direction="out"/>
      <arg type="s" name="version" direction="out"/>
      <arg type="s" name="spec_version" direction="out"/>
    </method>
    <signal name="NotificationClosed">
      <arg type="u" name="id"/>
      <arg type="u" name="reason"/>
    </signal>
  </interface>
</node>
"""

CSS = b"""
window, window.background {
    background-color: transparent;
    background-image: none;
    box-shadow: none;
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


def play_custom_sound(cfg: dict, special: bool):
    if special and cfg.get("mute_special"):
        return
    if not special and cfg.get("mute_normal"):
        return
    path = (cfg.get("special_sound") if special else cfg.get("normal_sound")) or ""
    path = os.path.expanduser(path.strip())
    if not path or not os.path.isfile(path):
        return
    if shutil.which("mpv"):
        subprocess.Popen(
            ["mpv", "--no-video", "--really-quiet", "--volume=85", path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    elif shutil.which("pw-play"):
        subprocess.Popen(
            ["pw-play", path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


def is_special_notification(cfg: dict, app_name: str, summary: str, body: str) -> bool:
    raw_kw = str(cfg.get("special_keywords") or "")
    kws = [k.strip().lower() for k in raw_kw.split(",") if k.strip()]
    blob = f"{app_name} {summary} {body}".lower()
    return any(k in blob for k in kws)


def load_media_frames(path: str, size: int = 50) -> list[tuple[cairo.ImageSurface, float]]:
    """Decode any static image (PNG/JPG/WEBP) or animated GIF into Cairo surfaces + frame durations."""
    path = os.path.expanduser((path or "").strip())
    if not path or not os.path.isfile(path):
        return []
    frames: list[tuple[cairo.ImageSurface, float]] = []
    try:
        img = Image.open(path)
        for frame in ImageSequence.Iterator(img):
            dur_ms = frame.info.get("duration", 80)
            dur_s = max(0.03, float(dur_ms) / 1000.0)
            rgba = frame.convert("RGBA")
            # Center-crop to square and resize cleanly
            w, h = rgba.size
            side = min(w, h)
            left = (w - side) // 2
            top = (h - side) // 2
            rgba = rgba.crop((left, top, left + side, top + side)).resize((size, size), Image.LANCZOS)

            arr = np.array(rgba, dtype=np.uint8)
            # Cairo ARGB32 on little-endian expects premultiplied BGRA bytes
            alpha = arr[:, :, 3:4].astype(np.float32) / 255.0
            bgra = np.empty_like(arr)
            bgra[:, :, 0] = (arr[:, :, 2] * alpha[:, :, 0]).astype(np.uint8)
            bgra[:, :, 1] = (arr[:, :, 1] * alpha[:, :, 0]).astype(np.uint8)
            bgra[:, :, 2] = (arr[:, :, 0] * alpha[:, :, 0]).astype(np.uint8)
            bgra[:, :, 3] = arr[:, :, 3]
            buf = bytearray(bgra.tobytes())
            surf = cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_ARGB32, size, size, size * 4)
            frames.append((surf, dur_s))
            if len(frames) >= 120:
                break
    except Exception:
        return []
    return frames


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


def draw_rounded_rect(cr, x, y, w, h, r):
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def draw_badge(cr, cx, cy, t, special: bool, frames: list):
    if special and t < 1.1:
        p = t / 1.1
        rad = 24.0 + p * 26.0
        alpha = max(0.0, (1.0 - p) ** 1.5) * 0.85
        cr.arc(cx, cy, rad, 0, 2 * math.pi)
        cr.set_source_rgba(0.92, 0.96, 1.0, alpha)
        cr.set_line_width(2.2 * (1.0 - p * 0.5))
        cr.stroke()

    if frames:
        # Pick current animated GIF frame
        if len(frames) == 1:
            surf = frames[0][0]
        else:
            total = sum(d for _, d in frames) or 1.0
            pos = t % total
            acc = 0.0
            surf = frames[0][0]
            for s, d in frames:
                acc += d
                if pos <= acc:
                    surf = s
                    break

        r = 25.0
        cr.save()
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.clip()
        cr.set_source_surface(surf, cx - r, cy - r)
        cr.paint()
        cr.restore()

        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.set_source_rgba(0.86, 0.08, 0.24, 0.95) if not special else cr.set_source_rgba(0.92, 0.96, 1.0, 0.95)
        cr.set_line_width(1.8)
        cr.stroke()
        return

    # Minimal clean crimson/platinum circle emblem if user hasn't picked a custom GIF/image yet
    r = 22.0
    cr.arc(cx, cy, r, 0, 2 * math.pi)
    cr.set_source_rgba(0.09, 0.09, 0.13, 1.0)
    cr.fill_preserve()
    cr.set_source_rgba(0.92, 0.96, 1.0, 0.95) if special else cr.set_source_rgba(0.86, 0.08, 0.24, 0.95)
    cr.set_line_width(1.8)
    cr.stroke()

    # Sleek minimal diamond/star pulse
    cr.save()
    cr.translate(cx, cy)
    sc = 1.0 + 0.1 * math.sin(t * 5.0)
    cr.scale(sc, sc)
    cr.move_to(0, -10)
    cr.line_to(7, 0)
    cr.line_to(0, 10)
    cr.line_to(-7, 0)
    cr.close_path()
    cr.set_source_rgba(0.92, 0.96, 1.0, 1.0) if special else cr.set_source_rgba(0.95, 0.16, 0.34, 1.0)
    cr.fill()
    cr.restore()


class PS5NotificationWindow:
    def __init__(self, app, notif_id: int, app_name: str, summary: str, body: str, special: bool, cfg: dict, duration: float, on_done):
        self.app = app
        self.notif_id = notif_id
        self.app_name = app_name or "Sistema"
        self.summary = summary or "Notificación"
        self.body = body or ""
        self.special = special
        self.cfg = cfg
        self.duration = max(3.2, duration)
        self.on_done = on_done
        self.start_time = time.monotonic()
        self.closing_at: float | None = None
        self.closed = False

        media_path = cfg.get("special_media") if special else cfg.get("normal_media")
        self.frames = load_media_frames(media_path or "", size=50)

        win = Gtk.Window(application=app)
        win.set_decorated(False)
        win.set_default_size(CANVAS_W, CANVAS_H)
        self.win = win

        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, f"ps5-notification-{notif_id}")
        LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(win, 0)
        mon = find_target_monitor()
        if mon is not None:
            LayerShell.set_monitor(win, mon)

        LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
        LayerShell.set_anchor(win, LayerShell.Edge.RIGHT, True)
        LayerShell.set_margin(win, LayerShell.Edge.TOP, 14)
        LayerShell.set_margin(win, LayerShell.Edge.RIGHT, 14)

        area = Gtk.DrawingArea()
        area.set_content_width(CANVAS_W)
        area.set_content_height(CANVAS_H)
        area.set_draw_func(self._draw)
        self.area = area

        click = Gtk.GestureClick.new()
        click.connect("pressed", lambda *_a: self.dismiss())
        area.add_controller(click)

        win.set_child(area)
        win.present()
        self.tick_id = GLib.timeout_add(16, self._tick)

    def dismiss(self):
        if self.closing_at is None:
            self.closing_at = time.monotonic()

    def _tick(self):
        if self.closed:
            return False
        now = time.monotonic()
        elapsed = now - self.start_time
        if self.closing_at is None and elapsed >= self.duration:
            self.closing_at = now
        if self.closing_at is not None and (now - self.closing_at) >= 0.30:
            self.closed = True
            try:
                self.win.close()
            except Exception:
                pass
            self.on_done(self.notif_id)
            return False
        self.area.queue_draw()
        return True

    def _draw(self, _area, cr, width, height):
        now = time.monotonic()
        t = now - self.start_time

        in_p = min(1.0, t / 0.32)
        ease_in = 1.0 - (1.0 - in_p) ** 3
        if self.closing_at is not None:
            out_p = min(1.0, (now - self.closing_at) / 0.28)
            ease_out = 1.0 - (out_p ** 2)
        else:
            ease_out = 1.0

        slide_x = (1.0 - ease_in) * 90.0 + (1.0 - ease_out) * 110.0
        alpha = ease_in * ease_out

        cr.save()
        cr.translate(slide_x, 0)

        x = (width - CARD_W) - 10
        y = 14.0
        w = float(CARD_W)
        h = float(CARD_H)
        r = h / 2.0

        # Shadow
        draw_rounded_rect(cr, x + 2, y + 6, w, h, r)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.55 * alpha)
        cr.fill()

        # Body
        draw_rounded_rect(cr, x, y, w, h, r)
        bg = cairo.LinearGradient(x, y, x + w, y + h)
        bg.add_color_stop_rgba(0.0, 0.05, 0.05, 0.08, 0.96 * alpha)
        bg.add_color_stop_rgba(0.55, 0.10, 0.04, 0.07, 0.96 * alpha)
        bg.add_color_stop_rgba(1.0, 0.04, 0.04, 0.06, 0.96 * alpha)
        cr.set_source(bg)
        cr.fill_preserve()

        cr.save()
        cr.clip()

        sheen_cycle = (t * 0.85) % 2.4 if self.special else min(2.4, t * 1.1)
        if sheen_cycle < 1.2:
            sx = x - 120 + (w + 240) * (sheen_cycle / 1.2)
            sheen = cairo.LinearGradient(sx - 60, y, sx + 60, y + h)
            sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.0)
            sheen.add_color_stop_rgba(0.5, 0.95, 0.97, 1.0, (0.24 if self.special else 0.12) * alpha)
            sheen.add_color_stop_rgba(1.0, 1.0, 1.0, 1.0, 0.0)
            cr.set_source(sheen)
            cr.rectangle(x, y, w, h)
            cr.fill()

        rem = max(0.0, 1.0 - (t / self.duration))
        cr.set_source_rgba(0.86, 0.08, 0.24, 0.92 * alpha)
        cr.rectangle(x + r * 0.6, y + h - 3.0, (w - r * 1.2) * rem, 3.0)
        cr.fill()
        cr.restore()

        draw_rounded_rect(cr, x, y, w, h, r)
        bgrad = cairo.LinearGradient(x, y, x + w, y)
        if self.special:
            bgrad.add_color_stop_rgba(0.0, 0.92, 0.96, 1.0, 0.95 * alpha)
            bgrad.add_color_stop_rgba(0.5, 0.86, 0.08, 0.24, 0.95 * alpha)
            bgrad.add_color_stop_rgba(1.0, 0.92, 0.96, 1.0, 0.85 * alpha)
        else:
            bgrad.add_color_stop_rgba(0.0, 0.86, 0.08, 0.24, 0.95 * alpha)
            bgrad.add_color_stop_rgba(1.0, 0.45, 0.05, 0.14, 0.75 * alpha)
        cr.set_source(bgrad)
        cr.set_line_width(1.8 if self.special else 1.4)
        cr.stroke()

        draw_badge(cr, x + 43.0, y + h / 2.0, t, self.special, self.frames)

        tx = x + 80.0
        max_tw = w - 102.0

        def draw_text(text: str, ty: float, size: float, bold: bool, rgba):
            cr.select_font_face("Noto Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(size)
            shown = text.replace("\n", " ").strip()
            while len(shown) > 3 and cr.text_extents(shown).width > max_tw:
                shown = shown[:-2] + "…"
            cr.set_source_rgba(rgba[0], rgba[1], rgba[2], rgba[3] * alpha)
            cr.move_to(tx, ty)
            cr.show_text(shown)

        spec_tag = (self.cfg.get("special_tag") or "TROFEO PLATINO").strip().upper()
        tag = f"{spec_tag}  •  {self.app_name.upper()}" if self.special else self.app_name.upper()
        tag_col = (0.88, 0.94, 1.0, 0.92) if self.special else (1.0, 0.25, 0.40, 0.95)
        draw_text(tag, y + 25.0, 10.0, True, tag_col)
        draw_text(self.summary, y + 48.0, 14.5, True, (1.0, 1.0, 1.0, 0.98))
        if self.body:
            draw_text(self.body, y + 67.0, 12.0, False, (0.76, 0.78, 0.84, 0.92))

        cr.restore()


class PS5NotificationDaemon(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="local.niri.PS5Notifications")
        self.next_id = 1
        self.active: dict[int, PS5NotificationWindow] = {}
        self.queue: list[tuple] = []

    def do_activate(self):
        self.hold()
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        Gio.bus_own_name(
            Gio.BusType.SESSION,
            "org.freedesktop.Notifications",
            Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | Gio.BusNameOwnerFlags.REPLACE,
            self.on_bus_acquired,
            None,
            None,
        )

    def on_bus_acquired(self, conn, _name):
        node = Gio.DBusNodeInfo.new_for_xml(DBUS_XML)
        conn.register_object(
            "/org/freedesktop/Notifications",
            node.interfaces[0],
            self.handle_method_call,
            None,
            None,
        )

    def handle_method_call(self, _conn, _sender, _path, _iface, method, params, invocation):
        if method == "GetCapabilities":
            invocation.return_value(GLib.Variant("(as)", (["body", "sound", "icon-static"],)))
            return
        if method == "GetServerInformation":
            invocation.return_value(GLib.Variant("(ssss)", ("PS5Notifications", "NiriCustom", "2.0", "1.2")))
            return
        if method == "CloseNotification":
            nid = params.unpack()[0]
            if nid in self.active:
                self.active[nid].dismiss()
            invocation.return_value(None)
            return
        if method == "Notify":
            app_name, replaces_id, _icon, summary, body, _actions, _hints, expire_timeout = params.unpack()
            nid = replaces_id if replaces_id > 0 else self.next_id
            if replaces_id == 0:
                self.next_id += 1
            cfg = load_config()
            dur = 5.5 if expire_timeout <= 0 else max(3.0, min(10.0, expire_timeout / 1000.0))
            special = is_special_notification(cfg, app_name, summary, body)
            if special:
                dur = max(dur, 6.0)
            self.enqueue(nid, app_name, summary, body, special, cfg, dur)
            invocation.return_value(GLib.Variant("(u)", (nid,)))

    def enqueue(self, nid, app_name, summary, body, special, cfg, dur):
        if self.active:
            self.queue.append((nid, app_name, summary, body, special, cfg, dur))
        else:
            self._show(nid, app_name, summary, body, special, cfg, dur)

    def _show(self, nid, app_name, summary, body, special, cfg, dur):
        play_custom_sound(cfg, special)
        self.active[nid] = PS5NotificationWindow(
            self, nid, app_name, summary, body, special, cfg, dur, self._on_closed
        )

    def _on_closed(self, nid):
        self.active.pop(nid, None)
        if self.queue:
            nxt = self.queue.pop(0)
            self._show(*nxt)


if __name__ == "__main__":
    PS5NotificationDaemon().run(None)
