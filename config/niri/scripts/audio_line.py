#!/usr/bin/env python3
"""Reactive crimson-red audio line sitting right above the bottom taskbar (GTK4 + gtk4-layer-shell).

- 100% click-through (empty input region) so it never blocks clicks
- Always draws a sleek 2px glowing crimson (#dc143c) edge above the 48px taskbar
- Pulses/waves smoothly at 60 FPS in crimson/golosa red when music, videos, or games play
"""

from ctypes import CDLL

try:
    CDLL("libgtk4-layer-shell.so")
except OSError:
    pass

import math
import subprocess
import threading
import time
import cairo
import numpy as np
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")

from gi.repository import Gdk, GLib, Gtk
from gi.repository import Gtk4LayerShell as LayerShell

OVERLAY_H = 18
NUM_BANDS = 48
RATE = 44100
CHUNK = 1024  # ~23ms per chunk

CSS = b"""
window, window.background {
    background-color: transparent;
    background-image: none;
    box-shadow: none;
}
"""


class AudioAnalyzer:
    def __init__(self):
        self.lock = threading.Lock()
        self.bands = np.zeros(NUM_BANDS, dtype=np.float32)
        self.smooth = np.zeros(NUM_BANDS, dtype=np.float32)
        self.energy = 0.0
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        hann = np.hanning(CHUNK).astype(np.float32)
        freqs = np.fft.rfftfreq(CHUNK, 1.0 / RATE)
        # Logarithmic frequency bins from 35 Hz to 14 kHz for balanced music look
        edges = np.geomspace(35.0, 14000.0, NUM_BANDS + 1)
        bin_ranges = []
        for i in range(NUM_BANDS):
            lo = int(np.searchsorted(freqs, edges[i]))
            hi = max(lo + 1, int(np.searchsorted(freqs, edges[i + 1])))
            bin_ranges.append((lo, min(hi, len(freqs))))

        while self.running:
            proc = None
            try:
                proc = subprocess.Popen(
                    [
                        "parec",
                        "--format=float32le",
                        f"--rate={RATE}",
                        "--channels=1",
                        "--latency-msec=20",
                        "--device=@DEFAULT_MONITOR@",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
                assert proc.stdout is not None
                nbytes = CHUNK * 4
                while self.running:
                    raw = proc.stdout.read(nbytes)
                    if not raw or len(raw) < nbytes:
                        break
                    samples = np.frombuffer(raw, dtype=np.float32)
                    rms = float(np.sqrt(np.mean(samples * samples)))
                    spec = np.abs(np.fft.rfft(samples * hann)) / (CHUNK * 0.25)

                    vals = np.zeros(NUM_BANDS, dtype=np.float32)
                    for i, (lo, hi) in enumerate(bin_ranges):
                        v = float(np.mean(spec[lo:hi])) if hi > lo else 0.0
                        # Slight boost for mids/highs and logarithmic compression
                        boost = 1.0 + (i / NUM_BANDS) * 1.4
                        vals[i] = min(1.0, math.log1p(v * 22.0 * boost) / 2.2)

                    with self.lock:
                        self.bands = vals
                        self.energy = min(1.0, rms * 8.0)
            except Exception:
                time.sleep(1.0)
            finally:
                if proc is not None:
                    try:
                        proc.terminate()
                    except Exception:
                        pass
            time.sleep(0.5)

    def get_smoothed(self):
        with self.lock:
            target = self.bands.copy()
            energy = self.energy
        # Fast attack, smooth decay
        alpha_up = 0.55
        alpha_down = 0.18
        for i in range(NUM_BANDS):
            a = alpha_up if target[i] > self.smooth[i] else alpha_down
            self.smooth[i] = self.smooth[i] * (1.0 - a) + target[i] * a
        return self.smooth.copy(), energy


class ReactiveAudioLineApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="local.niri.ReactiveAudioLine")
        self.analyzer = AudioAnalyzer()
        self.areas: list[Gtk.DrawingArea] = []
        self.windows: list[Gtk.Window] = []

    def do_activate(self):
        if self.windows:
            return

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        display = Gdk.Display.get_default()
        monitors = display.get_monitors() if display else None
        count = monitors.get_n_items() if monitors else 0

        if count == 0:
            self._create_bar_window(None)
        else:
            for i in range(count):
                mon = monitors.get_item(i)
                self._create_bar_window(mon)

        GLib.timeout_add(16, self._tick)

    def _create_bar_window(self, monitor):
        win = Gtk.Window(application=self)
        win.set_decorated(False)
        win.set_default_size(1920, OVERLAY_H)

        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "niri-crimson-audio-line")
        LayerShell.set_layer(win, LayerShell.Layer.TOP)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(win, 0)
        if monitor is not None:
            LayerShell.set_monitor(win, monitor)

        LayerShell.set_anchor(win, LayerShell.Edge.BOTTOM, True)
        LayerShell.set_anchor(win, LayerShell.Edge.LEFT, True)
        LayerShell.set_anchor(win, LayerShell.Edge.RIGHT, True)
        # exclusive_zone = 0 already sits flush right on top of the taskbar's reserved space!
        LayerShell.set_margin(win, LayerShell.Edge.BOTTOM, 0)

        area = Gtk.DrawingArea()
        area.set_content_height(OVERLAY_H)
        area.set_hexpand(True)
        area.set_draw_func(self._draw)
        win.set_child(area)

        def make_click_through(_w):
            surf = win.get_surface()
            if surf is not None:
                surf.set_input_region(cairo.Region())

        win.connect("map", make_click_through)
        win.present()
        make_click_through(win)

        self.windows.append(win)
        self.areas.append(area)

    def _tick(self):
        self._frame_bands, self._frame_energy = self.analyzer.get_smoothed()
        for area in self.areas:
            area.queue_draw()
        return True

    def _draw(self, _area, cr, width, height):
        bands = getattr(self, "_frame_bands", None)
        energy = getattr(self, "_frame_energy", 0.0)
        if bands is None:
            bands = np.zeros(NUM_BANDS, dtype=np.float32)

        # Build symmetric profile mirrored from center outward (bass in center, highs toward edges)
        n = NUM_BANDS
        sym = np.concatenate([bands[::-1], bands])
        total = len(sym)
        base_y = float(height)

        # Soft crimson glow underneath the reactive wave
        glow_pat = cairo.LinearGradient(0, 0, 0, base_y)
        glow_alpha = 0.20 + 0.35 * min(1.0, energy)
        glow_pat.add_color_stop_rgba(0.0, 1.0, 0.12, 0.30, 0.0)
        glow_pat.add_color_stop_rgba(0.55, 0.86, 0.08, 0.24, glow_alpha * 0.55)
        glow_pat.add_color_stop_rgba(1.0, 0.86, 0.08, 0.24, glow_alpha)

        step = width / max(1, total - 1)
        pts = []
        for i in range(total):
            amp = float(sym[i])
            # Flush 2px crimson edge right on top of the taskbar, rising smoothly up to height - 2px
            y = base_y - (2.0 + amp * (height - 3.5))
            pts.append((i * step, y))

        # Filled smooth wave area
        cr.new_path()
        cr.move_to(0, base_y)
        cr.line_to(pts[0][0], pts[0][1])
        for i in range(len(pts) - 1):
            mx = (pts[i][0] + pts[i + 1][0]) * 0.5
            my = (pts[i][1] + pts[i + 1][1]) * 0.5
            cr.curve_to(pts[i][0], pts[i][1], pts[i][0], pts[i][1], mx, my)
        cr.line_to(pts[-1][0], pts[-1][1])
        cr.line_to(width, base_y)
        cr.close_path()
        cr.set_source(glow_pat)
        cr.fill()

        # Crisp glowing crimson top stroke
        line_pat = cairo.LinearGradient(0, 0, width, 0)
        line_pat.add_color_stop_rgba(0.0, 0.65, 0.03, 0.16, 0.92)
        line_pat.add_color_stop_rgba(0.25, 0.86, 0.08, 0.24, 1.0)
        line_pat.add_color_stop_rgba(0.5, 1.0, 0.14, 0.34, 1.0)
        line_pat.add_color_stop_rgba(0.75, 0.86, 0.08, 0.24, 1.0)
        line_pat.add_color_stop_rgba(1.0, 0.65, 0.03, 0.16, 0.92)

        cr.new_path()
        cr.move_to(pts[0][0], pts[0][1])
        for i in range(len(pts) - 1):
            mx = (pts[i][0] + pts[i + 1][0]) * 0.5
            my = (pts[i][1] + pts[i + 1][1]) * 0.5
            cr.curve_to(pts[i][0], pts[i][1], pts[i][0], pts[i][1], mx, my)
        cr.line_to(pts[-1][0], pts[-1][1])
        cr.set_source(line_pat)
        cr.set_line_width(2.2)
        cr.stroke()


if __name__ == "__main__":
    ReactiveAudioLineApp().run(None)
