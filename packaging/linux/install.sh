#!/usr/bin/env bash
# Instalador local de Flowmodoro para Linux/KDE (y otros escritorios freedesktop).
#
# - Instala el código en ~/.local/lib/flowmodoro (separado de los datos).
# - Instala el lanzador .desktop con Exec absoluto y los iconos.
# - Nunca toca ~/.local/share/flowmodoro/sessions.csv ni crea datos.
#
# Uso:
#   ./packaging/linux/install.sh            # usa python3 del sistema (con PyQt6)
#   ./packaging/linux/install.sh --venv     # crea/reutiliza un venv dedicado
#   FLOWMODORO_PYTHON=/ruta/python ./packaging/linux/install.sh

set -euo pipefail

APP_ID="flowmodoro"
APP_NAME="Flowmodoro"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd -P)"
CODE_DIR="${FLOWMODORO_CODE_DIR:-$HOME/.local/lib/flowmodoro}"

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
case "$DATA_HOME" in
  /*) ;;
  *) DATA_HOME="$HOME/.local/share" ;;
esac

APPS_DIR="$DATA_HOME/applications"
ICONS_DIR="$DATA_HOME/icons/hicolor"
DATA_DIR="$DATA_HOME/$APP_ID"
DESKTOP_FILE="$APPS_DIR/$APP_ID.desktop"

usage() {
  cat <<'EOF'
Uso: install.sh [--venv]

  --venv   Crea o reutiliza un entorno virtual dedicado en
           ~/.local/lib/flowmodoro/venv e instala PyQt6 solo dentro de él.
           No ejecuta pip global ni toca el Python del sistema.

Sin --venv se usa FLOWMODORO_PYTHON (si está definido) o python3 del sistema,
que debe tener PyQt6 (por ejemplo, el paquete python3-pyqt6 de Fedora).
EOF
}

USE_VENV=0
case "${1:-}" in
  "") ;;
  --venv) USE_VENV=1 ;;
  -h|--help) usage; exit 0 ;;
  *) echo "ERROR: opción no reconocida: $1" >&2; usage >&2; exit 2 ;;
esac
if [ "$#" -gt 1 ]; then
  echo "ERROR: demasiados argumentos" >&2
  usage >&2
  exit 2
fi

PYTHON_BIN="${FLOWMODORO_PYTHON:-}"
if [ -z "$PYTHON_BIN" ]; then
  if command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3)"
  else
    echo "ERROR: no se encontró python3 en PATH." >&2
    exit 1
  fi
fi
if [ ! -x "$PYTHON_BIN" ]; then
  RESOLVED="$(command -v -- "$PYTHON_BIN" 2>/dev/null || true)"
  PYTHON_BIN="$RESOLVED"
fi
case "$PYTHON_BIN" in
  /*) ;;
  *) echo "ERROR: no se pudo resolver un intérprete Python con ruta absoluta." >&2; exit 1 ;;
esac
if [ ! -x "$PYTHON_BIN" ]; then
  echo "ERROR: intérprete Python no ejecutable: $PYTHON_BIN" >&2
  exit 1
fi

has_pyqt6() {
  "$1" -c 'import PyQt6.QtWidgets' >/dev/null 2>&1
}

mkdir -p "$CODE_DIR"

if [ "$USE_VENV" -eq 1 ]; then
  VENV_DIR="$CODE_DIR/venv"
  if [ ! -x "$VENV_DIR/bin/python" ]; then
    echo "Creando entorno virtual dedicado en $VENV_DIR ..."
    if ! "$PYTHON_BIN" -m venv "$VENV_DIR"; then
      echo "ERROR: no se pudo crear el venv. En Fedora instala python3-virtualenv o python3 (con ensurepip)." >&2
      exit 1
    fi
  fi
  PYTHON_BIN="$VENV_DIR/bin/python"
  if ! has_pyqt6 "$PYTHON_BIN"; then
    echo "Instalando PyQt6 dentro del venv dedicado (no global) ..."
    "$PYTHON_BIN" -m pip install --disable-pip-version-check "PyQt6>=6.6,<7"
  fi
fi

if ! has_pyqt6 "$PYTHON_BIN"; then
  cat >&2 <<EOF
ERROR: PyQt6 no está disponible en $PYTHON_BIN.
No se ha instalado nada y no se ha tocado ningún dato.

Opciones sin usar 'pip install' global (compatible con PEP 668):
  1) Instala el paquete del sistema y repite este script:
       Fedora:         sudo dnf install python3-pyqt6
       Debian/Ubuntu:  sudo apt install python3-pyqt6
       Arch:           sudo pacman -S python-pyqt6
  2) Crea un entorno virtual dedicado (requiere python3-venv y conexión):
       ./packaging/linux/install.sh --venv
  3) Usa un Python que ya tenga PyQt6:
       FLOWMODORO_PYTHON=/ruta/a/python ./packaging/linux/install.sh
EOF
  exit 1
fi

PREFLIGHT_WARNINGS=0
print_preflight() {
  echo "Comprobación de dependencias:"
  echo "  [OK] python3: $PYTHON_BIN"
  echo "  [OK] PyQt6"
  if command -v notify-send >/dev/null 2>&1; then
    echo "  [OK] notify-send"
  else
    echo "  [AVISO] Falta notify-send: no se mostrarán notificaciones."
    echo "          Fedora: sudo dnf install libnotify"
    echo "          Debian/Ubuntu: sudo apt install libnotify-bin"
    PREFLIGHT_WARNINGS=$((PREFLIGHT_WARNINGS + 1))
  fi
  if command -v canberra-gtk-play >/dev/null 2>&1; then
    echo "  [OK] canberra-gtk-play"
  else
    echo "  [AVISO] Falta canberra-gtk-play: no sonará el aviso."
    echo "          Fedora: sudo dnf install libcanberra-gtk3"
    echo "          Debian/Ubuntu: instala el paquete que proporciona canberra-gtk-play"
    PREFLIGHT_WARNINGS=$((PREFLIGHT_WARNINGS + 1))
  fi
  for cache_tool in update-desktop-database kbuildsycoca6; do
    if command -v "$cache_tool" >/dev/null 2>&1; then
      echo "  [OK] $cache_tool"
    else
      echo "  [INFO] $cache_tool no está; se omitirá el refresco de caché."
    fi
  done
}
print_preflight

# Código y recursos, separados del directorio de datos.
install -m 0755 "$REPO_ROOT/flowmodoro.py" "$CODE_DIR/flowmodoro.py"
rm -rf "$CODE_DIR/assets"
cp -R "$REPO_ROOT/assets" "$CODE_DIR/assets"

# Iconos hicolor.
install -d "$ICONS_DIR/scalable/apps"
install -m 0644 "$REPO_ROOT/assets/flowmodoro.svg" "$ICONS_DIR/scalable/apps/flowmodoro.svg"
for size in 48 64 128 256; do
  install -d "$ICONS_DIR/${size}x${size}/apps"
  install -m 0644 "$REPO_ROOT/assets/flowmodoro-${size}.png" \
    "$ICONS_DIR/${size}x${size}/apps/flowmodoro.png"
done

# Lanzador con rutas absolutas (sin ~).
mkdir -p "$APPS_DIR"
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=$APP_NAME
GenericName=Enfoque y descanso
Comment=Cronómetro ciego de enfoque con descansos proporcionales
Exec="$PYTHON_BIN" "$CODE_DIR/flowmodoro.py"
Icon=$APP_ID
Terminal=false
Categories=Utility;
Keywords=focus;pomodoro;flowmodoro;descanso;cronometro;
StartupNotify=true
StartupWMClass=$APP_ID
SingleMainWindow=true
X-KDE-StartupNotify=true
EOF
chmod 0755 "$DESKTOP_FILE"

refresh_cache() {
  if command -v "$1" >/dev/null 2>&1; then
    "$@" >/dev/null 2>&1 || true
  fi
}
refresh_cache update-desktop-database "$APPS_DIR"
refresh_cache kbuildsycoca6 --noincremental

echo "$APP_NAME instalado correctamente:"
echo "  Código:   $CODE_DIR"
echo "  Python:   $PYTHON_BIN"
echo "  Lanzador: $DESKTOP_FILE"
echo "  Datos:    $DATA_DIR/sessions.csv (no modificado por el instalador)"
if [ "$PREFLIGHT_WARNINGS" -gt 0 ]; then
  echo "Avisos de dependencias opcionales: $PREFLIGHT_WARNINGS (revisa los mensajes [AVISO])."
else
  echo "Dependencias comprobadas: todas disponibles."
fi
