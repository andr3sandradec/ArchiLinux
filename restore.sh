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
