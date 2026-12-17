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
