#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$HOME/ArchiLinux"
REPO_URL="https://github.com/andr3sandradec/ArchiLinux.git"

echo "=================================================="
echo "  Respaldo automático CachyOS + Niri -> GitHub"
echo "  Repo: $REPO_URL"
echo "=================================================="

mkdir -p "$REPO_DIR"
cd "$REPO_DIR"

if [ ! -d ".git" ]; then
    git init -b main
    git remote add origin "$REPO_URL"
else
    git remote set-url origin "$REPO_URL" 2>/dev/null || git remote add origin "$REPO_URL"
fi

# Ensure git identity exists locally inside this repo
if ! git config user.name >/dev/null 2>&1; then
    git config user.name "Andres Andrade"
fi
if ! git config user.email >/dev/null 2>&1; then
    git config user.email "andr3s.andrade.c@gmail.com"
fi

# Clean staging folders inside repo so deleted configs stay clean
rm -rf "$REPO_DIR/config" "$REPO_DIR/noctalia" "$REPO_DIR/system" "$REPO_DIR/packages" "$REPO_DIR/applications"
mkdir -p "$REPO_DIR/config/niri" \
         "$REPO_DIR/config/gtk-3.0" \
         "$REPO_DIR/noctalia/media-lyrics" \
         "$REPO_DIR/system" \
         "$REPO_DIR/packages" \
         "$REPO_DIR/applications"

echo "[1/5] Copiando configuración y scripts de Niri..."
rsync -a --delete \
    --exclude '__pycache__' \
    --exclude '*.pyc' \
    --exclude '*.tmp' \
    "$HOME/.config/niri/" "$REPO_DIR/config/niri/"

echo "[2/5] Copiando configuración de Noctalia y plugin de letras..."
[ -f "$HOME/.local/state/noctalia/settings.toml" ] && cp "$HOME/.local/state/noctalia/settings.toml" "$REPO_DIR/noctalia/settings.toml"
if [ -d "$HOME/.local/state/noctalia/plugins/materialized/community/media-lyrics" ]; then
    cp "$HOME/.local/state/noctalia/plugins/materialized/community/media-lyrics/overlay.luau" "$REPO_DIR/noctalia/media-lyrics/" 2>/dev/null || true
    cp "$HOME/.local/state/noctalia/plugins/materialized/community/media-lyrics/plugin.toml" "$REPO_DIR/noctalia/media-lyrics/" 2>/dev/null || true
fi

echo "[3/5] Copiando marcadores, accesos de apps y archivos del sistema..."
[ -f "$HOME/.config/gtk-3.0/bookmarks" ] && cp "$HOME/.config/gtk-3.0/bookmarks" "$REPO_DIR/config/gtk-3.0/bookmarks"
[ -f "$HOME/.local/share/applications/cachyos-settings.desktop" ] && cp "$HOME/.local/share/applications/cachyos-settings.desktop" "$REPO_DIR/applications/"
[ -f "$HOME/.local/share/applications/github-hub.desktop" ] && cp "$HOME/.local/share/applications/github-hub.desktop" "$REPO_DIR/applications/"
[ -f "/etc/keyd/default.conf" ] && cp "/etc/keyd/default.conf" "$REPO_DIR/system/keyd-default.conf" 2>/dev/null || true
[ -f "/etc/udev/rules.d/99-usb-name.rules" ] && cp "/etc/udev/rules.d/99-usb-name.rules" "$REPO_DIR/system/99-usb-name.rules" 2>/dev/null || true
[ -f "/etc/sddm.conf.d/autologin.conf" ] && cp "/etc/sddm.conf.d/autologin.conf" "$REPO_DIR/system/sddm-autologin.conf" 2>/dev/null || true

echo "[4/5] Guardando lista de paquetes instalados..."
pacman -Qqe > "$REPO_DIR/packages/pacman-explicit.txt" 2>/dev/null || true
pacman -Qqm > "$REPO_DIR/packages/aur-packages.txt" 2>/dev/null || true
flatpak list --app --columns=application > "$REPO_DIR/packages/flatpak-apps.txt" 2>/dev/null || true

cat > "$REPO_DIR/README.md" << 'EOF'
# ArchiLinux — Dotfiles CachyOS + Niri + Noctalia (Tema Carmesí)

Respaldo completo de mi entorno personalizado de **CachyOS Linux** con **Niri (Wayland)**, **Noctalia Shell** y utilidades GTK4 hechas a medida.

## Qué incluye este repositorio
- `config/niri/` — Configuración completa de Niri (`display.kdl`, `keybinds.kdl`, `rules.kdl`, `autostart.kdl`, `misc.kdl`) y todos los scripts personalizados:
  - `desktop_icons.py`: Iconos en el escritorio con selección múltiple (caja de arrastre + `Shift + Clic`), menú estilo Windows 11, cuadrícula reactiva carmesí y evitación de widgets.
  - `start_menu.py`: Menú Inicio estilo Windows (`Tecla Windows` / `Super + Espacio`) con buscador de apps + Steam, clic derecho para añadir al escritorio, botón de Configuración y opciones de Energía/Sesión.
  - `settings_app.py`: Panel de Configuración general estilo Windows 11 (`Super + I`).
  - `window_menu.py`: Menú flotante universal de ventanas (`Alt + Clic derecho`) justo debajo del cursor.
  - `ps5_notifications.py` & `notif_customizer.py`: Notificaciones estilo PlayStation 5 con soporte para GIFs, imágenes, sonidos y eventos personalizados.
  - `audio_line.py`: Línea reactiva carmesí encima de la barra de tareas.
  - `wallpaper_picker.py`: Selector de fondos animados de Steam Wallpaper Engine (`Super + Shift + W`).
  - `lyrics_editor.py`: Editor para la isla superior de letras de canciones.
  - `minimize.py`: Minimizado por monitor (`Super + N` / `Super + MouseBack`), maximizado flotante (`Super + M` / `F`) y pantalla completa real (`F11`).
  - `sync_github.sh`: Script de respaldo y sincronización en 1 clic hacia este repositorio.
- `noctalia/` — `settings.toml` y versión personalizada del plugin `media-lyrics` (isla superior carmesí + modo Metal/Rock).
- `system/` — Reglas de `keyd` (tecla Windows), `udev` (etiquetas USB) y `sddm` (autologin).
- `packages/` — Listas de paquetes explícitos de `pacman`, AUR y `flatpak`.

## Restaurar en una instalación nueva
```bash
chmod +x restore.sh
./restore.sh
```
EOF

cat > "$REPO_DIR/restore.sh" << 'EOF'
#!/usr/bin/env bash
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$HOME/.config/niri" "$HOME/.config/gtk-3.0" "$HOME/.local/state/noctalia" "$HOME/.local/share/applications"
rsync -a "$REPO_DIR/config/niri/" "$HOME/.config/niri/"
chmod +x "$HOME/.config/niri/scripts/"*.py "$HOME/.config/niri/scripts/"*.sh 2>/dev/null || true
[ -f "$REPO_DIR/config/gtk-3.0/bookmarks" ] && cp "$REPO_DIR/config/gtk-3.0/bookmarks" "$HOME/.config/gtk-3.0/bookmarks"
[ -f "$REPO_DIR/noctalia/settings.toml" ] && cp "$REPO_DIR/noctalia/settings.toml" "$HOME/.local/state/noctalia/settings.toml"
[ -f "$REPO_DIR/applications/cachyos-settings.desktop" ] && cp "$REPO_DIR/applications/cachyos-settings.desktop" "$HOME/.local/share/applications/"

echo "Configuración de usuario restaurada. Para instalar los paquetes:"
echo "  paru -S --needed - < packages/pacman-explicit.txt"
EOF
chmod +x "$REPO_DIR/restore.sh"

cat > "$REPO_DIR/.gitignore" << 'EOF'
__pycache__/
*.pyc
*.tmp
.DS_Store
EOF

echo "[5/5] Guardando commit y sincronizando con GitHub..."
git add -A

if git diff --cached --quiet; then
    echo "No hay cambios nuevos para guardar en el commit local."
else
    STAMP="$(date '+%Y-%m-%d %H:%M')"
    git commit -m "Backup CachyOS + Niri ($STAMP)"
fi

if gh auth status >/dev/null 2>&1; then
    gh auth setup-git >/dev/null 2>&1 || true
    git pull --rebase origin main 2>/dev/null || true
    git push -u origin main
    gh api -X PUT repos/andr3sandradec/ArchiLinux/collaborators/Mantra34 -f permission=push >/dev/null 2>&1 || true
    echo ""
    echo "✅ ¡Listo! Todos tus cambios se subieron correctamente a:"
    echo "   $REPO_URL (y colaboración enviada a @Mantra34)"
else
    echo ""
    echo "✅ Respaldo guardado localmente en: $REPO_DIR"
    echo "⚠️  Aún no has iniciado sesión en GitHub en este PC."
    echo "   Ejecuta primero:  gh auth login"
    echo "   y vuelve a ejecutar este respaldo para subirlo a $REPO_URL"
    exit 2
fi
