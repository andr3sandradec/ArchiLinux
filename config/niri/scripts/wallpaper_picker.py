#!/usr/bin/env python3
"""Visual Wallpaper Engine picker & startup applier for Niri + Noctalia."""

import json
import os
import re
import shutil
import subprocess
import sys

WORKSHOP_DIR = os.path.expanduser(
    "~/.local/share/Steam/steamapps/workshop/content/431960"
)
STATE_FILE = os.path.expanduser("~/.config/niri/scripts/wallpapers.json")

LG_OUTPUT = "HDMI-A-2"
SAMSUNG_OUTPUT = "HDMI-A-1"


def notify(title: str, body: str):
    subprocess.run(["noctalia", "msg", "notification-show", title, body], check=False)


def dmenu(prompt: str, options: list[str]) -> str:
    proc = subprocess.run(
        ["noctalia", "dmenu", "-p", prompt],
        input="\n".join(options) + "\n",
        text=True,
        capture_output=True,
    )
    return proc.stdout.strip()


def load_state() -> dict:
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(state: dict):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def list_wallpapers() -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    if not os.path.isdir(WORKSHOP_DIR):
        return items
    for wid in os.listdir(WORKSHOP_DIR):
        wdir = os.path.join(WORKSHOP_DIR, wid)
        pjson = os.path.join(wdir, "project.json")
        if not os.path.isfile(pjson):
            continue
        title = wid
        try:
            with open(pjson, "r", encoding="utf-8", errors="ignore") as f:
                meta = json.load(f)
                t = (meta.get("title") or "").strip().replace("\n", " ")
                if t:
                    title = t
        except Exception:
            pass
        items.append((title, wid))
    items.sort(key=lambda x: x[0].lower())
    return items


def apply_saved():
    if not shutil.which("linux-wallpaperengine"):
        return
    subprocess.run(["pkill", "-f", "linux-wallpaperengine"], check=False)
    state = load_state()
    cmd = [
        "linux-wallpaperengine",
        "--layer",
        "background",
        "--no-fullscreen-pause",
        "--hwdec",
        "nvdec-copy",
        "--fps",
        "60",
        "--silent",
    ]
    added = False
    for output, wid in state.items():
        if not wid:
            continue
        wdir = os.path.join(WORKSHOP_DIR, str(wid))
        if not os.path.isdir(wdir):
            continue
        cmd.extend(["--screen-root", output, "--bg", wdir, "--scaling", "fill"])
        added = True
    if not added:
        return
    subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def pick_interactive():
    if not shutil.which("linux-wallpaperengine"):
        notify(
            "Wallpaper Engine",
            "Primero termina de instalar: paru -S linux-wallpaperengine-git",
        )
        return

    screen_choice = dmenu(
        "Pantalla para Wallpaper Engine",
        [
            "🔄 Refrescar wallpaper actual",
            "LG UltraGear (Izquierda)",
            "Samsung (Derecha)",
            "Ambas pantallas (mismo fondo)",
            "Detener fondos animados",
        ],
    )
    if not screen_choice:
        return

    if "Refrescar" in screen_choice:
        apply_saved()
        return

    state = load_state()

    if screen_choice == "Detener fondos animados":
        save_state({})
        subprocess.run(["pkill", "-f", "linux-wallpaperengine"], check=False)
        return

    wallpapers = list_wallpapers()
    if not wallpapers:
        notify("Wallpaper Engine", "No se encontraron fondos descargados en Steam Workshop.")
        return

    lines = [f"{title}  [{wid}]" for title, wid in wallpapers]
    chosen = dmenu(f"Wallpaper Engine ({len(lines)} fondos)", lines)
    if not chosen:
        return

    m = re.search(r"\[(\d+)\]$", chosen)
    if not m:
        return
    wid = m.group(1)

    if screen_choice.startswith("LG"):
        state[LG_OUTPUT] = wid
    elif screen_choice.startswith("Samsung"):
        state[SAMSUNG_OUTPUT] = wid
    else:
        state[LG_OUTPUT] = wid
        state[SAMSUNG_OUTPUT] = wid

    save_state(state)
    apply_saved()


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "apply":
        apply_saved()
    else:
        pick_interactive()


if __name__ == "__main__":
    main()
