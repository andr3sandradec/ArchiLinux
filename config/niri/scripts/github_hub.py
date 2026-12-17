#!/usr/bin/env python3
"""Local Multi-Account GitHub Hub for CachyOS + Niri (GTK4).

Features:
- Multi-account GitHub management via official `gh auth` (zero plaintext passwords!)
- Switch active GitHub account in 1 click (`gh auth switch`) & link new accounts via browser
- Browse, search, clone, and manage all repositories of the active account
- Create new Public/Private repos with automatic collaborator invite to `Mantra34`
- Upload / sync ANY local folder to ANY chosen repository as many times as you want
- Saved Projects quick-sync list (pre-seeded with ~/ArchiLinux)
- Built-in live Git/GitHub log console + smooth spinning loader
"""

import json
import math
import os
import re
import subprocess
import threading
import time
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, Gio, GLib, Gtk

SCRIPTS_DIR = os.path.expanduser("~/.config/niri/scripts")
CONFIG_FILE = os.path.join(SCRIPTS_DIR, "github_hub_config.json")
PROJECTS_FILE = os.path.join(SCRIPTS_DIR, "github_projects.json")
DEFAULT_CLONE_DIR = os.path.expanduser("~/Proyectos")

DEFAULT_CONFIG = {
    "git_name": "Andres Andrade",
    "git_email": "andr3s.andrade.c@gmail.com",
    "default_collaborator": "Mantra34",
    "auto_invite_collaborator": True,
}

DEFAULT_PROJECTS = [
    {
        "name": "ArchiLinux (Dotfiles del PC)",
        "folder": os.path.expanduser("~/ArchiLinux"),
        "repo": "andr3sandradec/ArchiLinux",
        "branch": "main",
        "pre_sync_script": os.path.join(SCRIPTS_DIR, "sync_github.sh"),
    }
]

CSS = b"""
window.gh-hub {
    background-color: #0d1117;
    color: #f0f6fc;
}
.gh-topbar {
    background-color: #090c10;
    border-bottom: 1px solid rgba(220, 20, 60, 0.35);
    padding: 12px 18px;
}
.gh-brand {
    font-size: 16px;
    font-weight: 800;
    color: #ffffff;
}
.gh-badge {
    background-color: rgba(220, 20, 60, 0.22);
    border: 1px solid #dc143c;
    border-radius: 999px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
    color: #ff5c7c;
}
.gh-badge-ok {
    background-color: rgba(35, 134, 54, 0.25);
    border: 1px solid #2ea043;
    border-radius: 999px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
    color: #56d364;
}
.gh-sidebar {
    background-color: #090c10;
    border-right: 1px solid rgba(255, 255, 255, 0.08);
    padding: 14px 10px;
}
button.gh-nav {
    background: transparent;
    border: none;
    border-radius: 8px;
    color: #c9d1d9;
    padding: 10px 12px;
    font-size: 13px;
    font-weight: 600;
}
button.gh-nav:hover {
    background-color: rgba(255, 255, 255, 0.06);
}
button.gh-nav.active {
    background-color: rgba(220, 20, 60, 0.24);
    border-left: 3px solid #dc143c;
    color: #ffffff;
}
.gh-page {
    padding: 22px 28px;
}
.gh-h1 {
    font-size: 24px;
    font-weight: 800;
    color: #ffffff;
}
.gh-h2 {
    font-size: 15px;
    font-weight: 700;
    color: #ffffff;
}
.gh-muted {
    font-size: 12px;
    color: #8b949e;
}
.gh-card {
    background-color: #161b22;
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 12px;
    padding: 14px 16px;
}
.gh-card-accent {
    background-color: #161b22;
    border: 1px solid rgba(220, 20, 60, 0.42);
    border-radius: 12px;
    padding: 16px 18px;
}
entry.gh-entry {
    background-color: #0d1117;
    color: #ffffff;
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 13px;
}
entry.gh-entry:focus {
    border-color: #dc143c;
}
button.gh-btn {
    background-color: #21262d;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 8px;
    color: #f0f6fc;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
}
button.gh-btn:hover {
    background-color: #30363d;
    border-color: rgba(220, 20, 60, 0.6);
}
button.gh-primary {
    background-color: #dc143c;
    border: none;
    border-radius: 8px;
    color: #ffffff;
    padding: 8px 16px;
    font-size: 13px;
    font-weight: 700;
}
button.gh-primary:hover {
    background-color: #ff1e4d;
}
textview.gh-log, textview.gh-log text {
    background-color: #070a0e;
    color: #d2dae2;
    font-family: monospace;
    font-size: 12px;
}
.vis-pub {
    background-color: rgba(35, 134, 54, 0.22);
    color: #56d364;
    border-radius: 999px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: 700;
}
.vis-priv {
    background-color: rgba(220, 20, 60, 0.24);
    color: #ff6b86;
    border-radius: 999px;
    padding: 2px 8px;
    font-size: 10px;
    font-weight: 700;
}
"""


def load_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path: str, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(path + ".tmp", path)
    except Exception:
        pass


def run_capture(cmd: list[str], cwd: str | None = None, timeout: float = 30.0) -> tuple[int, str]:
    try:
        res = subprocess.run(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
        )
        return res.returncode, (res.stdout or "").strip()
    except Exception as exc:
        return 1, str(exc)


def parse_gh_accounts() -> tuple[list[str], str]:
    """Parse `gh auth status` to get ALL linked GitHub usernames and the active one."""
    rc, out = run_capture(["gh", "auth", "status"], timeout=6.0)
    accounts: list[str] = []
    active = ""
    current_user = ""
    for line in out.splitlines():
        m = re.search(r"Logged in to github\.com account\s+([^\s(]+)", line)
        if m:
            current_user = m.group(1).strip()
            if current_user not in accounts:
                accounts.append(current_user)
            continue
        if current_user and "Active account: true" in line:
            active = current_user
    if not active and accounts:
        active = accounts[0]
    return accounts, active


def fetch_repos_for_active() -> list[dict]:
    rc, out = run_capture(
        [
            "gh",
            "repo",
            "list",
            "--limit",
            "100",
            "--json",
            "name,nameWithOwner,description,isPrivate,url,updatedAt,defaultBranchRef",
        ],
        timeout=15.0,
    )
    if rc != 0 or not out:
        return []
    try:
        data = json.loads(out)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def invite_collaborator(repo_full: str, username: str) -> tuple[bool, str]:
    username = username.strip().lstrip("@")
    if not username or "/" not in repo_full:
        return False, "Repositorio o usuario colaborador inválido."
    owner = repo_full.split("/", 1)[0]
    if owner.lower() == username.lower():
        return True, f"Omitido: {username} ya es el dueño de {repo_full}."
    rc, out = run_capture(
        [
            "gh",
            "api",
            "-X",
            "PUT",
            f"repos/{repo_full}/collaborators/{username}",
            "-f",
            "permission=push",
        ],
        timeout=15.0,
    )
    if rc == 0:
        return True, f"🤝 Invitación de colaboración enviada a @{username} en {repo_full}."
    return False, f"No se pudo invitar a @{username}: {out}"


class SmallSpinner(Gtk.DrawingArea):
    def __init__(self, size: int = 20):
        super().__init__()
        self.set_size_request(size, size)
        self.angle = 0.0
        self.active = False
        self.set_draw_func(self._draw)
        self._tid = 0

    def start(self):
        if self.active:
            return
        self.active = True
        self.set_visible(True)
        self._tid = GLib.timeout_add(24, self._tick)

    def stop(self):
        self.active = False
        self.set_visible(False)
        if self._tid:
            GLib.source_remove(self._tid)
            self._tid = 0

    def _tick(self):
        if not self.active:
            return False
        self.angle = (self.angle + 0.22) % math.tau
        self.queue_draw()
        return True

    def _draw(self, _area, cr, w, h):
        if not self.active:
            return
        cx, cy = w / 2.0, h / 2.0
        r = min(w, h) * 0.38
        cr.set_line_width(2.4)
        cr.set_source_rgba(1, 1, 1, 0.14)
        cr.arc(cx, cy, r, 0, math.tau)
        cr.stroke()
        cr.set_source_rgba(0.95, 0.15, 0.32, 1.0)
        cr.arc(cx, cy, r, self.angle, self.angle + math.pi * 1.25)
        cr.stroke()


class GitHubHubApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="local.niri.GitHubHub")
        self.cfg = {**DEFAULT_CONFIG, **(load_json(CONFIG_FILE, {}) or {})}
        self.projects: list[dict] = load_json(PROJECTS_FILE, DEFAULT_PROJECTS)
        if not isinstance(self.projects, list):
            self.projects = list(DEFAULT_PROJECTS)
        self.accounts: list[str] = []
        self.active_account: str = ""
        self.repos: list[dict] = []
        self.win: Gtk.Window | None = None
        self.stack: Gtk.Stack | None = None
        self.nav_btns: dict[str, Gtk.Button] = {}
        self.spinner: SmallSpinner | None = None
        self.acct_combo: Gtk.DropDown | None = None
        self.acct_badge: Gtk.Label | None = None
        self.repos_list_box: Gtk.Box | None = None
        self.repo_search: Gtk.Entry | None = None
        self.upload_folder_entry: Gtk.Entry | None = None
        self.upload_repo_entry: Gtk.Entry | None = None
        self.upload_repo_combo: Gtk.DropDown | None = None
        self.upload_branch_entry: Gtk.Entry | None = None
        self.upload_msg_entry: Gtk.Entry | None = None
        self.upload_collab_chk: Gtk.CheckButton | None = None
        self.upload_collab_entry: Gtk.Entry | None = None
        self.projects_box: Gtk.Box | None = None
        self.log_buf: Gtk.TextBuffer | None = None
        self.accounts_list_box: Gtk.Box | None = None
        self._suppress_acct_change = False

    def log(self, msg: str):
        def _append():
            if self.log_buf is None:
                return False
            end = self.log_buf.get_end_iter()
            self.log_buf.insert(end, msg + "\n")
            return False

        GLib.idle_add(_append)

    def notify(self, title: str, body: str):
        subprocess.Popen(["notify-send", "-a", "GitHub Hub", title, body], start_new_session=True)

    def switch_tab(self, tab_id: str):
        if self.stack:
            self.stack.set_visible_child_name(tab_id)
        for tid, b in self.nav_btns.items():
            if tid == tab_id:
                b.add_css_class("active")
            else:
                b.remove_css_class("active")

    def refresh_github_state(self):
        if self.spinner:
            self.spinner.start()

        def worker():
            accts, active = parse_gh_accounts()
            repos = fetch_repos_for_active() if active else []
            GLib.idle_add(self._apply_github_state, accts, active, repos)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_github_state(self, accts: list[str], active: str, repos: list[dict]):
        self.accounts = accts
        self.active_account = active
        self.repos = repos
        if self.spinner:
            self.spinner.stop()

        # Update top account switcher
        self._suppress_acct_change = True
        if self.acct_combo is not None:
            model = Gtk.StringList.new(accts if accts else ["Sin cuenta enlazada"])
            self.acct_combo.set_model(model)
            if active in accts:
                self.acct_combo.set_selected(accts.index(active))
        self._suppress_acct_change = False

        if self.acct_badge is not None:
            if active:
                self.acct_badge.set_text(f"● Conectado: @{active}")
                self.acct_badge.remove_css_class("gh-badge")
                self.acct_badge.add_css_class("gh-badge-ok")
            else:
                self.acct_badge.set_text("○ Sin sesión de GitHub")
                self.acct_badge.remove_css_class("gh-badge-ok")
                self.acct_badge.add_css_class("gh-badge")

        # Update upload destination repo combo
        if self.upload_repo_combo is not None:
            names = [r["nameWithOwner"] for r in repos]
            self.upload_repo_combo.set_model(Gtk.StringList.new(names if names else ["(Sin repositorios cargados)"]))

        self.render_repos_list()
        self.render_accounts_list()
        return False

    def switch_account(self, username: str):
        if not username or username == self.active_account or username.startswith("Sin "):
            return
        if self.spinner:
            self.spinner.start()
        self.log(f"🔄 Cambiando cuenta activa a @{username}...")

        def worker():
            rc, out = run_capture(["gh", "auth", "switch", "--hostname", "github.com", "--user", username], timeout=10.0)
            run_capture(["gh", "auth", "setup-git"], timeout=5.0)
            self.log(out or f"Cuenta activa cambiada a @{username}")
            GLib.idle_add(self.refresh_github_state)

        threading.Thread(target=worker, daemon=True).start()

    def launch_gh_login(self):
        cmd = (
            'echo "=== Enlazar cuenta de GitHub ==="; '
            'echo "Elige: GitHub.com -> HTTPS -> Login with a web browser"; '
            'echo ""; '
            'gh auth login --hostname github.com --git-protocol https --web; '
            'gh auth setup-git; '
            'echo ""; printf "✅ Listo. Presiona Enter para cerrar y vuelve a GitHub Hub (clic en ↻ Recargar)..."; read _'
        )
        subprocess.Popen(["alacritty", "-e", "bash", "-c", cmd], start_new_session=True)

    # ── Tab 1: Repositorios ───────────────────────────────────────────────
    def build_repos_tab(self):
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.add_css_class("gh-page")

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        h1 = Gtk.Label(label="📚  Mis Repositorios en GitHub")
        h1.add_css_class("gh-h1")
        h1.set_hexpand(True)
        h1.set_xalign(0.0)
        btn_new = Gtk.Button(label="➕  Nuevo repositorio")
        btn_new.add_css_class("gh-primary")
        btn_new.connect("clicked", lambda _b: self.switch_tab("create"))
        hdr.append(h1)
        hdr.append(btn_new)
        box.append(hdr)

        search = Gtk.Entry()
        search.add_css_class("gh-entry")
        search.set_placeholder_text("🔍  Buscar entre tus repositorios...")
        search.connect("changed", lambda _e: self.render_repos_list())
        self.repo_search = search
        box.append(search)

        rbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.repos_list_box = rbox
        box.append(rbox)

        sc.set_child(box)
        return sc

    def render_repos_list(self):
        if self.repos_list_box is None:
            return
        ch = self.repos_list_box.get_first_child()
        while ch is not None:
            nxt = ch.get_next_sibling()
            self.repos_list_box.remove(ch)
            ch = nxt

        if not self.active_account:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            card.add_css_class("gh-card-accent")
            l1 = Gtk.Label(label="Aún no has enlazado ninguna cuenta de GitHub en este PC")
            l1.add_css_class("gh-h2")
            l1.set_xalign(0.0)
            l2 = Gtk.Label(
                label="Haz clic en '+ Enlazar cuenta' para iniciar sesión de forma segura en tu navegador (puedes enlazar varias cuentas: tu cuenta principal, Mantra34, etc., sin guardar contraseñas en texto plano)."
            )
            l2.add_css_class("gh-muted")
            l2.set_wrap(True)
            l2.set_xalign(0.0)
            b = Gtk.Button(label="🔑  Enlazar mi cuenta de GitHub ahora")
            b.add_css_class("gh-primary")
            b.set_halign(Gtk.Align.START)
            b.connect("clicked", lambda _x: self.launch_gh_login())
            card.append(l1)
            card.append(l2)
            card.append(b)
            self.repos_list_box.append(card)
            return

        q = (self.repo_search.get_text().strip().lower() if self.repo_search else "")
        shown = 0
        for repo in self.repos:
            full = repo.get("nameWithOwner", "")
            desc = repo.get("description") or "Sin descripción"
            if q and q not in full.lower() and q not in desc.lower():
                continue
            shown += 1
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            card.add_css_class("gh-card")

            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            name_lbl = Gtk.Label(label=full)
            name_lbl.add_css_class("gh-h2")
            name_lbl.set_xalign(0.0)
            name_lbl.set_hexpand(True)
            vis = Gtk.Label(label="Privado" if repo.get("isPrivate") else "Público")
            vis.add_css_class("vis-priv" if repo.get("isPrivate") else "vis-pub")
            top.append(name_lbl)
            top.append(vis)
            card.append(top)

            dl = Gtk.Label(label=desc)
            dl.add_css_class("gh-muted")
            dl.set_xalign(0.0)
            dl.set_wrap(True)
            card.append(dl)

            acts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

            b_up = Gtk.Button(label="⬆️  Subir carpeta aquí")
            b_up.add_css_class("gh-primary")

            def go_upload(_b, rf=full):
                if self.upload_repo_entry:
                    self.upload_repo_entry.set_text(rf)
                self.switch_tab("upload")

            b_up.connect("clicked", go_upload)

            collab = self.cfg.get("default_collaborator", "Mantra34")
            b_inv = Gtk.Button(label=f"🤝  Invitar a @{collab}")
            b_inv.add_css_class("gh-btn")

            def do_inv(_b, rf=full, cu=collab):
                self.switch_tab("upload")
                self.log(f"🤝 Enviando colaboración a @{cu} en {rf}...")

                def w():
                    ok, msg = invite_collaborator(rf, cu)
                    self.log(("✅ " if ok else "❌ ") + msg)
                    self.notify("Colaborador GitHub", msg)

                threading.Thread(target=w, daemon=True).start()

            b_inv.connect("clicked", do_inv)

            b_clone = Gtk.Button(label="⬇️  Clonar")
            b_clone.add_css_class("gh-btn")

            def do_clone(_b, rf=full, rname=repo.get("name", "repo")):
                os.makedirs(DEFAULT_CLONE_DIR, exist_ok=True)
                dest = os.path.join(DEFAULT_CLONE_DIR, rname)
                self.switch_tab("upload")
                self.log(f"⬇️ Clonando {rf} en {dest}...")

                def w():
                    rc, out = run_capture(["gh", "repo", "clone", rf, dest], timeout=120.0)
                    self.log(out or ("✅ Clonado listo en " + dest if rc == 0 else "❌ Error al clonar"))
                    if rc == 0:
                        self.add_saved_project(rname, dest, rf, "main")
                        self.notify("Repositorio clonado", f"{rf} → {dest}")

                threading.Thread(target=w, daemon=True).start()

            b_clone.connect("clicked", do_clone)

            b_web = Gtk.Button(label="🌐  Web")
            b_web.add_css_class("gh-btn")
            b_web.connect("clicked", lambda _b, u=repo.get("url", ""): subprocess.Popen(["xdg-open", u], start_new_session=True))

            for b in (b_up, b_inv, b_clone, b_web):
                acts.append(b)
            card.append(acts)
            self.repos_list_box.append(card)

        if shown == 0:
            empty = Gtk.Label(label="No se encontraron repositorios con ese filtro.")
            empty.add_css_class("gh-muted")
            empty.set_xalign(0.0)
            self.repos_list_box.append(empty)

    # ── Tab 2: Subir / Sincronizar cualquier carpeta ──────────────────────
    def add_saved_project(self, name: str, folder: str, repo: str, branch: str = "main"):
        for p in self.projects:
            if os.path.abspath(p.get("folder", "")) == os.path.abspath(folder):
                p["repo"] = repo
                p["branch"] = branch
                save_json(PROJECTS_FILE, self.projects)
                GLib.idle_add(self.render_projects_list)
                return
        self.projects.append({"name": name, "folder": folder, "repo": repo, "branch": branch})
        save_json(PROJECTS_FILE, self.projects)
        GLib.idle_add(self.render_projects_list)

    def perform_push(self, folder: str, repo_full: str, branch: str, message: str, invite_collab: bool, collab_user: str, pre_script: str = ""):
        folder = os.path.expanduser(folder.strip())
        repo_full = repo_full.strip().replace("https://github.com/", "").removesuffix(".git")
        branch = branch.strip() or "main"

        if not folder or not os.path.isdir(folder):
            self.log(f"❌ Carpeta no encontrada: {folder}")
            return
        if "/" not in repo_full:
            if self.active_account:
                repo_full = f"{self.active_account}/{repo_full}"
            else:
                self.log("❌ Indica el repositorio destino en formato usuario/repositorio.")
                return

        if self.spinner:
            self.spinner.start()

        def worker():
            self.log("────────────────────────────────────────")
            self.log(f"🚀 Subiendo {folder} → github.com/{repo_full} ({branch})")

            if pre_script and os.path.exists(pre_script):
                self.log("📦 Actualizando archivos del respaldo local...")
                rc_s, out_s = run_capture(["bash", pre_script], timeout=60.0)
                if out_s:
                    self.log(out_s)
                if rc_s == 0:
                    if invite_collab and collab_user:
                        ok_i, msg_i = invite_collaborator(repo_full, collab_user)
                        self.log(("✅ " if ok_i else "⚠️ ") + msg_i)
                    self.notify("GitHub Hub", f"✅ {repo_full} sincronizado")
                    GLib.idle_add(lambda: (self.spinner.stop() if self.spinner else None, False)[1])
                    return

            run_capture(["gh", "auth", "setup-git"], timeout=6.0)
            url = f"https://github.com/{repo_full}.git"

            if not os.path.isdir(os.path.join(folder, ".git")):
                self.log("📁 Inicializando repositorio Git local...")
                run_capture(["git", "init", "-b", branch], cwd=folder)

            # Set git identity locally for this repo
            gname = self.cfg.get("git_name", "Andres Andrade")
            gemail = self.cfg.get("git_email", "andr3s.andrade.c@gmail.com")
            run_capture(["git", "config", "user.name", gname], cwd=folder)
            run_capture(["git", "config", "user.email", gemail], cwd=folder)

            rc_rem, _ = run_capture(["git", "remote", "get-url", "origin"], cwd=folder)
            if rc_rem == 0:
                run_capture(["git", "remote", "set-url", "origin", url], cwd=folder)
            else:
                run_capture(["git", "remote", "add", "origin", url], cwd=folder)

            run_capture(["git", "add", "-A"], cwd=folder)
            commit_msg = message.strip() or f"Update from CachyOS ({time.strftime('%Y-%m-%d %H:%M')})"
            rc_c, out_c = run_capture(["git", "commit", "-m", commit_msg], cwd=folder)
            if out_c:
                self.log(out_c)

            run_capture(["git", "branch", "-M", branch], cwd=folder)
            rc_p, out_p = run_capture(["git", "push", "-u", "origin", branch], cwd=folder, timeout=120.0)
            if rc_p != 0 and ("rejected" in out_p or "fetch first" in out_p):
                self.log("⚠️ Cambios remotos detectados; haciendo pull --rebase y reintentando push...")
                run_capture(["git", "pull", "--rebase", "origin", branch], cwd=folder, timeout=60.0)
                rc_p, out_p = run_capture(["git", "push", "-u", "origin", branch], cwd=folder, timeout=120.0)

            if out_p:
                self.log(out_p)

            if rc_p == 0:
                self.log(f"✅ ¡Subida completada a https://github.com/{repo_full}!")
                if invite_collab and collab_user:
                    ok_i, msg_i = invite_collaborator(repo_full, collab_user)
                    self.log(("✅ " if ok_i else "⚠️ ") + msg_i)
                self.notify("GitHub Hub", f"✅ Subido con éxito a {repo_full}")
            else:
                self.log("❌ Falló el push. Revisa que hayas iniciado sesión con la cuenta dueña del repo.")

            GLib.idle_add(lambda: (self.spinner.stop() if self.spinner else None, False)[1])

        threading.Thread(target=worker, daemon=True).start()

    def build_upload_tab(self):
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.add_css_class("gh-page")

        h1 = Gtk.Label(label="⬆️  Subir / Sincronizar Carpeta a GitHub")
        h1.add_css_class("gh-h1")
        h1.set_xalign(0.0)
        box.append(h1)

        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        form.add_css_class("gh-card-accent")

        # Local folder chooser
        l_dir = Gtk.Label(label="1. Carpeta de tu PC que quieres subir:")
        l_dir.add_css_class("gh-h2")
        l_dir.set_xalign(0.0)
        form.append(l_dir)

        frow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        e_folder = Gtk.Entry()
        e_folder.add_css_class("gh-entry")
        e_folder.set_hexpand(True)
        e_folder.set_placeholder_text("Ej: /home/andresa/ArchiLinux o cualquier carpeta de proyecto")
        e_folder.set_text(os.path.expanduser("~/ArchiLinux"))
        self.upload_folder_entry = e_folder

        btn_pick = Gtk.Button(label="📂  Elegir carpeta...")
        btn_pick.add_css_class("gh-btn")

        def pick_folder(_b):
            dlg = Gtk.FileDialog()
            dlg.set_title("Seleccionar carpeta para subir a GitHub")

            def on_done(d, res):
                try:
                    f = d.select_folder_finish(res)
                    if f and f.get_path():
                        e_folder.set_text(f.get_path())
                except Exception:
                    pass

            dlg.select_folder(self.win, None, on_done)

        btn_pick.connect("clicked", pick_folder)
        frow.append(e_folder)
        frow.append(btn_pick)
        form.append(frow)

        # Target repo chooser
        l_rep = Gtk.Label(label="2. Repositorio destino en GitHub (elige de tu lista o escríbelo):")
        l_rep.add_css_class("gh-h2")
        l_rep.set_xalign(0.0)
        form.append(l_rep)

        rrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        e_repo = Gtk.Entry()
        e_repo.add_css_class("gh-entry")
        e_repo.set_hexpand(True)
        e_repo.set_text("andr3sandradec/ArchiLinux")
        e_repo.set_placeholder_text("usuario/repositorio")
        self.upload_repo_entry = e_repo

        combo = Gtk.DropDown.new_from_strings(["(Cargando repos...)"])
        self.upload_repo_combo = combo

        def on_combo_sel(dd, _pspec):
            item = dd.get_selected_item()
            if item:
                txt = item.get_string()
                if "/" in txt:
                    e_repo.set_text(txt)

        combo.connect("notify::selected", on_combo_sel)
        rrow.append(e_repo)
        rrow.append(combo)
        form.append(rrow)

        # Branch + Commit message
        brow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        e_branch = Gtk.Entry()
        e_branch.add_css_class("gh-entry")
        e_branch.set_size_request(120, -1)
        e_branch.set_text("main")
        e_branch.set_placeholder_text("Rama")
        self.upload_branch_entry = e_branch

        e_msg = Gtk.Entry()
        e_msg.add_css_class("gh-entry")
        e_msg.set_hexpand(True)
        e_msg.set_placeholder_text("Mensaje del commit (opcional, ej: Nuevos cambios)")
        self.upload_msg_entry = e_msg

        brow.append(e_branch)
        brow.append(e_msg)
        form.append(brow)

        # Auto-collaborator row (Mantra34)
        crow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        chk = Gtk.CheckButton(label="Invitar automáticamente como colaborador a:")
        chk.set_active(bool(self.cfg.get("auto_invite_collaborator", True)))
        self.upload_collab_chk = chk

        e_col = Gtk.Entry()
        e_col.add_css_class("gh-entry")
        e_col.set_text(self.cfg.get("default_collaborator", "Mantra34"))
        e_col.set_size_request(180, -1)
        self.upload_collab_entry = e_col

        crow.append(chk)
        crow.append(e_col)
        form.append(crow)

        # Action buttons
        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        b_push = Gtk.Button(label="⬆️  Subir cambios ahora (Commit + Push)")
        b_push.add_css_class("gh-primary")
        b_push.connect(
            "clicked",
            lambda _b: self.perform_push(
                e_folder.get_text(),
                e_repo.get_text(),
                e_branch.get_text(),
                e_msg.get_text(),
                chk.get_active(),
                e_col.get_text(),
            ),
        )

        b_status = Gtk.Button(label="🔎  Ver archivos modificados")
        b_status.add_css_class("gh-btn")

        def do_status(_b):
            fld = os.path.expanduser(e_folder.get_text().strip())
            if not os.path.isdir(fld):
                self.log("❌ Carpeta inválida.")
                return
            rc, out = run_capture(["git", "status", "--short"], cwd=fld)
            self.log(f"🔎 Estado de {fld}:\n" + (out or "(Sin cambios pendientes o aún no inicializado con git)"))

        b_status.connect("clicked", do_status)

        b_save = Gtk.Button(label="💾  Guardar en Mis Proyectos")
        b_save.add_css_class("gh-btn")

        def do_save(_b):
            fld = os.path.expanduser(e_folder.get_text().strip())
            rep = e_repo.get_text().strip()
            if fld and rep:
                self.add_saved_project(os.path.basename(fld.rstrip("/")) or rep, fld, rep, e_branch.get_text().strip() or "main")
                self.log(f"💾 Proyecto guardado: {fld} → {rep}")

        b_save.connect("clicked", do_save)

        for b in (b_push, b_status, b_save):
            act_row.append(b)
        form.append(act_row)
        box.append(form)

        # Saved projects list
        p_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        p_card.add_css_class("gh-card")
        pt = Gtk.Label(label="📌  Mis Proyectos Guardados (Respaldo en 1 clic)")
        pt.add_css_class("gh-h2")
        pt.set_xalign(0.0)
        p_card.append(pt)
        pbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.projects_box = pbox
        p_card.append(pbox)
        box.append(p_card)

        # Live log console
        log_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        log_card.add_css_class("gh-card")
        lt = Gtk.Label(label="📟  Consola en vivo de Git / GitHub")
        lt.add_css_class("gh-h2")
        lt.set_xalign(0.0)
        log_card.append(lt)

        lsc = Gtk.ScrolledWindow()
        lsc.set_size_request(-1, 165)
        tv = Gtk.TextView()
        tv.add_css_class("gh-log")
        tv.set_editable(False)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.log_buf = tv.get_buffer()
        self.log_buf.set_text("Listo para subir y administrar tus repositorios.\n")
        lsc.set_child(tv)
        log_card.append(lsc)
        box.append(log_card)

        self.render_projects_list()
        sc.set_child(box)
        return sc

    def render_projects_list(self):
        if self.projects_box is None:
            return
        ch = self.projects_box.get_first_child()
        while ch is not None:
            nxt = ch.get_next_sibling()
            self.projects_box.remove(ch)
            ch = nxt

        for idx, proj in enumerate(self.projects):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            vb.set_hexpand(True)
            t = Gtk.Label(label=f"📁  {proj['name']}")
            t.set_xalign(0.0)
            s = Gtk.Label(label=f"{proj['folder']}  →  {proj['repo']} ({proj.get('branch', 'main')})")
            s.add_css_class("gh-muted")
            s.set_xalign(0.0)
            vb.append(t)
            vb.append(s)

            b_go = Gtk.Button(label="⬆️  Subir ya")
            b_go.add_css_class("gh-primary")
            b_go.connect(
                "clicked",
                lambda _b, p=proj: self.perform_push(
                    p["folder"],
                    p["repo"],
                    p.get("branch", "main"),
                    "",
                    bool(self.cfg.get("auto_invite_collaborator", True)),
                    self.cfg.get("default_collaborator", "Mantra34"),
                    p.get("pre_sync_script", ""),
                ),
            )

            b_del = Gtk.Button(label="✕")
            b_del.add_css_class("gh-btn")

            def remove_p(_b, i=idx):
                self.projects.pop(i)
                save_json(PROJECTS_FILE, self.projects)
                self.render_projects_list()

            b_del.connect("clicked", remove_p)

            row.append(vb)
            row.append(b_go)
            row.append(b_del)
            self.projects_box.append(row)

    # ── Tab 3: Crear Nuevo Repositorio ────────────────────────────────────
    def build_create_tab(self):
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.add_css_class("gh-page")

        h1 = Gtk.Label(label="➕  Crear Nuevo Repositorio en GitHub")
        h1.add_css_class("gh-h1")
        h1.set_xalign(0.0)
        box.append(h1)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class("gh-card-accent")

        l1 = Gtk.Label(label="Nombre del nuevo repositorio:")
        l1.add_css_class("gh-h2")
        l1.set_xalign(0.0)
        e_name = Gtk.Entry()
        e_name.add_css_class("gh-entry")
        e_name.set_placeholder_text("Ej: MiProyectoWeb, TareaJava, Juego2D...")

        l2 = Gtk.Label(label="Descripción (opcional):")
        l2.add_css_class("gh-h2")
        l2.set_xalign(0.0)
        e_desc = Gtk.Entry()
        e_desc.add_css_class("gh-entry")
        e_desc.set_placeholder_text("De qué trata este repositorio...")

        vis_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        chk_priv = Gtk.CheckButton(label="Repositorio Privado (si se desmarca será Público)")
        chk_priv.set_active(False)
        vis_row.append(chk_priv)

        col_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        chk_col = Gtk.CheckButton(label="Enviar colaboración automáticamente a:")
        chk_col.set_active(True)
        e_col = Gtk.Entry()
        e_col.add_css_class("gh-entry")
        e_col.set_text(self.cfg.get("default_collaborator", "Mantra34"))
        col_row.append(chk_col)
        col_row.append(e_col)

        l3 = Gtk.Label(label="Carpeta local para subir de una vez (opcional):")
        l3.add_css_class("gh-h2")
        l3.set_xalign(0.0)
        frow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        e_fld = Gtk.Entry()
        e_fld.add_css_class("gh-entry")
        e_fld.set_hexpand(True)
        e_fld.set_placeholder_text("Déjalo vacío para crear solo el repo en GitHub")
        b_pick = Gtk.Button(label="📂  Elegir carpeta...")
        b_pick.add_css_class("gh-btn")

        def pick_f(_b):
            dlg = Gtk.FileDialog()
            dlg.set_title("Carpeta inicial del repositorio")

            def done(d, res):
                try:
                    f = d.select_folder_finish(res)
                    if f and f.get_path():
                        e_fld.set_text(f.get_path())
                        if not e_name.get_text().strip():
                            e_name.set_text(os.path.basename(f.get_path().rstrip("/")))
                except Exception:
                    pass

            dlg.select_folder(self.win, None, done)

        b_pick.connect("clicked", pick_f)
        frow.append(e_fld)
        frow.append(b_pick)

        btn_create = Gtk.Button(label="🚀  Crear repositorio e invitar colaborador")
        btn_create.add_css_class("gh-primary")
        btn_create.set_halign(Gtk.Align.START)

        def do_create(_b):
            rname = e_name.get_text().strip()
            if not rname:
                return
            if not self.active_account:
                self.launch_gh_login()
                return
            self.switch_tab("upload")
            self.log(f"✨ Creando repositorio '{rname}' en @{self.active_account}...")
            if self.spinner:
                self.spinner.start()

            def worker():
                cmd = ["gh", "repo", "create", rname, "--private" if chk_priv.get_active() else "--public"]
                desc = e_desc.get_text().strip()
                if desc:
                    cmd.extend(["--description", desc])
                rc, out = run_capture(cmd, timeout=20.0)
                self.log(out or ("✅ Repositorio creado." if rc == 0 else "❌ Error creando repositorio."))
                full = f"{self.active_account}/{rname}"
                if rc == 0:
                    if chk_col.get_active() and e_col.get_text().strip():
                        ok_i, msg_i = invite_collaborator(full, e_col.get_text().strip())
                        self.log(("✅ " if ok_i else "⚠️ ") + msg_i)
                    fld = os.path.expanduser(e_fld.get_text().strip())
                    if fld and os.path.isdir(fld):
                        self.add_saved_project(rname, fld, full, "main")
                        self.perform_push(fld, full, "main", "Initial commit", False, "")
                    else:
                        self.notify("Repositorio creado", f"{full} listo en GitHub")
                    GLib.idle_add(self.refresh_github_state)
                else:
                    GLib.idle_add(lambda: (self.spinner.stop() if self.spinner else None, False)[1])

            threading.Thread(target=worker, daemon=True).start()

        btn_create.connect("clicked", do_create)

        for w in (l1, e_name, l2, e_desc, vis_row, col_row, l3, frow, btn_create):
            card.append(w)
        box.append(card)
        sc.set_child(box)
        return sc

    # ── Tab 4: Cuentas y Configuración Git ────────────────────────────────
    def build_accounts_tab(self):
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.add_css_class("gh-page")

        h1 = Gtk.Label(label="👤  Cuentas de GitHub e Identidad Git")
        h1.add_css_class("gh-h1")
        h1.set_xalign(0.0)
        box.append(h1)

        acard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        acard.add_css_class("gh-card-accent")
        at = Gtk.Label(label="Cuentas enlazadas en este PC (OAuth seguro, sin contraseñas guardadas)")
        at.add_css_class("gh-h2")
        at.set_xalign(0.0)
        acard.append(at)

        abox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.accounts_list_box = abox
        acard.append(abox)

        arow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        b_add = Gtk.Button(label="➕  Enlazar otra cuenta de GitHub")
        b_add.add_css_class("gh-primary")
        b_add.connect("clicked", lambda _b: self.launch_gh_login())
        b_ref = Gtk.Button(label="↻  Actualizar cuentas")
        b_ref.add_css_class("gh-btn")
        b_ref.connect("clicked", lambda _b: self.refresh_github_state())
        arow.append(b_add)
        arow.append(b_ref)
        acard.append(arow)
        box.append(acard)

        # Git global identity + default collaborator
        gcard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        gcard.add_css_class("gh-card")
        gt = Gtk.Label(label="Identidad Git y Colaborador Automático")
        gt.add_css_class("gh-h2")
        gt.set_xalign(0.0)

        e_gname = Gtk.Entry()
        e_gname.add_css_class("gh-entry")
        e_gname.set_text(self.cfg.get("git_name", "Andres Andrade"))
        e_gname.set_placeholder_text("Nombre para tus commits")

        e_gmail = Gtk.Entry()
        e_gmail.add_css_class("gh-entry")
        e_gmail.set_text(self.cfg.get("git_email", "andr3s.andrade.c@gmail.com"))
        e_gmail.set_placeholder_text("Correo de GitHub")

        e_gcol = Gtk.Entry()
        e_gcol.add_css_class("gh-entry")
        e_gcol.set_text(self.cfg.get("default_collaborator", "Mantra34"))
        e_gcol.set_placeholder_text("Segunda cuenta colaboradora por defecto (ej: Mantra34)")

        b_save = Gtk.Button(label="💾  Guardar identidad Git y colaborador por defecto")
        b_save.add_css_class("gh-primary")
        b_save.set_halign(Gtk.Align.START)

        def save_id(_b):
            self.cfg["git_name"] = e_gname.get_text().strip() or "Andres Andrade"
            self.cfg["git_email"] = e_gmail.get_text().strip() or "andr3s.andrade.c@gmail.com"
            self.cfg["default_collaborator"] = e_gcol.get_text().strip().lstrip("@") or "Mantra34"
            save_json(CONFIG_FILE, self.cfg)
            run_capture(["git", "config", "--global", "user.name", self.cfg["git_name"]])
            run_capture(["git", "config", "--global", "user.email", self.cfg["git_email"]])
            if self.upload_collab_entry:
                self.upload_collab_entry.set_text(self.cfg["default_collaborator"])
            self.notify("GitHub Hub", f"Guardado · Colaborador por defecto: @{self.cfg['default_collaborator']}")

        b_save.connect("clicked", save_id)

        for lbl_txt, w in [
            ("Nombre en commits:", e_gname),
            ("Correo en commits:", e_gmail),
            ("Colaborador automático por defecto:", e_gcol),
        ]:
            ll = Gtk.Label(label=lbl_txt)
            ll.add_css_class("gh-muted")
            ll.set_xalign(0.0)
            gcard.append(ll)
            gcard.append(w)
        gcard.append(b_save)
        box.append(gcard)

        sc.set_child(box)
        return sc

    def render_accounts_list(self):
        if self.accounts_list_box is None:
            return
        ch = self.accounts_list_box.get_first_child()
        while ch is not None:
            nxt = ch.get_next_sibling()
            self.accounts_list_box.remove(ch)
            ch = nxt

        if not self.accounts:
            lbl = Gtk.Label(label="Ninguna cuenta conectada todavía. Haz clic abajo para iniciar sesión en el navegador.")
            lbl.add_css_class("gh-muted")
            lbl.set_xalign(0.0)
            self.accounts_list_box.append(lbl)
            return

        for acct in self.accounts:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            is_act = acct == self.active_account
            lbl = Gtk.Label(label=f"🐙  @{acct}" + ("   (Activa)" if is_act else ""))
            lbl.set_hexpand(True)
            lbl.set_xalign(0.0)
            row.append(lbl)
            if not is_act:
                b = Gtk.Button(label="Usar esta cuenta")
                b.add_css_class("gh-btn")
                b.connect("clicked", lambda _b, a=acct: self.switch_account(a))
                row.append(b)
            self.accounts_list_box.append(row)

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
        win.set_title("GitHub Hub — Multicuenta y Repositorios")
        win.set_default_size(1120, 740)
        win.add_css_class("gh-hub")
        self.win = win

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        # Top Bar with Account Switcher + Link Account + Refresh + Spinner
        topbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        topbar.add_css_class("gh-topbar")

        brand = Gtk.Label(label="🐙  GitHub Hub")
        brand.add_css_class("gh-brand")
        topbar.append(brand)

        badge = Gtk.Label(label="Cargando...")
        badge.add_css_class("gh-badge")
        self.acct_badge = badge
        topbar.append(badge)

        sp = SmallSpinner(size=20)
        self.spinner = sp
        topbar.append(sp)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        topbar.append(spacer)

        lbl_sw = Gtk.Label(label="Cuenta activa:")
        lbl_sw.add_css_class("gh-muted")
        topbar.append(lbl_sw)

        acct_dd = Gtk.DropDown.new_from_strings(["Cargando..."])
        self.acct_combo = acct_dd

        def on_acct_pick(dd, _pspec):
            if self._suppress_acct_change:
                return
            item = dd.get_selected_item()
            if item:
                self.switch_account(item.get_string())

        acct_dd.connect("notify::selected", on_acct_pick)
        topbar.append(acct_dd)

        btn_link = Gtk.Button(label="+ Enlazar cuenta")
        btn_link.add_css_class("gh-primary")
        btn_link.connect("clicked", lambda _b: self.launch_gh_login())
        topbar.append(btn_link)

        btn_ref = Gtk.Button(label="↻")
        btn_ref.add_css_class("gh-btn")
        btn_ref.set_tooltip_text("Recargar cuentas y repositorios")
        btn_ref.connect("clicked", lambda _b: self.refresh_github_state())
        topbar.append(btn_ref)
        root.append(topbar)

        # Body: Sidebar + Pages Stack
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        body.set_vexpand(True)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sidebar.add_css_class("gh-sidebar")
        sidebar.set_size_request(230, -1)

        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_transition_duration(120)
        stack.set_hexpand(True)
        stack.set_vexpand(True)
        self.stack = stack

        tabs = [
            ("repos", "📚   Mis Repositorios", self.build_repos_tab),
            ("upload", "⬆️   Subir / Sincronizar", self.build_upload_tab),
            ("create", "➕   Crear Repositorio", self.build_create_tab),
            ("accounts", "👤   Cuentas y Git", self.build_accounts_tab),
        ]

        for tid, label, builder in tabs:
            b = Gtk.Button(label=label)
            b.add_css_class("gh-nav")
            ch = b.get_child()
            if isinstance(ch, Gtk.Label):
                ch.set_xalign(0.0)
            b.connect("clicked", lambda _x, t=tid: self.switch_tab(t))
            sidebar.append(b)
            self.nav_btns[tid] = b
            stack.add_named(builder(), tid)

        body.append(sidebar)
        body.append(stack)
        root.append(body)

        self.switch_tab("repos")
        win.set_child(root)
        win.present()
        self.refresh_github_state()


if __name__ == "__main__":
    GitHubHubApp().run(None)
