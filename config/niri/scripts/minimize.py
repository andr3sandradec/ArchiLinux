#!/usr/bin/env python3
"""Per-monitor minimize/restore helper and Dock/Taskbar auto-restore daemon for Niri + Noctalia."""

import json
import os
import re
import subprocess
import sys
import threading
import time

MIN_WS_BY_OUTPUT = {
    "HDMI-A-2": "minimized-lg",
    "HDMI-A-1": "minimized-side",
}
DEFAULT_WS_BY_OUTPUT = {
    "HDMI-A-2": "main",
    "HDMI-A-1": "side",
}
MIN_WS_NAMES = set(MIN_WS_BY_OUTPUT.values()) | {"minimized"}

ORIGIN_FILE = "/tmp/niri-minimized-origins.json"
MAX_SIZE_FILE = "/tmp/niri-maximized-sizes.json"
FULLSCREEN_FILE = "/tmp/niri-fullscreen-ids.json"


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
    return "minimized-lg"


def get_default_ws_name_for_output(output: str | None) -> str:
    if output and output in DEFAULT_WS_BY_OUTPUT:
        return DEFAULT_WS_BY_OUTPUT[output]
    return "main"


def restore_window_id(win_id: int, target_ws: dict, min_ws: dict):
    """Restore ONLY win_id back to its workspace on the same monitor and ALWAYS raise it on top."""
    win_id_str = str(win_id)
    min_output = min_ws.get("output")
    target_name = target_ws.get("name")
    target_output = target_ws.get("output") or min_output

    dest = (
        target_name
        if (target_name and target_name not in MIN_WS_NAMES and target_output == min_output)
        else get_default_ws_name_for_output(min_output)
    )

    niri_action(
        "move-window-to-workspace",
        "--window-id",
        win_id_str,
        "--focus",
        "true",
        dest,
    )
    # Explicitly focus & raise the restored window ON TOP of any existing floating windows!
    niri_action("focus-window", "--id", win_id_str)

    def _refocus_on_top():
        time.sleep(0.08)
        niri_action("focus-window", "--id", win_id_str)

    threading.Thread(target=_refocus_on_top, daemon=True).start()

    origins = load_json_file(ORIGIN_FILE)
    if win_id_str in origins:
        origins.pop(win_id_str, None)
        save_json_file(ORIGIN_FILE, origins)


def hide_window():
    win = niri_json("focused-window")
    if not win:
        return

    workspaces = niri_json("workspaces")
    cur_ws = next((w for w in workspaces if w.get("id") == win.get("workspace_id")), None)
    if not cur_ws:
        cur_ws = next((w for w in workspaces if w.get("is_focused")), None)
    if not cur_ws:
        return

    if cur_ws.get("name") in MIN_WS_NAMES:
        return

    output = cur_ws.get("output")
    min_ws_name = get_min_ws_name_for_output(output)
    min_ws = next((w for w in workspaces if w.get("name") == min_ws_name), None)

    if min_ws is None:
        same_out = [w for w in workspaces if w.get("output") == output]
        target_ws = max(same_out, key=lambda w: w.get("idx", 0))
        if target_ws.get("id") == cur_ws.get("id"):
            return
        niri_action("set-workspace-name", "--workspace", str(target_ws["idx"]), min_ws_name)

    origins = load_json_file(ORIGIN_FILE)
    origins[str(win["id"])] = {
        "output": output,
        "name": cur_ws.get("name") or get_default_ws_name_for_output(output),
        "idx": cur_ws.get("idx"),
        "hidden_at": time.time(),
    }
    save_json_file(ORIGIN_FILE, origins)

    niri_action(
        "move-window-to-workspace",
        "--window-id",
        str(win["id"]),
        "--focus",
        "false",
        min_ws_name,
    )


def restore_window():
    workspaces = niri_json("workspaces")
    cur_ws = next((w for w in workspaces if w.get("is_focused")), None)
    if not cur_ws:
        return

    min_ws_ids = {w["id"]: w for w in workspaces if w.get("name") in MIN_WS_NAMES}
    if not min_ws_ids:
        return

    windows = niri_json("windows")
    min_wins = [w for w in windows if w.get("workspace_id") in min_ws_ids]
    if not min_wins:
        return

    if len(min_wins) == 1:
        target = min_wins[0]
    else:
        lines = []
        for w in min_wins:
            app = (w.get("app_id") or "App").replace("\n", " ")
            title = (w.get("title") or "Sin título").replace("\n", " ")
            lines.append(f"{app} — {title}  [#{w['id']}]")

        proc = subprocess.run(
            ["noctalia", "dmenu", "-p", "Restaurar ventana"],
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
    origins = load_json_file(ORIGIN_FILE)
    target_ws = origins.get(str(target["id"])) or {
        "name": get_default_ws_name_for_output(min_ws.get("output")),
        "output": min_ws.get("output"),
        "idx": 1,
    }
    restore_window_id(target["id"], target_ws, min_ws)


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
    """Listen to Niri event-stream; handle Dock auto-restore and keep maximized non-fullscreen windows floating."""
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
            """Force a window (whether newly opened or urgent) onto its normal workspace, floating, and ON TOP."""
            wid = w["id"]
            wid_str = str(wid)
            title = (w.get("title") or "").lower()
            if "notificationtoasts_" in title:
                return
            ws = workspaces.get(w.get("workspace_id"))
            if ws and ws.get("name") in MIN_WS_NAMES:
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
            layout = w.get("layout") or {}
            # Check BOTH tile_size and window_size strictly against THAT monitor's full height
            # LG HDMI-A-2: 1920x1080 (maximized = 1920x1032, fullscreen >= 1910x1068)
            # Samsung HDMI-A-1 (1.11x): ~1730x973 (maximized = ~1730x925, fullscreen >= 1715x962)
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
                # Brief pause + live re-check so app-initiated fullscreen (F11 / Spotify / YouTube) finishes cleanly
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
            if not ws or ws.get("name") not in MIN_WS_NAMES:
                return
            if not (ws.get("is_active") or ws.get("is_focused")):
                return

            origins = load_json_file(ORIGIN_FILE)
            origin = origins.get(str(focused_win_id))
            if origin and (time.time() - origin.get("hidden_at", 0.0) < 0.6):
                return

            now = time.monotonic()
            if now - last_restore_at < 0.6:
                return
            last_restore_at = now

            out = ws.get("output") or ""
            target_ws = (
                origin
                or last_normal_by_output.get(out)
                or {"name": get_default_ws_name_for_output(out), "output": out, "idx": 1}
            )
            if target_ws.get("name") in MIN_WS_NAMES:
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
                    if w.get("is_active") and w.get("name") not in MIN_WS_NAMES and w.get("output"):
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
                    if cur.get("name") not in MIN_WS_NAMES and out:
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
                prev_urgent = windows.get(wid, {}).get("is_urgent", False)
                known_win_ids.add(wid)
                windows[wid] = w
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
        restore_window()
    elif cmd == "daemon":
        run_daemon()
    elif cmd == "toggle-max":
        toggle_max()
    elif cmd == "toggle-fullscreen":
        toggle_fullscreen()


if __name__ == "__main__":
    main()
