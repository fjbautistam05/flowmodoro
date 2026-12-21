# Flowmodoro

Cronómetro ciego de enfoque con descansos proporcionales, minimalista y local.
Interfaz oscura inspirada en Tokyo Night, ventana fija de 360×420 px, cero
telemetría y cero conexión a red en tiempo de ejecución.

![Flowmodoro en estado Listo](docs/screenshots/01_listo.png)

| En flujo | Pausa sugerida | Descanso |
|---|---|---|
| ![En flujo](docs/screenshots/02_en_flujo_ciego.png) | ![Pausa sugerida](docs/screenshots/04_pausa_sugerida.png) | ![Descanso](docs/screenshots/05_descanso.png) |

## Cómo funciona

1. **Listo:** eliges la proporción del descanso (`1/5` por defecto, `1/4` o
   `1/3`), ves los minutos enfocados hoy y pulsas `Iniciar`.
2. **En foco:** cronómetro ciego. No se muestra el tiempo, solo un anillo que
   respira con el texto `En flujo`. `Ver tiempo` lo muestra durante 3 segundos
   y se vuelve a ocultar solo. `Parar` guarda el bloque en el CSV.
3. **Pausa sugerida:** muestra `Trabajaste X min → Descanso sugerido: Y min`,
   con `Y = max(1, round(X / divisor))`. Puedes iniciar el descanso o saltarlo.
4. **Descanso:** cuenta atrás visible con un anillo que se vacía. Al llegar a 0
   vuelve a Listo y lanza una notificación y un sonido.

La ventana nunca se marca como "siempre encima" ni se eleva al terminar el
descanso: si cambias a otra ventana, Flowmodoro se queda detrás.

## Instalación

### Windows 10/11 (x64)

En GitHub Releases descarga y ejecuta `Flowmodoro-Setup-1.0.1.exe`.

- Instalación por usuario en `%LOCALAPPDATA%\Programs\Flowmodoro`, sin
  privilegios de administrador.
- Crea acceso directo en el Menú Inicio y, opcionalmente, en el Escritorio.
- El instalador **no** crea ningún acceso directo de `--test`.
- El ejecutable no está firmado: Windows SmartScreen puede mostrar un aviso la
  primera vez. Pulsa **Más información → Ejecutar de todas formas** (o compila
  tu propia versión con el spec incluido).

También se publica `Flowmodoro-1.0.1-windows-portable.zip`. Descomprímelo
completo y ejecuta `Flowmodoro.exe`. El ZIP incluye un archivo marcador
`portable`; en ese modo los datos se guardan junto al ejecutable.

Notificaciones en Windows: se usa [`windows-toasts`](https://pypi.org/project/windows-toasts/)
1.4.0 (dependencia condicional solo para `win32`). El toast va silencioso y el
único sonido lo reproduce `winsound` con `SystemAsterisk` en modo asíncrono.
No se deja ningún icono persistente en la bandeja del sistema.

### Linux / KDE Plasma

En GitHub Releases descarga `flowmodoro-1.0.1-linux.tar.gz` y ejecuta:

```bash
tar -xzf flowmodoro-1.0.1-linux.tar.gz
cd flowmodoro-1.0.1-linux
./packaging/linux/install.sh
```

También puedes hacerlo desde un clon del repositorio. El instalador comprueba
las dependencias antes de copiar nada:

| Dependencia | Tipo | Fedora | Debian/Ubuntu |
|---|---|---|---|
| Python ≥ 3.11 + PyQt6 | Obligatoria | `sudo dnf install python3-pyqt6` | `sudo apt install python3-pyqt6` |
| `notify-send` | Opcional (notificaciones) | `sudo dnf install libnotify` | `sudo apt install libnotify-bin` |
| `canberra-gtk-play` | Opcional (sonido) | `sudo dnf install libcanberra-gtk3` | paquete que proporcione `canberra-gtk-play` |
| `update-desktop-database`, `kbuildsycoca6` | Opcional (caché) | se omiten si faltan | se omiten si faltan |

Si falta PyQt6, el script se detiene sin modificar nada y muestra las opciones.
Si solo falta una herramienta opcional, muestra `[AVISO]` con el comando
recomendado y continúa; la app funciona, pero sin notificación o sin sonido
según el caso.

El instalador:

- Copia el código y los recursos a `~/.local/lib/flowmodoro/`, separados de los
  datos.
- Instala el lanzador `~/.local/share/applications/flowmodoro.desktop` con
  `Exec` absoluto y los iconos en `~/.local/share/icons/hicolor/`.
- Refresca `update-desktop-database` y `kbuildsycoca6` si existen.
- **Nunca toca** `~/.local/share/flowmodoro/sessions.csv` ni crea el directorio
  de datos.

Si no hay PyQt6 en el Python del sistema, el script no ejecuta `pip install`
global (compatible con PEP 668): muestra las opciones o puedes pedirle un
entorno virtual dedicado:

```bash
./packaging/linux/install.sh --venv
```

También puedes indicar otro intérprete que ya tenga PyQt6:

```bash
FLOWMODORO_PYTHON=/ruta/a/python ./packaging/linux/install.sh
```

En Linux/KDE se mantienen `notify-send -u critical` y
`canberra-gtk-play -i complete`; si faltan, el fallo es silencioso.

### macOS (Apple Silicon, build sin firmar)

Desde el código fuente:

```bash
python3 -m pip install "PyQt6>=6.6,<7"
python3 flowmodoro.py
```

El workflow opcional `macos.yml` genera `Flowmodoro.app` en `macos-latest` y,
si la Release ya existe, adjunta el ZIP (`Flowmodoro-1.0.1-macos-arm64.zip` o
`...-x86_64.zip`, según `uname -m`). Los runners macOS ARM64 de GitHub pueden
sufrir escasez de capacidad; por eso este workflow es independiente y **nunca
bloquea** la publicación de Windows/Linux. Si no llega a ejecutarse, el ZIP
queda como artifact del workflow o puede compilarse desde el código fuente. La
app **no está firmada ni notarizada**:

- Gatekeeper: clic derecho sobre `Flowmodoro.app` → **Abrir** la primera vez.
- Las notificaciones usan `osascript` (`display notification`) y el sonido
  `afplay /System/Library/Sounds/Glass.aiff`. macOS puede mostrar la
  notificación atribuida a **Script Editor**; es una limitación de `osascript`
  en apps sin firma.
- Un build ARM64 no funciona en Macs Intel. Para Intel hay que ejecutar el
  workflow en un runner macOS x86_64 o desde el código fuente.

## Línea de comandos

```text
flowmodoro [--test] [--version] [--help]
```

- `--test`: escala el reloj ×60 (1 segundo real = 1 minuto lógico). Un bloque
  de 1 segundo equivale a 1 minuto y un descanso de 1 minuto dura 1 segundo.
  Las filas guardadas se marcan con `test=1` en el CSV y **no cuentan** para el
  total diario en modo normal. En la interfaz aparece la insignia `PRUEBA ×60`.
- `--version`: muestra `flowmodoro 1.0.1`.
- `--help`: muestra la ayuda.

Ejemplos:

```bash
# Linux (instalación del script)
/usr/bin/python3 ~/.local/lib/flowmodoro/flowmodoro.py --test
# Linux si se instaló con --venv
~/.local/lib/flowmodoro/venv/bin/python ~/.local/lib/flowmodoro/flowmodoro.py --test

# Windows PowerShell (instalador)
& "$env:LOCALAPPDATA\Programs\Flowmodoro\Flowmodoro.exe" --test
& "$env:LOCALAPPDATA\Programs\Flowmodoro\Flowmodoro.exe" --version
```

El ejecutable de Windows es `--windowed` (sin consola). Si `--version`,
`--help` o un error de argumentos se ejecutan sin consola, el texto se muestra
en un cuadro de diálogo `QMessageBox` en lugar de fallar al escribir en
`stdout`/`stderr`.

## Datos y privacidad

Prioridad para elegir el directorio de datos:

1. Variable de entorno `FLOWMODORO_DATA_DIR` (si está definida y no vacía).
2. **Modo portable:** archivo `portable` o `sessions.csv` junto al ejecutable
   (PyInstaller) o al script fuente.
3. Directorio estándar:

| Sistema | Directorio |
|---|---|
| Linux | `$XDG_DATA_HOME/flowmodoro` si es una ruta absoluta; si no, `~/.local/share/flowmodoro` |
| Windows | `%APPDATA%\flowmodoro` (si falta, `%USERPROFILE%\AppData\Roaming\flowmodoro`) |
| macOS | `~/Library/Application Support/flowmodoro` |

El historial está en `sessions.csv`, en UTF-8 y con saltos de línea `\n`
también en Windows:

```csv
date,started_at,ended_at,focus_seconds,focus_minutes,rest_ratio,rest_minutes,test
2026-12-21,2026-12-21T18:57:35+01:00,2026-12-21T18:57:37+01:00,1800,30,1/5,6,0
```

Las filas con `test=1` se excluyen del total diario normal. No hay telemetría,
cuentas, anuncios ni peticiones de red en tiempo de ejecución.

## Desarrollo

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements-dev.txt

QT_QPA_PLATFORM=offscreen pytest
ruff check .
```

- `flowmodoro.py` contiene toda la lógica de la aplicación (un solo archivo).
- `tests/` usa `pytest`, `tmp_path` y servicios simulados; nunca toca datos
  reales ni requiere pantalla.
- `assets/fonts/` incluye Noto Sans y JetBrains Mono en TTF estáticos (sin
  `fvar`) con sus licencias OFL.
- `scripts/build_icons.py` regenera PNG, ICO multirresolución, iconset e ICNS a
  partir de `assets/flowmodoro.svg` (requiere Pillow e `icnsutil`).

La versión tiene una única fuente de verdad: `__version__` en `flowmodoro.py`.
`pyproject.toml` la lee dinámicamente y el workflow de release aborta si el tag
`vX.Y.Z` no coincide.

## Empaquetado

```bash
# Linux/macOS (onedir)
pyinstaller --noconfirm --clean packaging/Flowmodoro.spec

# Windows: PyInstaller + Inno Setup 6
pyinstaller --noconfirm --clean packaging\Flowmodoro.spec
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DMyAppVersion=1.0.1 packaging\windows\Flowmodoro.iss
```

- `packaging/Flowmodoro.spec`: modo onedir + windowed, icono, fuentes y assets;
  excluye los módulos de PyQt6 que la app no usa.
- `packaging/windows/Flowmodoro.iss`: instalador por usuario, `CloseApplications=yes`,
  desinstalador estándar, acceso directo opcional en Escritorio y ninguno de
  `--test`.
- `.github/workflows/ci.yml`: matriz ligera en push normal y completa
  (Ubuntu/Windows/macOS × Python 3.12/3.13) en pull requests y tags `v*`. Los
  jobs de macOS son no bloqueantes por la capacidad variable de esos runners.
- `.github/workflows/release.yml`: valida el tag, ejecuta tests, compila el
  instalador y ZIP portable de Windows y el tarball Linux con `install.sh`,
  genera SHA-256 y crea la Release sin esperar a macOS.
- `.github/workflows/macos.yml`: workflow opcional e independiente para el
  `.app` sin firmar; si termina bien, adjunta su ZIP y checksum a la Release.

## Licencia y créditos

- Código: [MIT](LICENSE).
- Fuentes: Noto Sans y JetBrains Mono bajo SIL Open Font License 1.1; consulta
  `assets/fonts/OFL-NotoSans.txt` y `assets/fonts/OFL-JetBrainsMono.txt`.
- Paleta de colores inspirada en Tokyo Night.
- Logo e iconos: diseño geométrico propio incluido en `assets/`.
