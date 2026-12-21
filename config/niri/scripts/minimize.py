#!/usr/bin/env python3
"""Windows 11-grade Minimize / Show Desktop / Maximize / Auto-Restore manager for Niri + Noctalia.

Commands:
  hide          Minimize focused window (moves to Noctalia's native per-monitor minimize workspace)
  restore       Restore the most recently minimized window (LIFO)
  restore-pick  Show picker if multiple minimized windows exist, else restore the only one
  show-desktop  Exact Windows 11 Win+D / bottom-right corner toggle (minimize all <-> restore all)
  minimize-all  Minimize all open windows on the focused monitor
  restore-all   Restore all minimized windows on the focused monitor
  win-down      Exact Windows 11 Win+Down (exit fullscreen -> unmaximize -> minimize)
  win-up        Exact Windows 11 Win+Up (maximize floating window)
  toggle-max    Maximize or restore focused window while keeping it floating
  toggle-fullscreen  Toggle real fullscreen cleanly
  daemon        Background Niri event-stream daemon for instant taskbar click-to-restore
"""

import json
import os
import re
import subprocess
import sys
import threading
import time

MIN_WS_BY_OUTPUT = {
    "HDMI-A-2": "noctalia-minimize-HDMI-A-2",
    "HDMI-A-1": "noctalia-minimize-HDMI-A-1",
}
DEFAULT_WS_BY_OUTPUT = {
    "HDMI-A-2": "main",
    "HDMI-A-1": "side",
}
LEGACY_MIN_WS_NAMES = {"minimized", "minimized-lg", "minimized-side"}

ORIGIN_FILE = "/tmp/niri-minimized-origins.json"
MAX_SIZE_FILE = "/tmp/niri-maximized-sizes.json"
FULLSCREEN_FILE = "/tmp/niri-fullscreen-ids.json"
SHOW_DESKTOP_FILE = "/tmp/niri-show-desktop.json"


def is_min_ws_name(name: str | None) -> bool:
    if not name:
        return False
    return (
        name in LEGACY_MIN_WS_NAMES
        or name in MIN_WS_BY_OUTPUT.values()
        or name.startswith("noctalia-minimize-")
    )


def niri_json(*args: str):
    out = subprocess.check_output(["niri", "msg", "--json", *args], text=True)
    return json.loads(out)


def niri_action(*args: str):
    subprocess.run(["niri", "msg", "action", *args], check=False)


def load_json_file(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_json_file(path: str, data: dict):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except Exception:
        pass


def get_min_ws_name_for_output(output: str | None) -> str:
    if output and output in MIN_WS_BY_OUTPUT:
        return MIN_WS_BY_OUTPUT[output]
    if output:
        return f"noctalia-minimize-{output}"
    return "noctalia-minimize-HDMI-A-2"


def get_default_ws_name_for_output(output: str | None) -> str:
    if output and output in DEFAULT_WS_BY_OUTPUT:
        return DEFAULT_WS_BY_OUTPUT[output]
    return "main"


def _ensure_min_workspace_exists(workspaces: list[dict], output: str | None, min_ws_name: str):
    """Ensure the minimize workspace exists on `output` (never silently fails on single-workspace monitors)."""
    if any(w.get("name") == min_ws_name for w in workspaces):
        return
    same_out = [w for w in workspaces if w.get("output") == output]
    if len(same_out) >= 2:
        target_ws = max(same_out, key=lambda w: w.get("idx", 0))
        if not target_ws.get("is_active") and not target_ws.get("is_focused"):
            niri_action("set-workspace-name", "--workspace", str(target_ws["idx"]), min_ws_name)


def _is_window_maximized(win: dict, output: str) -> bool:
    wid_str = str(win.get("id", ""))
    if wid_str in load_json_file(MAX_SIZE_FILE):
        return True
    layout = win.get("layout") or {}
    size = layout.get("window_size") or [0, 0]
    if len(size) < 2:
        return False
    if output == "HDMI-A-1":
        return size[0] >= 1680 and size[1] >= 890
    return size[0] >= 1860 and size[1] >= 990


def _is_window_fullscreen(win: dict, output: str) -> bool:
    wid_str = str(win.get("id", ""))
    if wid_str in load_json_file(FULLSCREEN_FILE):
        return True
    layout = win.get("layout") or {}
    for key in ("tile_size", "window_size"):
        size = layout.get(key) or [0, 0]
        if len(size) < 2:
            continue
        if output == "HDMI-A-1":
            if size[0] >= 1715 and size[1] >= 962:
                return True
        else:
            if size[0] >= 1910 and size[1] >= 1068:
                return True
    return False


def restore_window_id(win_id: int, target_ws: dict, min_ws: dict, focus_win: bool = True):
    """Restore ONLY win_id back to its workspace on the same monitor and raise it on top."""
    win_id_str = str(win_id)
    min_output = min_ws.get("output")
    target_name = target_ws.get("name")
    target_output = target_ws.get("output") or min_output

    dest = (
        target_name
        if (target_name and not is_min_ws_name(target_name) and target_output == min_output)
        else get_default_ws_name_for_output(min_output)
    )

    niri_action(
        "move-window-to-workspace",
        "--window-id",
        win_id_str,
        "--focus",
        "true" if focus_win else "false",
        dest,
    )
    if focus_win:
        niri_action("focus-window", "--id", win_id_str)

        def _refocus_on_top():
            time.sleep(0.08)
            niri_action("focus-window", "--id", win_id_str)

        threading.Thread(target=_refocus_on_top, daemon=True).start()

    origins = load_json_file(ORIGIN_FILE)
    if win_id_str in origins:
        origins.pop(win_id_str, None)
        save_json_file(ORIGIN_FILE, origins)


def hide_window_obj(win: dict, workspaces: list[dict], origins: dict) -> bool:
    cur_ws = next((w for w in workspaces if w.get("id") == win.get("workspace_id")), None)
    if not cur_ws:
        cur_ws = next((w for w in workspaces if w.get("is_focused")), None)
    if not cur_ws:
        return False

    if is_min_ws_name(cur_ws.get("name")):
        return False

    output = cur_ws.get("output") or "HDMI-A-2"
    min_ws_name = get_min_ws_name_for_output(output)
    _ensure_min_workspace_exists(workspaces, output, min_ws_name)

    origins[str(win["id"])] = {
        "output": output,
        "name": cur_ws.get("name") or get_default_ws_name_for_output(output),
        "idx": cur_ws.get("idx"),
        "hidden_at": time.time(),
    }

    niri_action(
        "move-window-to-workspace",
        "--window-id",
        str(win["id"]),
        "--focus",
        "false",
        min_ws_name,
    )
    return True


def hide_window():
    """Minimize the currently focused window (like clicking '-' in Windows 11)."""
    win = niri_json("focused-window")
    if not win:
        return
    workspaces = niri_json("workspaces")
    origins = load_json_file(ORIGIN_FILE)
    if hide_window_obj(win, workspaces, origins):
        save_json_file(ORIGIN_FILE, origins)


def restore_window(pick: bool = False):
    """Restore the most recently minimized window (LIFO), or show a picker if `pick=True`."""
    workspaces = niri_json("workspaces")
    cur_ws = next((w for w in workspaces if w.get("is_focused")), None)
    if not cur_ws:
        return

    min_ws_ids = {w["id"]: w for w in workspaces if is_min_ws_name(w.get("name"))}
    if not min_ws_ids:
        return

    windows = niri_json("windows")
    min_wins = [w for w in windows if w.get("workspace_id") in min_ws_ids]
    if not min_wins:
        return

    origins = load_json_file(ORIGIN_FILE)
    # Sort most recently minimized first (Windows LIFO restore feel)
    min_wins.sort(
        key=lambda w: float((origins.get(str(w["id"])) or {}).get("hidden_at", 0.0)),
        reverse=True,
    )

    if len(min_wins) == 1 or not pick:
        target = min_wins[0]
    else:
        lines = []
        for w in min_wins:
            app = (w.get("app_id") or "App").replace("\n", " ")
            title = (w.get("title") or "Sin título").replace("\n", " ")
            lines.append(f"{app} — {title}  [#{w['id']}]")

        proc = subprocess.run(
            ["noctalia", "dmenu", "-p", "Ventanas minimizadas"],
            input="\n".join(lines) + "\n",
            text=True,
            capture_output=True,
        )
        choice = proc.stdout.strip()
        if not choice:
            return

        m = re.search(r"\[#(\d+)\]$", choice)
        if not m:
            return
        win_id = int(m.group(1))
        target = next((w for w in min_wins if w.get("id") == win_id), None)
        if not target:
            return

    min_ws = min_ws_ids[target["workspace_id"]]
    target_ws = origins.get(str(target["id"])) or {
        "name": get_default_ws_name_for_output(min_ws.get("output")),
        "output": min_ws.get("output"),
        "idx": 1,
    }
    restore_window_id(target["id"], target_ws, min_ws, focus_win=True)


def show_desktop():
    """Exact Windows 11 Show Desktop (Win+D / bottom-right corner):
    Minimizes ALL visible windows on the active monitor; press again to restore ALL of them!
    """
    workspaces = niri_json("workspaces")
    cur_ws = next((w for w in workspaces if w.get("is_focused")), None)
    if not cur_ws:
        cur_ws = next((w for w in workspaces if w.get("is_active")), None)
    if not cur_ws:
        return

    output = cur_ws.get("output") or "HDMI-A-2"
    windows = niri_json("windows")
    normal_ws_ids = {
        w["id"]
        for w in workspaces
        if w.get("output") == output and not is_min_ws_name(w.get("name")) and w.get("is_active")
    }
    visible_wins = [w for w in windows if w.get("workspace_id") in normal_ws_ids]

    sd_state = load_json_file(SHOW_DESKTOP_FILE)

    if visible_wins:
        focused = next((w["id"] for w in visible_wins if w.get("is_focused")), visible_wins[0]["id"])
        origins = load_json_file(ORIGIN_FILE)
        hidden_ids = []
        for w in visible_wins:
            if hide_window_obj(w, workspaces, origins):
                hidden_ids.append(w["id"])
        save_json_file(ORIGIN_FILE, origins)
        sd_state[output] = {
            "ids": hidden_ids,
            "focused_id": focused,
            "ws_name": cur_ws.get("name") or get_default_ws_name_for_output(output),
            "at": time.time(),
        }
        save_json_file(SHOW_DESKTOP_FILE, sd_state)
        return

    # No visible windows -> restore the previously hidden Show Desktop batch!
    saved = sd_state.pop(output, None)
    save_json_file(SHOW_DESKTOP_FILE, sd_state)
    min_ws_ids = {w["id"]: w for w in workspaces if is_min_ws_name(w.get("name")) and w.get("output") == output}
    if not min_ws_ids:
        return

    win_by_id = {w["id"]: w for w in windows if w.get("workspace_id") in min_ws_ids}
    if not win_by_id:
        return

    origins = load_json_file(ORIGIN_FILE)
    if saved and saved.get("ids"):
        ids_to_restore = [wid for wid in saved["ids"] if wid in win_by_id]
        top_id = saved.get("focused_id")
    else:
        ids_to_restore = list(win_by_id.keys())
        top_id = ids_to_restore[-1] if ids_to_restore else None

    for wid in ids_to_restore:
        w = win_by_id[wid]
        min_ws = min_ws_ids[w["workspace_id"]]
        target_ws = origins.get(str(wid)) or {
            "name": get_default_ws_name_for_output(output),
            "output": output,
        }
        restore_window_id(wid, target_ws, min_ws, focus_win=(wid == top_id))

    if top_id and top_id in win_by_id:
        niri_action("focus-window", "--id", str(top_id))


def minimize_all():
    """Minimize all visible windows on the active monitor (Windows 11 Win+M)."""
    workspaces = niri_json("workspaces")
    cur_ws = next((w for w in workspaces if w.get("is_focused")), None)
    if not cur_ws:
        return
    output = cur_ws.get("output") or "HDMI-A-2"
    windows = niri_json("windows")
    normal_ws_ids = {
        w["id"]
        for w in workspaces
        if w.get("output") == output and not is_min_ws_name(w.get("name")) and w.get("is_active")
    }
    origins = load_json_file(ORIGIN_FILE)
    for w in windows:
        if w.get("workspace_id") in normal_ws_ids:
            hide_window_obj(w, workspaces, origins)
    save_json_file(ORIGIN_FILE, origins)


def restore_all():
    """Restore all minimized windows on the active monitor (Windows 11 Win+Shift+M)."""
    workspaces = niri_json("workspaces")
    cur_ws = next((w for w in workspaces if w.get("is_focused")), None)
    output = (cur_ws.get("output") if cur_ws else None) or "HDMI-A-2"
    min_ws_ids = {w["id"]: w for w in workspaces if is_min_ws_name(w.get("name")) and w.get("output") == output}
    if not min_ws_ids:
        return
    windows = niri_json("windows")
    origins = load_json_file(ORIGIN_FILE)
    restored = [w for w in windows if w.get("workspace_id") in min_ws_ids]
    for i, w in enumerate(restored):
        min_ws = min_ws_ids[w["workspace_id"]]
        target_ws = origins.get(str(w["id"])) or {
            "name": get_default_ws_name_for_output(output),
            "output": output,
        }
        restore_window_id(w["id"], target_ws, min_ws, focus_win=(i == len(restored) - 1))


def win_down():
    """Exact Windows 11 Win+Down: exit fullscreen -> unmaximize -> minimize."""
    win = niri_json("focused-window")
    if not win:
        return
    workspaces = niri_json("workspaces")
    ws = next((w for w in workspaces if w.get("id") == win.get("workspace_id")), None)
    output = (ws.get("output") if ws else None) or "HDMI-A-2"

    if _is_window_fullscreen(win, output):
        toggle_fullscreen()
    elif _is_window_maximized(win, output):
        toggle_max()
    else:
        hide_window()


def win_up():
    """Exact Windows 11 Win+Up: maximize focused floating window."""
    win = niri_json("focused-window")
    if not win:
        return
    workspaces = niri_json("workspaces")
    ws = next((w for w in workspaces if w.get("id") == win.get("workspace_id")), None)
    output = (ws.get("output") if ws else None) or "HDMI-A-2"
    if not _is_window_maximized(win, output):
        toggle_max()


def toggle_max():
    """Maximize or restore the focused window while keeping it floating so it can overlap."""
    win = niri_json("focused-window")
    if not win:
        return

    win_id_str = str(win["id"])
    saved = load_json_file(MAX_SIZE_FILE)

    if not win.get("is_floating"):
        niri_action("move-window-to-floating", "--id", win_id_str)
        win = niri_json("focused-window") or win

    layout = win.get("layout") or {}
    cur_size = layout.get("window_size") or [0, 0]
    cur_pos = layout.get("tile_pos_in_workspace_view") or [0, 0]

    if win_id_str in saved:
        prev = saved.pop(win_id_str)
        save_json_file(MAX_SIZE_FILE, saved)
        w = int(prev.get("w", 1000))
        h = int(prev.get("h", 700))
        x = int(prev.get("x", 100))
        y = int(prev.get("y", 60))
        niri_action("set-window-width", "--id", win_id_str, str(w))
        niri_action("set-window-height", "--id", win_id_str, str(h))
        niri_action("move-floating-window", "--id", win_id_str, "-x", str(x), "-y", str(y))
    else:
        saved[win_id_str] = {
            "w": cur_size[0] if len(cur_size) >= 2 else 1000,
            "h": cur_size[1] if len(cur_size) >= 2 else 700,
            "x": cur_pos[0] if len(cur_pos) >= 2 else 100,
            "y": cur_pos[1] if len(cur_pos) >= 2 else 60,
        }
        save_json_file(MAX_SIZE_FILE, saved)
        niri_action("set-window-width", "--id", win_id_str, "100%")
        niri_action("set-window-height", "--id", win_id_str, "100%")
        niri_action("move-floating-window", "--id", win_id_str, "-x", "0", "-y", "0")


def toggle_fullscreen():
    """Toggle real fullscreen cleanly without the floating-helper daemon interfering."""
    win = niri_json("focused-window")
    if not win:
        return
    wid_str = str(win["id"])
    fs_map = load_json_file(FULLSCREEN_FILE)
    if wid_str in fs_map:
        fs_map.pop(wid_str, None)
        save_json_file(FULLSCREEN_FILE, fs_map)
        niri_action("fullscreen-window")
    else:
        fs_map[wid_str] = time.time()
        save_json_file(FULLSCREEN_FILE, fs_map)
        niri_action("fullscreen-window")


def run_daemon():
    """Listen to Niri event-stream; handle Taskbar click auto-restore and keep maximized windows floating."""
    while True:
        proc = subprocess.Popen(
            ["niri", "msg", "--json", "event-stream"],
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

        workspaces: dict[int, dict] = {}
        windows: dict[int, dict] = {}
        known_win_ids: set[int] = set()
        focused_win_id: int | None = None
        last_normal_by_output: dict[str, dict] = {}
        last_restore_at: float = 0.0
        recent_float_fix: dict[int, float] = {}

        def bring_window_to_front(w: dict):
            wid = w["id"]
            wid_str = str(wid)
            title = (w.get("title") or "").lower()
            if "notificationtoasts_" in title:
                return
            ws = workspaces.get(w.get("workspace_id"))
            if ws and is_min_ws_name(ws.get("name")):
                out = ws.get("output") or "HDMI-A-2"
                origins = load_json_file(ORIGIN_FILE)
                origin = origins.get(wid_str)
                target_ws = (
                    origin
                    or last_normal_by_output.get(out)
                    or {"name": get_default_ws_name_for_output(out), "output": out, "idx": 1}
                )
                restore_window_id(wid, target_ws, ws)
            else:
                niri_action("focus-window", "--id", wid_str)

                def _ensure_top():
                    time.sleep(0.08)
                    niri_action("focus-window", "--id", wid_str)

                threading.Thread(target=_ensure_top, daemon=True).start()
            ensure_floating(w)

        def is_game_or_fullscreen(w: dict) -> bool:
            wid_str = str(w.get("id", ""))
            if wid_str in load_json_file(FULLSCREEN_FILE):
                return True
            app_id = (w.get("app_id") or "").lower()
            if app_id.startswith("steam_app_") or app_id == "gamescope":
                return True
            ws = workspaces.get(w.get("workspace_id"))
            output = (ws.get("output") if ws else "") or "HDMI-A-2"
            return _is_window_fullscreen(w, output)

        def ensure_floating(w: dict):
            if w.get("is_floating", True):
                return
            if is_game_or_fullscreen(w):
                return
            wid = w["id"]
            now = time.monotonic()
            if now - recent_float_fix.get(wid, 0.0) < 1.2:
                return
            recent_float_fix[wid] = now

            def _do_float():
                time.sleep(0.18)
                try:
                    live_wins = niri_json("windows")
                    live_w = next((lw for lw in live_wins if lw.get("id") == wid), None)
                except Exception:
                    return
                if not live_w or live_w.get("is_floating", True) or is_game_or_fullscreen(live_w):
                    return
                wid_str = str(wid)
                niri_action("move-window-to-floating", "--id", wid_str)
                niri_action("set-window-width", "--id", wid_str, "100%")
                niri_action("set-window-height", "--id", wid_str, "100%")
                niri_action("move-floating-window", "--id", wid_str, "-x", "0", "-y", "0")
                niri_action("focus-window", "--id", wid_str)

            threading.Thread(target=_do_float, daemon=True).start()

        def maybe_restore():
            nonlocal last_restore_at
            if focused_win_id is None:
                return
            win = windows.get(focused_win_id)
            if not win:
                return
            ws = workspaces.get(win.get("workspace_id"))
            if not ws or not is_min_ws_name(ws.get("name")):
                return
            if not (ws.get("is_active") or ws.get("is_focused")):
                return

            origins = load_json_file(ORIGIN_FILE)
            origin = origins.get(str(focused_win_id))
            if origin and (time.time() - origin.get("hidden_at", 0.0) < 0.6):
                return

            now = time.monotonic()
            if now - last_restore_at < 0.45:
                return
            last_restore_at = now

            out = ws.get("output") or ""
            target_ws = (
                origin
                or last_normal_by_output.get(out)
                or {"name": get_default_ws_name_for_output(out), "output": out, "idx": 1}
            )
            if is_min_ws_name(target_ws.get("name")):
                target_ws = {"name": get_default_ws_name_for_output(out), "output": out, "idx": 1}

            restore_window_id(focused_win_id, target_ws, ws)

        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue

            if "WorkspacesChanged" in ev:
                workspaces = {w["id"]: w for w in ev["WorkspacesChanged"]["workspaces"]}
                for w in workspaces.values():
                    if w.get("is_active") and not is_min_ws_name(w.get("name")) and w.get("output"):
                        last_normal_by_output[w["output"]] = {
                            "name": w.get("name"),
                            "output": w.get("output"),
                            "idx": w.get("idx"),
                        }
                maybe_restore()

            elif "WorkspaceActivated" in ev:
                info = ev["WorkspaceActivated"]
                ws_id = info.get("id")
                is_focused = info.get("focused", False)
                if ws_id in workspaces:
                    out = workspaces[ws_id].get("output")
                    for w in workspaces.values():
                        if w.get("output") == out:
                            w["is_active"] = w["id"] == ws_id
                        if is_focused:
                            w["is_focused"] = w["id"] == ws_id
                    cur = workspaces[ws_id]
                    if not is_min_ws_name(cur.get("name")) and out:
                        last_normal_by_output[out] = {
                            "name": cur.get("name"),
                            "output": out,
                            "idx": cur.get("idx"),
                        }
                maybe_restore()

            elif "WindowsChanged" in ev:
                windows = {w["id"]: w for w in ev["WindowsChanged"]["windows"]}
                known_win_ids = set(windows.keys())
                focused_win_id = next(
                    (w["id"] for w in windows.values() if w.get("is_focused")), None
                )
                for w in list(windows.values()):
                    ensure_floating(w)
                maybe_restore()

            elif "WindowOpenedOrChanged" in ev:
                w = ev["WindowOpenedOrChanged"]["window"]
                wid = w["id"]
                is_brand_new = wid not in known_win_ids
                prev_win = windows.get(wid) or {}
                prev_urgent = prev_win.get("is_urgent", False)
                prev_ws = workspaces.get(prev_win.get("workspace_id"))
                new_ws = workspaces.get(w.get("workspace_id"))
                known_win_ids.add(wid)
                windows[wid] = w

                # Keep ORIGIN_FILE in sync when a window is minimized/restored natively via titlebar '-' button
                if not is_brand_new and new_ws and prev_ws and prev_ws.get("id") != new_ws.get("id"):
                    wid_str = str(wid)
                    if is_min_ws_name(new_ws.get("name")) and not is_min_ws_name(prev_ws.get("name")):
                        origins = load_json_file(ORIGIN_FILE)
                        if wid_str not in origins:
                            origins[wid_str] = {
                                "name": prev_ws.get("name"),
                                "output": prev_ws.get("output"),
                                "idx": prev_ws.get("idx"),
                                "hidden_at": time.time(),
                            }
                            save_json_file(ORIGIN_FILE, origins)
                    elif not is_min_ws_name(new_ws.get("name")) and is_min_ws_name(prev_ws.get("name")):
                        origins = load_json_file(ORIGIN_FILE)
                        if wid_str in origins:
                            origins.pop(wid_str, None)
                            save_json_file(ORIGIN_FILE, origins)

                if w.get("is_focused"):
                    focused_win_id = wid
                elif focused_win_id == wid:
                    focused_win_id = None
                if is_brand_new or (w.get("is_urgent") and not prev_urgent):
                    bring_window_to_front(w)
                else:
                    ensure_floating(w)
                maybe_restore()

            elif "WindowUrgencyChanged" in ev:
                info = ev["WindowUrgencyChanged"]
                wid = info.get("id")
                if info.get("urgent") and wid in windows:
                    windows[wid]["is_urgent"] = True
                    bring_window_to_front(windows[wid])

            elif "WindowClosed" in ev:
                wid = ev["WindowClosed"]["id"]
                windows.pop(wid, None)
                known_win_ids.discard(wid)
                if focused_win_id == wid:
                    focused_win_id = None
                fs_map = load_json_file(FULLSCREEN_FILE)
                if str(wid) in fs_map:
                    fs_map.pop(str(wid), None)
                    save_json_file(FULLSCREEN_FILE, fs_map)

            elif "WindowFocusChanged" in ev:
                focused_win_id = ev["WindowFocusChanged"].get("id")
                if focused_win_id is not None and focused_win_id in windows:
                    ensure_floating(windows[focused_win_id])
                maybe_restore()

        proc.wait()
        time.sleep(1.0)


def main():
    if len(sys.argv) < 2:
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == "hide":
        hide_window()
    elif cmd == "restore":
        restore_window(pick=False)
    elif cmd == "restore-pick":
        restore_window(pick=True)
    elif cmd == "show-desktop":
        show_desktop()
    elif cmd == "minimize-all":
        minimize_all()
    elif cmd == "restore-all":
        restore_all()
    elif cmd == "win-down":
        win_down()
    elif cmd == "win-up":
        win_up()
    elif cmd == "daemon":
        run_daemon()
    elif cmd == "toggle-max":
        toggle_max()
    elif cmd == "toggle-fullscreen":
        toggle_fullscreen()


if __name__ == "__main__":
    main()
