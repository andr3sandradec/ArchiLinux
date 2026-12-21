#!/usr/bin/env python3
"""Ultra-fast Windows 11-inspired System Settings app for CachyOS + Niri (GTK4).

Zero-lag architecture:
- Supports `--daemon` preloading at login (stays warm & hidden; opens in ~15ms via Unix socket!)
- Fetches ALL live tab data (Network, IP, Bluetooth, Audio, Time, Git) in parallel on background threads
- NEVER runs subprocesses on the GTK main thread -> clicking tabs rapidly NEVER freezes!
- Smooth Cairo-drawn spinning crimson gear shown if cold-started before preload completes
"""

import os
import socket
import sys

SOCK_PATH = "/tmp/niri_settings.sock"


def try_wake_daemon(msg: str) -> bool:
    if not os.path.exists(SOCK_PATH):
        return False
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(0.35)
        s.connect(SOCK_PATH)
        s.sendall(msg.encode("utf-8"))
        s.close()
        return True
    except Exception:
        try:
            os.remove(SOCK_PATH)
        except OSError:
            pass
        return False


if "--daemon" in sys.argv:
    if try_wake_daemon("noop"):
        raise SystemExit(0)
else:
    target_page = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "home"
    if try_wake_daemon(f"show:{target_page}"):
        raise SystemExit(0)

from concurrent.futures import ThreadPoolExecutor
import getpass
import math
import shutil
import subprocess
import threading
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, Gio, GLib, Gtk

SCRIPTS_DIR = os.path.expanduser("~/.config/niri/scripts")
DISPLAY_KDL = os.path.expanduser("~/.config/niri/cfg/display.kdl")
KEYBINDS_KDL = os.path.expanduser("~/.config/niri/cfg/keybinds.kdl")
SYNC_GITHUB = os.path.join(SCRIPTS_DIR, "sync_github.sh")
GITHUB_HUB = os.path.join(SCRIPTS_DIR, "github_hub.py")
REPO_DIR = os.path.expanduser("~/ArchiLinux")
REPO_URL = "https://github.com/andr3sandradec/ArchiLinux.git"

CSS = b"""
window.win-settings {
    background-color: #202020;
    color: #ffffff;
}
.splash-box {
    background-color: #202020;
}
.splash-title {
    font-size: 20px;
    font-weight: 600;
    color: #ffffff;
}
.splash-sub {
    font-size: 12px;
    color: #b4b4b4;
}
.topbar {
    background-color: #202020;
    border-bottom: 1px solid rgba(255, 255, 255, 0.06);
    padding: 10px 18px;
}
.app-title {
    font-size: 14px;
    font-weight: 600;
    color: #ffffff;
}
entry.search-box {
    background-color: #2b2b2b;
    color: #ffffff;
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-bottom: 2px solid #60cdff;
    border-radius: 6px;
    padding: 6px 14px;
    font-size: 13px;
    min-width: 340px;
}
entry.search-box:focus {
    background-color: #1f1f1f;
    border-color: rgba(96, 205, 255, 0.45);
    border-bottom: 2px solid #60cdff;
}
.sidebar {
    background-color: #202020;
    border-right: 1px solid rgba(255, 255, 255, 0.06);
    padding: 14px 10px;
}
.profile-box {
    padding: 8px 10px 16px 10px;
}
.avatar-circle {
    background-color: #0067c0;
    color: #ffffff;
    border-radius: 999px;
    min-width: 44px;
    min-height: 44px;
    font-size: 17px;
    font-weight: 700;
}
.profile-name {
    font-size: 14px;
    font-weight: 600;
    color: #ffffff;
}
.profile-sub {
    font-size: 11px;
    color: #b4b4b4;
}
button.nav-btn {
    background: transparent;
    border: none;
    border-radius: 6px;
    color: #f3f3f3;
    padding: 9px 12px;
    font-size: 13px;
    font-weight: 400;
}
button.nav-btn:hover {
    background-color: rgba(255, 255, 255, 0.06);
}
button.nav-btn.active {
    background-color: rgba(255, 255, 255, 0.08);
    border-left: 3px solid #60cdff;
    color: #ffffff;
    font-weight: 600;
}
.content-area {
    padding: 26px 34px;
}
.page-title {
    font-size: 28px;
    font-weight: 600;
    color: #ffffff;
    margin-bottom: 14px;
}
.section-title {
    font-size: 15px;
    font-weight: 600;
    color: #ffffff;
}
.muted {
    font-size: 12px;
    color: #b4b4b4;
}
.accent-text {
    font-size: 12px;
    font-weight: 600;
    color: #60cdff;
}
.card {
    background-color: #2b2b2b;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 8px;
    padding: 16px 18px;
}
.card-hero {
    background-color: #272727;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
    padding: 16px 20px;
}
.pc-thumb {
    background-color: #0d1b2a;
    border: 2px solid #60cdff;
    border-radius: 6px;
    min-width: 112px;
    min-height: 68px;
    color: #60cdff;
    font-size: 12px;
    font-weight: 700;
}
button.row-card {
    background-color: #2b2b2b;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 6px;
    padding: 12px 16px;
    color: #ffffff;
}
button.row-card:hover {
    background-color: #323232;
    border-color: rgba(255, 255, 255, 0.12);
}
button.action-btn {
    background-color: #323232;
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 5px;
    color: #ffffff;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 500;
}
button.action-btn:hover {
    background-color: #3d3d3d;
    border-color: rgba(96, 205, 255, 0.45);
}
button.primary-btn {
    background-color: #60cdff;
    border: none;
    border-radius: 5px;
    color: #000000;
    padding: 8px 16px;
    font-size: 13px;
    font-weight: 600;
}
button.primary-btn:hover {
    background-color: #4cc2ff;
}
progressbar trough {
    background-color: rgba(255, 255, 255, 0.10);
    border-radius: 4px;
    min-height: 6px;
}
progressbar progress {
    background-color: #60cdff;
    border-radius: 4px;
    min-height: 6px;
}
switch:checked {
    background-color: #60cdff;
}
scale trough highlight {
    background-color: #60cdff;
}
"""


def run_cmd(cmd: list[str], timeout: float = 1.6) -> str:
    try:
        return subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=timeout).strip()
    except Exception:
        return ""


def spawn(cmd: list[str]):
    try:
        subprocess.Popen(cmd, start_new_session=True)
    except Exception:
        pass


def spawn_terminal(shell_cmd: str):
    spawn(["alacritty", "-e", "bash", "-c", f'{shell_cmd}; echo ""; printf "Presiona Enter para cerrar..."; read _'])


def get_disk_usage(path: str) -> tuple[float, float, float]:
    try:
        st = shutil.disk_usage(path)
        return st.used / (1024 ** 3), st.total / (1024 ** 3), st.free / (1024 ** 3)
    except Exception:
        return 0.0, 0.0, 0.0


def fetch_all_live_data() -> dict:
    """Fetch every tab's live system data IN PARALLEL on background threads."""
    def f_net():
        out = run_cmd(["nmcli", "-t", "-f", "NAME,TYPE,DEVICE,STATE", "con", "show", "--active"])
        for line in out.splitlines():
            parts = line.split(":")
            if len(parts) >= 4 and parts[1] != "loopback":
                return parts[0], f"Conectada ({parts[2]})"
        return "Sin conexión", "Desconectada"

    def f_ip():
        return run_cmd(["bash", "-c", "ip -4 -o addr show scope global | awk '{print $4}' | head -n 1"]) or "Sin IP"

    def f_bt():
        powered = "Powered: yes" in run_cmd(["bluetoothctl", "show"])
        out = run_cmd(["bluetoothctl", "devices", "Paired"])
        conn = run_cmd(["bluetoothctl", "devices", "Connected"])
        devs = []
        for line in out.splitlines():
            if line.startswith("Device "):
                parts = line.split(" ", 2)
                if len(parts) == 3:
                    devs.append((parts[1], parts[2], parts[1] in conn))
        return powered, devs

    def f_vol():
        out = run_cmd(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
        muted = "[MUTED]" in out
        vol = 50
        for tok in out.split():
            try:
                vol = int(round(float(tok) * 100))
                break
            except ValueError:
                pass
        return max(0, min(150, vol)), muted

    def f_time():
        return run_cmd(["timedatectl"]) or "Locale: es_CO.UTF-8"

    def f_git():
        return run_cmd(["git", "-C", REPO_DIR, "log", "-1", "--format=%h · %ci · %s"]) or "Repositorio listo"

    with ThreadPoolExecutor(max_workers=6) as ex:
        fut_net = ex.submit(f_net)
        fut_ip = ex.submit(f_ip)
        fut_bt = ex.submit(f_bt)
        fut_vol = ex.submit(f_vol)
        fut_time = ex.submit(f_time)
        fut_git = ex.submit(f_git)

        net_name, net_state = fut_net.result()
        bt_on, bt_devs = fut_bt.result()
        vol_val, vol_muted = fut_vol.result()

        return {
            "net_name": net_name,
            "net_state": net_state,
            "ip_addr": fut_ip.result(),
            "bt_on": bt_on,
            "bt_devs": bt_devs,
            "vol_val": vol_val,
            "vol_muted": vol_muted,
            "time_info": fut_time.result(),
            "git_commit": fut_git.result(),
            "disks": [
                ("SO (CachyOS)", get_disk_usage("/")),
                ("Disco Local D (240 GB)", get_disk_usage("/mnt/Crucial240")),
            ],
        }


def get_fast_identity() -> dict:
    user = getpass.getuser()
    host = socket.gethostname()
    cpu = "AMD Ryzen"
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("model name"):
                    cpu = line.split(":", 1)[1].strip()
                    break
    except Exception:
        pass
    mem_gb = "16 GB"
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    mem_gb = f"{int(line.split()[1]) / (1024 * 1024):.1f} GB"
                    break
    except Exception:
        pass
    board = "B450 AORUS M"
    try:
        with open("/sys/devices/virtual/dmi/id/board_name", "r", encoding="utf-8") as f:
            board = f.read().strip() or board
    except Exception:
        pass
    return {
        "user": user,
        "host": host,
        "kernel": os.uname().release,
        "cpu": cpu,
        "gpu": "NVIDIA GeForce RTX 3050",
        "mem": mem_gb,
        "board": board,
    }


def make_row_button(icon: str, title: str, subtitle: str, callback) -> Gtk.Button:
    btn = Gtk.Button()
    btn.add_css_class("row-card")
    h = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    h.set_hexpand(True)

    ic = Gtk.Label(label=icon)
    ic.set_size_request(26, -1)
    h.append(ic)

    vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    vb.set_hexpand(True)
    t = Gtk.Label(label=title)
    t.set_xalign(0.0)
    t.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
    vb.append(t)
    if subtitle:
        s = Gtk.Label(label=subtitle)
        s.add_css_class("muted")
        s.set_xalign(0.0)
        s.set_wrap(True)
        vb.append(s)
    h.append(vb)

    arr = Gtk.Label(label="›")
    arr.add_css_class("muted")
    h.append(arr)

    btn.set_child(h)
    btn.connect("clicked", lambda _b: callback())
    return btn


class SpinningGearWidget(Gtk.DrawingArea):
    """Crisp Cairo-drawn crimson mechanical gear that spins smoothly while loading."""

    def __init__(self, size: int = 86):
        super().__init__()
        self.set_size_request(size, size)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.angle = 0.0
        self._running = True
        self.set_draw_func(self._draw)
        self._timer_id = GLib.timeout_add(16, self._tick)

    def stop(self):
        self._running = False
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _tick(self):
        if not self._running:
            return False
        self.angle = (self.angle + 0.06) % math.tau
        self.queue_draw()
        return True

    def _draw(self, _area, cr, w, h):
        cx, cy = w / 2.0, h / 2.0
        outer_r = min(w, h) * 0.44
        inner_r = outer_r * 0.76
        hole_r = outer_r * 0.34
        teeth = 8

        cr.arc(cx, cy, outer_r * 1.05, 0, math.tau)
        cr.set_source_rgba(0.38, 0.80, 1.0, 0.16)
        cr.fill()

        cr.save()
        cr.translate(cx, cy)
        cr.rotate(self.angle)

        step = math.tau / teeth
        cr.new_path()
        for i in range(teeth):
            a0 = i * step
            a1 = a0 + step * 0.22
            a2 = a0 + step * 0.32
            a3 = a0 + step * 0.68
            a4 = a0 + step * 0.78
            pts = [
                (math.cos(a0) * inner_r, math.sin(a0) * inner_r),
                (math.cos(a1) * inner_r, math.sin(a1) * inner_r),
                (math.cos(a2) * outer_r, math.sin(a2) * outer_r),
                (math.cos(a3) * outer_r, math.sin(a3) * outer_r),
                (math.cos(a4) * inner_r, math.sin(a4) * inner_r),
            ]
            for j, (px, py) in enumerate(pts):
                if i == 0 and j == 0:
                    cr.move_to(px, py)
                else:
                    cr.line_to(px, py)
        cr.close_path()

        cr.new_sub_path()
        cr.arc(0, 0, hole_r, 0, math.tau)
        cr.set_fill_rule(1)
        cr.set_source_rgba(0.38, 0.80, 1.0, 0.96)
        cr.fill_preserve()
        cr.set_source_rgba(0.60, 0.92, 1.0, 0.9)
        cr.set_line_width(1.6)
        cr.stroke()
        cr.restore()


class SettingsApp(Gtk.Application):
    def __init__(self, initial_page: str = "home", start_hidden: bool = False):
        super().__init__(
            application_id="local.niri.WinSettingsDaemon",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.initial_page = initial_page
        self.start_hidden = start_hidden
        self.sys = get_fast_identity()
        self.live = {
            "net_name": "Red local",
            "net_state": "Conectada",
            "ip_addr": "...",
            "bt_on": False,
            "bt_devs": [],
            "vol_val": 60,
            "vol_muted": False,
            "time_info": "Locale: es_CO.UTF-8",
            "git_commit": "Repositorio listo",
            "disks": [
                ("SO (CachyOS)", get_disk_usage("/")),
                ("Disco Local D (240 GB)", get_disk_usage("/mnt/Crucial240")),
            ],
        }
        self.nav_buttons: dict[str, Gtk.Button] = {}
        self.builders: dict[str, callable] = {}
        self.built_pages: set[str] = set()
        self.stack: Gtk.Stack | None = None
        self.outer_stack: Gtk.Stack | None = None
        self.gear: SpinningGearWidget | None = None
        self.search_items: list[tuple[str, str, str]] = []
        self.win: Gtk.Window | None = None
        self.ready = False
        self.srv_sock = None

    def ensure_page_built(self, page_id: str):
        if page_id in self.built_pages or self.stack is None:
            return
        builder = self.builders.get(page_id)
        if builder is None:
            return
        self.built_pages.add(page_id)
        self.stack.add_named(builder(), page_id)

    def switch_page(self, page_id: str):
        if self.stack is None:
            return
        self.ensure_page_built(page_id)
        self.stack.set_visible_child_name(page_id)
        for pid, btn in self.nav_buttons.items():
            if pid == page_id:
                btn.add_css_class("active")
            else:
                btn.remove_css_class("active")

    def make_scroll_page(self, title: str) -> tuple[Gtk.ScrolledWindow, Gtk.Box]:
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.set_hexpand(True)
        sc.set_vexpand(True)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.add_css_class("content-area")
        box.set_hexpand(True)

        lbl = Gtk.Label(label=title)
        lbl.add_css_class("page-title")
        lbl.set_xalign(0.0)
        box.append(lbl)

        sc.set_child(box)
        return sc, box

    def build_home_page(self):
        sc, box = self.make_scroll_page("Inicio")

        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        hero.add_css_class("card-hero")
        hero.set_hexpand(True)

        thumb = Gtk.Label(label="CachyOS\nNiri")
        thumb.add_css_class("pc-thumb")
        thumb.set_justify(Gtk.Justification.CENTER)
        hero.append(thumb)

        pc_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        pc_info.set_hexpand(True)
        pc_info.set_valign(Gtk.Align.CENTER)
        l_host = Gtk.Label(label=self.sys["host"])
        l_host.set_markup(f"<span size='large' weight='bold'>{GLib.markup_escape_text(self.sys['host'])}</span>")
        l_host.set_xalign(0.0)
        l_board = Gtk.Label(label=f"{self.sys['board']}  ·  {self.sys['mem']} RAM")
        l_board.add_css_class("muted")
        l_board.set_xalign(0.0)
        l_gpu = Gtk.Label(label="NVIDIA RTX 3050 · LG 24\" + Samsung 22\"")
        l_gpu.add_css_class("accent-text")
        l_gpu.set_xalign(0.0)
        pc_info.append(l_host)
        pc_info.append(l_board)
        pc_info.append(l_gpu)
        hero.append(pc_info)

        net_btn = Gtk.Button()
        net_btn.add_css_class("action-btn")
        net_btn.set_valign(Gtk.Align.CENTER)
        net_btn.set_label(f"🌐  {self.live['net_name']}\n{self.live['net_state']}")
        net_btn.connect("clicked", lambda _b: self.switch_page("network"))
        hero.append(net_btn)

        gh_top = Gtk.Button()
        gh_top.add_css_class("primary-btn")
        gh_top.set_valign(Gtk.Align.CENTER)
        gh_top.set_label("🐙  GitHub Hub\nRepos & Cuentas")
        gh_top.connect("clicked", lambda _b: spawn(["python3", GITHUB_HUB]))
        hero.append(gh_top)
        box.append(hero)

        cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        cols.set_homogeneous(True)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        rec_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        rec_card.add_css_class("card")
        rt = Gtk.Label(label="Configuración recomendada")
        rt.add_css_class("section-title")
        rt.set_xalign(0.0)
        rs = Gtk.Label(label="Accesos recientes y más usados en tu PC")
        rs.add_css_class("muted")
        rs.set_xalign(0.0)
        rec_card.append(rt)
        rec_card.append(rs)
        rec_card.append(make_row_button("📦", "Aplicaciones instaladas", "Gestionar apps y añadir accesos al escritorio", lambda: self.switch_page("apps")))
        rec_card.append(make_row_button("🔊", "Sonido y micrófono", "Volumen, salida de audio y monitoreo del micro", lambda: self.switch_page("system")))
        rec_card.append(make_row_button("🎨", "Personalización y fondos", "Wallpaper Engine, letras, notificaciones PS5", lambda: self.switch_page("personalize")))
        left.append(rec_card)

        sto_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        sto_card.add_css_class("card")
        st_lbl = Gtk.Label(label="Almacenamiento del equipo")
        st_lbl.add_css_class("section-title")
        st_lbl.set_xalign(0.0)
        sto_card.append(st_lbl)
        for label, (used, total, free) in self.live["disks"]:
            if total > 0:
                row_l = Gtk.Label(label=f"{label}:  {used:.1f} GB usados de {total:.1f} GB  ({free:.1f} GB libres)")
                row_l.add_css_class("muted")
                row_l.set_xalign(0.0)
                pb = Gtk.ProgressBar()
                pb.set_fraction(min(1.0, used / total))
                sto_card.append(row_l)
                sto_card.append(pb)
        left.append(sto_card)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        gh_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        gh_card.add_css_class("card")
        gt = Gtk.Label(label="🐙  Centro GitHub Local (Multicuenta)")
        gt.add_css_class("section-title")
        gt.set_xalign(0.0)
        gs = Gtk.Label(
            label="Administra tus cuentas de GitHub, crea repositorios, sube cualquier carpeta cuando quieras e invita automáticamente a Mantra34 como colaborador."
        )
        gs.add_css_class("muted")
        gs.set_wrap(True)
        gs.set_xalign(0.0)
        g_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hub_btn = Gtk.Button(label="🐙  Abrir GitHub Hub")
        hub_btn.add_css_class("primary-btn")
        hub_btn.connect("clicked", lambda _b: spawn(["python3", GITHUB_HUB]))
        sync_btn = Gtk.Button(label="⬆️  Respaldar ArchiLinux")
        sync_btn.add_css_class("action-btn")
        sync_btn.connect("clicked", lambda _b: spawn_terminal(f'"{SYNC_GITHUB}"'))
        g_btn_row.append(hub_btn)
        g_btn_row.append(sync_btn)
        gh_card.append(gt)
        gh_card.append(gs)
        gh_card.append(g_btn_row)
        right.append(gh_card)

        bt_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        bt_card.add_css_class("card")
        bt_t = Gtk.Label(label="Dispositivos Bluetooth")
        bt_t.add_css_class("section-title")
        bt_t.set_xalign(0.0)
        bt_s = Gtk.Label(label="Administrar, agregar y quitar dispositivos")
        bt_s.add_css_class("muted")
        bt_s.set_xalign(0.0)
        bt_card.append(bt_t)
        bt_card.append(bt_s)

        bt_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bt_lbl = Gtk.Label(label="Bluetooth")
        bt_lbl.set_hexpand(True)
        bt_lbl.set_xalign(0.0)
        bt_sw = Gtk.Switch()
        bt_sw.set_active(self.live["bt_on"])
        bt_sw.connect("notify::active", lambda s, _p: spawn(["bluetoothctl", "power", "on" if s.get_active() else "off"]))
        bt_row.append(bt_lbl)
        bt_row.append(bt_sw)
        bt_card.append(bt_row)

        bt_open = Gtk.Button(label="Abrir dispositivos Bluetooth →")
        bt_open.add_css_class("action-btn")
        bt_open.connect("clicked", lambda _b: self.switch_page("bluetooth"))
        bt_card.append(bt_open)
        right.append(bt_card)

        cols.append(left)
        cols.append(right)
        box.append(cols)
        return sc

    def build_system_page(self):
        sc, box = self.make_scroll_page("Sistema")

        vol_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        vol_card.add_css_class("card")
        vt = Gtk.Label(label="🔊  Sonido y volumen principal")
        vt.add_css_class("section-title")
        vt.set_xalign(0.0)
        vol_card.append(vt)

        vol_val, muted = self.live["vol_val"], self.live["vol_muted"]
        vrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        vlbl = Gtk.Label(label=f"{vol_val}%")
        vlbl.set_size_request(44, -1)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 120, 2)
        scale.set_value(vol_val)
        scale.set_hexpand(True)
        scale.set_draw_value(False)

        def on_vol_change(s):
            val = int(s.get_value())
            vlbl.set_text(f"{val}%")
            spawn(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{val}%"])

        scale.connect("value-changed", on_vol_change)

        mute_btn = Gtk.Button(label="Silenciar" if not muted else "Activar sonido")
        mute_btn.add_css_class("action-btn")
        mute_btn.connect("clicked", lambda _b: spawn(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]))
        vrow.append(scale)
        vrow.append(vlbl)
        vrow.append(mute_btn)
        vol_card.append(vrow)

        mic_btn = Gtk.Button(label="🎙️  Desactivar retorno (monitoreo) del micrófono Fifine")
        mic_btn.add_css_class("action-btn")
        mic_btn.set_halign(Gtk.Align.START)
        mic_btn.connect(
            "clicked",
            lambda _b: spawn(["bash", "-c", "amixer -c Microphone cset name='Mic Playback Switch' off && amixer -c Microphone cset name='Mic Playback Volume' 0"]),
        )
        vol_card.append(mic_btn)
        box.append(vol_card)

        box.append(make_row_button("🖥️", "Pantalla y monitores", "LG UltraGear 24\" (HDMI-A-2, Principal) + Samsung 22\" (HDMI-A-1) · Editar display.kdl", lambda: spawn(["kate" if shutil.which("kate") else "code", DISPLAY_KDL])))
        box.append(make_row_button("🟢", "Panel de control de NVIDIA", "Ajustes de GPU RTX 3050, tasa de refresco y rendimiento", lambda: spawn(["nvidia-settings"])))
        box.append(make_row_button("📊", "Administrador de tareas (Mission Center)", "Ver CPU, GPU, memoria RAM, discos y procesos activos", lambda: spawn(["missioncenter"])))
        box.append(make_row_button("⚡", "Energía y sesión", "Apagar, reiniciar, suspender o bloquear el equipo", lambda: spawn(["noctalia", "msg", "panel-toggle", "session"])))

        spec_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        spec_card.add_css_class("card")
        st = Gtk.Label(label="Acerca de este equipo")
        st.add_css_class("section-title")
        st.set_xalign(0.0)
        spec_card.append(st)
        for k, v in [
            ("Nombre del dispositivo", self.sys["host"]),
            ("Placa base", self.sys["board"]),
            ("Procesador", self.sys["cpu"]),
            ("RAM instalada", self.sys["mem"]),
            ("Gráficos", self.sys["gpu"]),
            ("Sistema operativo", f"CachyOS Linux · Kernel {self.sys['kernel']}"),
            ("Entorno gráfico", "Niri (Wayland) + Noctalia Shell"),
        ]:
            r = Gtk.Label(label=f"{k}:  {v}")
            r.add_css_class("muted")
            r.set_xalign(0.0)
            spec_card.append(r)
        box.append(spec_card)
        return sc

    def build_bluetooth_page(self):
        sc, box = self.make_scroll_page("Bluetooth y dispositivos")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class("card")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        lbl = Gtk.Label(label="🔵  Bluetooth")
        lbl.add_css_class("section-title")
        lbl.set_hexpand(True)
        lbl.set_xalign(0.0)
        sw = Gtk.Switch()
        sw.set_active(self.live["bt_on"])
        sw.connect("notify::active", lambda s, _p: spawn(["bluetoothctl", "power", "on" if s.get_active() else "off"]))
        row.append(lbl)
        row.append(sw)
        card.append(row)

        panel_btn = Gtk.Button(label="Abrir gestor de Bluetooth (Noctalia)")
        panel_btn.add_css_class("primary-btn")
        panel_btn.set_halign(Gtk.Align.START)
        panel_btn.connect("clicked", lambda _b: spawn(["noctalia", "msg", "panel-toggle", "bluetooth"]))
        card.append(panel_btn)
        box.append(card)

        devs = self.live["bt_devs"]
        dev_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        dev_card.add_css_class("card")
        dt = Gtk.Label(label="Dispositivos emparejados")
        dt.add_css_class("section-title")
        dt.set_xalign(0.0)
        dev_card.append(dt)
        if not devs:
            empty = Gtk.Label(label="No hay dispositivos Bluetooth emparejados todavía.")
            empty.add_css_class("muted")
            empty.set_xalign(0.0)
            dev_card.append(empty)
        else:
            for mac, name, is_conn in devs:
                drow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                dl = Gtk.Label(label=f"🎧  {name}  ({'Conectado' if is_conn else 'Emparejado'})")
                dl.set_hexpand(True)
                dl.set_xalign(0.0)
                act = Gtk.Button(label="Desconectar" if is_conn else "Conectar")
                act.add_css_class("action-btn")
                cmd_act = "disconnect" if is_conn else "connect"
                act.connect("clicked", lambda _b, m=mac, a=cmd_act: spawn(["bluetoothctl", a, m]))
                drow.append(dl)
                drow.append(act)
                dev_card.append(drow)
        box.append(dev_card)
        box.append(make_row_button("⌨️", "Atajos de teclado y ratón", "Ver todos tus atajos de Niri", lambda: spawn(["niri", "msg", "action", "show-hotkey-overlay"])))
        return sc

    def build_network_page(self):
        sc, box = self.make_scroll_page("Red e Internet")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.add_css_class("card-hero")
        nt = Gtk.Label(label=f"🌐  {self.live['net_name']}")
        nt.add_css_class("section-title")
        nt.set_xalign(0.0)
        ns = Gtk.Label(label=f"Estado: {self.live['net_state']}  ·  IP local: {self.live['ip_addr']}")
        ns.add_css_class("muted")
        ns.set_xalign(0.0)
        card.append(nt)
        card.append(ns)
        box.append(card)
        box.append(make_row_button("📶", "Panel de redes Wi-Fi y Ethernet", "Cambiar de red o ver estado en Noctalia", lambda: spawn(["noctalia", "msg", "panel-toggle", "network"])))
        box.append(make_row_button("🛠️", "Editor avanzado de conexiones (nmtui)", "Configurar IP estática, DNS o VPN desde terminal", lambda: spawn(["alacritty", "-e", "nmtui"])))
        return sc

    def build_personalize_page(self):
        sc, box = self.make_scroll_page("Personalización")
        box.append(make_row_button("🎬", "Fondos animados (Wallpaper Engine)", "Elegir entre tus fondos descargados de Steam Workshop", lambda: spawn(["python3", os.path.join(SCRIPTS_DIR, "wallpaper_picker.py")])))
        box.append(make_row_button("🔄", "Refrescar fondo animado actual", "Recargar el fondo animado sin elegir uno nuevo", lambda: spawn(["python3", os.path.join(SCRIPTS_DIR, "wallpaper_picker.py"), "apply"])))
        box.append(make_row_button("🖼️", "Fondos estáticos y colores (Noctalia)", "Cambiar paleta de colores y tema oscuro / carmesí", lambda: spawn(["noctalia", "msg", "settings-open", "theme"])))
        box.append(make_row_button("🧩", "Widgets del escritorio", "Mover, añadir o redimensionar widgets en el fondo", lambda: spawn(["noctalia", "msg", "desktop-widgets-edit"])))
        box.append(make_row_button("🎵", "Personalizar letras de música", "Tamaño, posición, color y modo Metal/Rock de las letras superiores", lambda: spawn(["python3", os.path.join(SCRIPTS_DIR, "lyrics_editor.py")])))
        box.append(make_row_button("🔔", "Notificaciones estilo PlayStation 5", "Añadir GIFs, imágenes, sonidos y eventos personalizados", lambda: spawn(["python3", os.path.join(SCRIPTS_DIR, "notif_customizer.py")])))
        box.append(make_row_button("⚙️", "Ajustes avanzados de barra y shell (Noctalia)", "Configurar barra de tareas, transparencia y plugins", lambda: spawn(["noctalia", "msg", "settings-toggle"])))
        return sc

    def build_apps_page(self):
        sc, box = self.make_scroll_page("Aplicaciones")
        box.append(make_row_button("📲", "Añadir aplicaciones o juegos al escritorio", "Buscar entre tus apps instaladas y juegos de Steam", lambda: spawn(["python3", os.path.join(SCRIPTS_DIR, "app_to_desktop.py")])))
        box.append(make_row_button("📦", "Tienda y gestor de paquetes (Octopi)", "Instalar, actualizar o desinstalar programas de Arch / AUR", lambda: spawn(["octopi"])))
        box.append(make_row_button("🚀", "Aplicaciones al inicio (autostart.kdl)", "Ver y editar programas que arrancan con tu PC", lambda: spawn(["kate" if shutil.which("kate") else "code", os.path.expanduser("~/.config/niri/cfg/autostart.kdl")])))
        return sc

    def build_accounts_page(self):
        sc, box = self.make_scroll_page("Cuentas")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.add_css_class("card-hero")
        l1 = Gtk.Label(label=f"👤  Andres Andrade  ({self.sys['user']}@{self.sys['host']})")
        l1.add_css_class("section-title")
        l1.set_xalign(0.0)
        l2 = Gtk.Label(label="Administrador local · Inicio automático SDDM activado en Niri")
        l2.add_css_class("muted")
        l2.set_xalign(0.0)
        card.append(l1)
        card.append(l2)
        box.append(card)
        box.append(make_row_button("🐙", "Cuentas de GitHub (Multicuenta)", "Enlazar tus cuentas de GitHub y gestionar repositorios", lambda: spawn(["python3", GITHUB_HUB])))
        box.append(make_row_button("🔑", "Cambiar contraseña de usuario", "Abrir terminal segura para actualizar tu contraseña (passwd)", lambda: spawn_terminal("passwd")))
        box.append(make_row_button("🔒", "Bloquear pantalla", "Bloquear tu sesión actual de inmediato", lambda: spawn(["noctalia", "msg", "session", "lock"])))
        box.append(make_row_button("🚪", "Cerrar sesión / Cambiar de usuario", "Salir de Niri y volver a la pantalla de inicio de sesión", lambda: spawn(["niri", "msg", "action", "quit", "--skip-confirmation"])))
        return sc

    def build_time_page(self):
        sc, box = self.make_scroll_page("Hora e idioma")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("card")
        t = Gtk.Label(label="🕒  Fecha, hora y zona horaria")
        t.add_css_class("section-title")
        t.set_xalign(0.0)
        info = Gtk.Label(label=self.live["time_info"])
        info.add_css_class("muted")
        info.set_xalign(0.0)
        info.set_selectable(True)
        card.append(t)
        card.append(info)
        box.append(card)
        return sc

    def build_gaming_page(self):
        sc, box = self.make_scroll_page("Juegos")
        box.append(make_row_button("🎮", "Steam", "Biblioteca de juegos de Steam (pantalla completa real activada)", lambda: spawn(["steam"])))
        box.append(make_row_button("⚔️", "Heroic Games Launcher", "Epic Games, GOG y Amazon Games", lambda: spawn(["heroic"])))
        box.append(make_row_button("🕹️", "Lutris", "Gestor universal de juegos en Linux", lambda: spawn(["lutris"])))
        box.append(make_row_button("🟢", "Panel de control de NVIDIA (RTX 3050)", "Rendimiento, sincronización y monitores", lambda: spawn(["nvidia-settings"])))
        return sc

    def build_accessibility_page(self):
        sc, box = self.make_scroll_page("Accesibilidad")
        box.append(make_row_button("⌨️", "Ver lista completa de atajos de teclado", "Guía visual de comandos configurados en Niri", lambda: spawn(["niri", "msg", "action", "show-hotkey-overlay"])))
        box.append(make_row_button("📝", "Editar atajos de teclado (keybinds.kdl)", "Personalizar combinaciones de teclas y ratón", lambda: spawn(["kate" if shutil.which("kate") else "code", KEYBINDS_KDL])))
        box.append(make_row_button("🎨", "Escala y contraste (Noctalia)", "Ajustar tamaño de fuente, iconos y tema", lambda: spawn(["noctalia", "msg", "settings-toggle"])))
        return sc

    def build_privacy_page(self):
        sc, box = self.make_scroll_page("Privacidad y seguridad")
        box.append(make_row_button("🎙️", "Silenciar retorno de micrófono", "Apagar el monitoreo directo de audio en los audífonos", lambda: spawn(["bash", "-c", "amixer -c Microphone cset name='Mic Playback Switch' off && amixer -c Microphone cset name='Mic Playback Volume' 0"])))
        box.append(make_row_button("🛡️", "Ver estado de instantáneas del sistema (Snapper)", "Consultar puntos de restauración Btrfs de CachyOS", lambda: spawn_terminal("sudo snapper list")))
        return sc

    def build_update_page(self):
        sc, box = self.make_scroll_page("Actualizaciones y GitHub")
        upd_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        upd_card.add_css_class("card-hero")
        ut = Gtk.Label(label="🔄  Actualizaciones de CachyOS")
        ut.add_css_class("section-title")
        ut.set_xalign(0.0)
        us = Gtk.Label(label="Mantén al día tu kernel, drivers NVIDIA, Niri, Noctalia y programas de AUR.")
        us.add_css_class("muted")
        us.set_xalign(0.0)
        ubtn = Gtk.Button(label="Buscar e instalar actualizaciones (paru -Syu)")
        ubtn.add_css_class("primary-btn")
        ubtn.set_halign(Gtk.Align.START)
        ubtn.connect("clicked", lambda _b: spawn_terminal("paru -Syu"))
        upd_card.append(ut)
        upd_card.append(us)
        upd_card.append(ubtn)
        box.append(upd_card)

        gh_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        gh_card.add_css_class("card")
        gt = Gtk.Label(label="🐙  GitHub Hub & Respaldo ArchiLinux")
        gt.add_css_class("section-title")
        gt.set_xalign(0.0)
        gs = Gtk.Label(label=f"Repo de dotfiles: {REPO_URL}\nCarpeta local: {REPO_DIR}")
        gs.add_css_class("muted")
        gs.set_xalign(0.0)
        gs.set_selectable(True)

        status_lbl = Gtk.Label(label=f"Último respaldo local: {self.live['git_commit']}")
        status_lbl.add_css_class("accent-text")
        status_lbl.set_xalign(0.0)

        brow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_hub = Gtk.Button(label="🐙  Abrir GitHub Hub (Multicuenta)")
        btn_hub.add_css_class("primary-btn")
        btn_hub.connect("clicked", lambda _b: spawn(["python3", GITHUB_HUB]))

        btn_sync = Gtk.Button(label="⬆️  Respaldar ArchiLinux ahora")
        btn_sync.add_css_class("action-btn")
        btn_sync.connect("clicked", lambda _b: spawn_terminal(f'"{SYNC_GITHUB}"'))

        btn_folder = Gtk.Button(label="📂  Abrir ~/ArchiLinux")
        btn_folder.add_css_class("action-btn")
        btn_folder.connect("clicked", lambda _b: spawn(["nautilus", REPO_DIR]))

        brow.append(btn_hub)
        brow.append(btn_sync)
        brow.append(btn_folder)
        gh_card.append(gt)
        gh_card.append(gs)
        gh_card.append(status_lbl)
        gh_card.append(brow)
        box.append(gh_card)
        return sc

    def rebuild_all_pages(self):
        if self.stack is None:
            return
        ch = self.stack.get_first_child()
        while ch is not None:
            nxt = ch.get_next_sibling()
            self.stack.remove(ch)
            ch = nxt
        self.built_pages.clear()
        for pid in self.builders:
            self.ensure_page_built(pid)

    def _finish_loading(self, data: dict):
        self.live.update(data)
        self.rebuild_all_pages()
        self.ready = True
        target = self.initial_page if self.initial_page in self.builders else "home"
        self.switch_page(target)
        if self.outer_stack is not None:
            self.outer_stack.set_visible_child_name("main")
        if self.gear is not None:
            self.gear.stop()
        return False

    def trigger_bg_refresh(self):
        def worker():
            data = fetch_all_live_data()
            GLib.idle_add(self._finish_loading, data)

        threading.Thread(target=worker, daemon=True).start()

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
                msg = conn.recv(64).decode("utf-8", errors="ignore").strip()
                conn.close()
                if msg.startswith("show:"):
                    page = msg.split(":", 1)[1] or "home"
                    if self.ready and page in self.builders:
                        self.switch_page(page)
                    if self.win is not None:
                        self.win.set_visible(True)
                        self.win.present()
            except Exception:
                pass
            return True

        GLib.io_add_watch(srv.fileno(), GLib.IO_IN, on_conn)

    def do_activate(self):
        self.hold()

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        win = Gtk.Window(application=self)
        win.set_title("Configuración")
        win.set_default_size(1120, 720)
        win.add_css_class("win-settings")

        def on_close(_w):
            win.set_visible(False)
            # Silently refresh live metrics in background while hidden so next open is instant + fresh
            threading.Thread(target=lambda: self.live.update(fetch_all_live_data()), daemon=True).start()
            return True

        win.connect("close-request", on_close)
        self.win = win

        outer = Gtk.Stack()
        outer.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        outer.set_transition_duration(160)
        self.outer_stack = outer

        splash = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        splash.add_css_class("splash-box")
        splash.set_hexpand(True)
        splash.set_vexpand(True)

        center_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        center_box.set_halign(Gtk.Align.CENTER)
        center_box.set_valign(Gtk.Align.CENTER)
        center_box.set_vexpand(True)

        self.gear = SpinningGearWidget(size=88)
        sp_title = Gtk.Label(label="Configuración")
        sp_title.add_css_class("splash-title")
        sp_sub = Gtk.Label(label="Cargando estado del sistema...")
        sp_sub.add_css_class("splash-sub")
        center_box.append(self.gear)
        center_box.append(sp_title)
        center_box.append(sp_sub)
        splash.append(center_box)
        outer.add_named(splash, "splash")

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        topbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        topbar.add_css_class("topbar")
        title_lbl = Gtk.Label(label="⚙️   Configuración")
        title_lbl.add_css_class("app-title")
        topbar.append(title_lbl)

        sp_l = Gtk.Box()
        sp_l.set_hexpand(True)
        topbar.append(sp_l)

        search = Gtk.Entry()
        search.add_css_class("search-box")
        search.set_placeholder_text("🔍  Buscar una configuración (pantalla, sonido, bluetooth, github...)")
        topbar.append(search)

        sp_r = Gtk.Box()
        sp_r.set_hexpand(True)
        topbar.append(sp_r)
        root.append(topbar)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        body.set_vexpand(True)

        side_sc = Gtk.ScrolledWindow()
        side_sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        side_sc.set_size_request(255, -1)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sidebar.add_css_class("sidebar")

        prof = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        prof.add_css_class("profile-box")
        av = Gtk.Label(label="AA")
        av.add_css_class("avatar-circle")
        av.set_halign(Gtk.Align.CENTER)
        av.set_valign(Gtk.Align.CENTER)
        pinfo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        pinfo.set_valign(Gtk.Align.CENTER)
        pname = Gtk.Label(label="Andres Andrade")
        pname.add_css_class("profile-name")
        pname.set_xalign(0.0)
        psub = Gtk.Label(label=f"{self.sys['user']}@{self.sys['host']}")
        psub.add_css_class("profile-sub")
        psub.set_xalign(0.0)
        pinfo.append(pname)
        pinfo.append(psub)
        prof.append(av)
        prof.append(pinfo)
        sidebar.append(prof)

        pages_meta = [
            ("home", "🏠   Inicio", "inicio resumen pc discos almacenamiento", self.build_home_page),
            ("system", "🖥️   Sistema", "sistema pantalla monitor sonido audio microfono volumen energia nvidia especificaciones", self.build_system_page),
            ("bluetooth", "🔵   Bluetooth y dispositivos", "bluetooth dispositivos audifonos mouse teclado raton", self.build_bluetooth_page),
            ("network", "🌐   Red e Internet", "red internet wifi ethernet ip conexion dns", self.build_network_page),
            ("personalize", "🎨   Personalización", "personalizacion fondos wallpaper letras notificaciones ps5 widgets colores tema", self.build_personalize_page),
            ("apps", "📦   Aplicaciones", "aplicaciones apps programas escritorio instalar octopi autostart", self.build_apps_page),
            ("accounts", "👤   Cuentas", "cuentas usuario contraseña sesion bloquear github", self.build_accounts_page),
            ("time", "🕒   Hora e idioma", "hora fecha idioma reloj zona horaria", self.build_time_page),
            ("gaming", "🎮   Juegos", "juegos gaming steam heroic lutris nvidia", self.build_gaming_page),
            ("accessibility", "♿   Accesibilidad", "accesibilidad atajos teclado comandos escala", self.build_accessibility_page),
            ("privacy", "🛡️   Privacidad y seguridad", "privacidad seguridad snapper microfono", self.build_privacy_page),
            ("update", "🔄   Actualizaciones y GitHub", "actualizaciones update github respaldo archilinux pacman paru guardar repos", self.build_update_page),
        ]

        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_transition_duration(80)
        stack.set_hexpand(True)
        stack.set_vexpand(True)
        self.stack = stack

        for pid, label, keywords, builder in pages_meta:
            btn = Gtk.Button(label=label)
            btn.add_css_class("nav-btn")
            btn.set_halign(Gtk.Align.FILL)
            ch = btn.get_child()
            if isinstance(ch, Gtk.Label):
                ch.set_xalign(0.0)
            btn.connect("clicked", lambda _b, p=pid: self.switch_page(p))
            sidebar.append(btn)
            self.nav_buttons[pid] = btn
            self.builders[pid] = builder
            self.search_items.append((pid, label.lower(), keywords.lower()))

        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sep.set_margin_top(6)
        sep.set_margin_bottom(6)
        sidebar.append(sep)

        gh_nav = Gtk.Button(label="🐙   Abrir GitHub Hub ↗")
        gh_nav.add_css_class("primary-btn")
        gh_nav.connect("clicked", lambda _b: spawn(["python3", GITHUB_HUB]))
        sidebar.append(gh_nav)

        def on_search_changed(entry):
            q = entry.get_text().strip().lower()
            first_match = None
            for pid, lbl_l, kw in self.search_items:
                matched = (not q) or (q in lbl_l) or (q in kw)
                self.nav_buttons[pid].set_visible(matched)
                if matched and first_match is None:
                    first_match = pid
            if q and first_match is not None:
                self.switch_page(first_match)

        search.connect("changed", on_search_changed)

        side_sc.set_child(sidebar)
        body.append(side_sc)
        body.append(stack)
        root.append(body)
        outer.add_named(root, "main")

        outer.set_visible_child_name("splash")
        win.set_child(outer)
        self.start_socket_listener()

        if self.start_hidden:
            win.set_visible(False)
        else:
            win.present()

        self.trigger_bg_refresh()


if __name__ == "__main__":
    start_hidden = "--daemon" in sys.argv
    page = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "home"
    SettingsApp(page, start_hidden=start_hidden).run(None)
