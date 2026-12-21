# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec para Flowmodoro (onedir + windowed, Linux/Windows/macOS).

Uso:
    pyinstaller --noconfirm --clean packaging/Flowmodoro.spec
"""

import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent
ASSETS = ROOT / "assets"
VERSION = re.search(
    r'^__version__\s*=\s*"([^"]+)"',
    (ROOT / "flowmodoro.py").read_text(encoding="utf-8"),
    re.MULTILINE,
).group(1)

# La app solo usa QtCore, QtGui y QtWidgets. Todo lo demás de PyQt6 sobra.
EXCLUDES = [
    "PyQt6.Qt3DAnimation",
    "PyQt6.Qt3DCore",
    "PyQt6.Qt3DExtras",
    "PyQt6.Qt3DInput",
    "PyQt6.Qt3DLogic",
    "PyQt6.Qt3DRender",
    "PyQt6.QtBluetooth",
    "PyQt6.QtCharts",
    "PyQt6.QtDBus",
    "PyQt6.QtDataVisualization",
    "PyQt6.QtDesigner",
    "PyQt6.QtGraphs",
    "PyQt6.QtGraphsWidgets",
    "PyQt6.QtHelp",
    "PyQt6.QtHttpServer",
    "PyQt6.QtLocation",
    "PyQt6.QtMultimedia",
    "PyQt6.QtMultimediaWidgets",
    "PyQt6.QtNetwork",
    "PyQt6.QtNetworkAuth",
    "PyQt6.QtNfc",
    "PyQt6.QtOpcUa",
    "PyQt6.QtOpenGL",
    "PyQt6.QtOpenGLWidgets",
    "PyQt6.QtPdf",
    "PyQt6.QtPdfWidgets",
    "PyQt6.QtPositioning",
    "PyQt6.QtPrintSupport",
    "PyQt6.QtQml",
    "PyQt6.QtQuick",
    "PyQt6.QtQuick3D",
    "PyQt6.QtQuickControls2",
    "PyQt6.QtQuickWidgets",
    "PyQt6.QtRemoteObjects",
    "PyQt6.QtScxml",
    "PyQt6.QtSensors",
    "PyQt6.QtSerialBus",
    "PyQt6.QtSerialPort",
    "PyQt6.QtSpatialAudio",
    "PyQt6.QtSql",
    "PyQt6.QtStateMachine",
    "PyQt6.QtSvg",  # los iconos se cargan ya rasterizados (ICO/PNG/ICNS)
    "PyQt6.QtSvgWidgets",
    "PyQt6.QtTest",
    "PyQt6.QtTextToSpeech",
    "PyQt6.QtWebChannel",
    "PyQt6.QtWebEngineCore",
    "PyQt6.QtWebEngineQuick",
    "PyQt6.QtWebEngineWidgets",
    "PyQt6.QtWebSockets",
    "PyQt6.QtXml",
    "PyQt6.QtXmlPatterns",
    "tkinter",
    "pytest",
    "_pytest",
    "ruff",
]

# Recursos de ejecución: fuentes estáticas e iconos. El SVG y el iconset no
# se necesitan dentro del ejecutable.
datas = []
fonts_dir = ASSETS / "fonts"
if fonts_dir.is_dir():
    datas.append((str(fonts_dir), "assets/fonts"))
for name in (
    "flowmodoro.ico",
    "flowmodoro.icns",
    "flowmodoro-48.png",
    "flowmodoro-64.png",
    "flowmodoro-128.png",
    "flowmodoro-256.png",
):
    path = ASSETS / name
    if path.is_file():
        datas.append((str(path), "assets"))

hiddenimports = []
if sys.platform == "win32":
    # windows-toasts y winrt se importan solo en Windows. El hook propio de
    # winrt-runtime (entry point pyinstaller40) recoge las tablas .pywinrt.
    hiddenimports += [
        "windows_toasts",
        "winrt.windows.data.xml.dom",
        "winrt.windows.foundation",
        "winrt.windows.foundation.collections",
        "winrt.windows.ui.notifications",
    ]
    try:
        hiddenimports += collect_submodules("windows_toasts")
        hiddenimports += collect_submodules("winrt")
    except Exception:
        # Los hiddenimports explícitos anteriores siguen cubriendo lo esencial.
        pass
    hiddenimports = sorted(set(hiddenimports))

# El hook de PyQt6 recolecta TODOS los plugins de Qt disponibles en el sistema
# (en Linux Fedora eso incluye plugins de KDE/GTK, códecs de imagen y arrastra
# QtPdf/QtQuick/BreezeIcons). Nos quedamos solo con los necesarios.
def keep_plugin(dest):
    norm = dest.replace("\\", "/")
    if "/plugins/" not in norm:
        return True
    prefix, _, name = norm.rpartition("/")
    plugin_type = prefix.rsplit("/", 1)[-1]
    if sys.platform == "win32":
        return (plugin_type == "platforms" and name == "qwindows.dll") or (
            plugin_type == "imageformats" and name == "qico.dll"
        )
    if sys.platform == "darwin":
        return (plugin_type == "platforms" and name == "libqcocoa.dylib") or (
            plugin_type == "imageformats" and name in {"libqicns.dylib", "libqico.dylib"}
        )
    if plugin_type == "platforms":
        return name in {"libqxcb.so", "libqwayland.so", "libqoffscreen.so"}
    if plugin_type == "imageformats":
        return name == "libqico.so"
    if plugin_type == "xcbglintegrations":
        return name == "libqxcb-egl-integration.so"
    if plugin_type in (
        "wayland-decoration-client",
        "wayland-graphics-integration-client",
        "wayland-shell-integration",
    ):
        return True
    return False


def prune_binaries(binaries):
    filtered = [entry for entry in binaries if keep_plugin(entry[0])]
    if not sys.platform.startswith("linux"):
        return filtered

    # En Linux, tras quitar plugins, sus dependencias (KDE, GTK, códecs...)
    # seguirían en la lista. Conservamos solo el cierre de dependencias ELF
    # real de PyQt6, los plugins mantenidos y los módulos de la stdlib.
    from PyInstaller.depend import bindepend

    by_name = {}
    for entry in filtered:
        name = Path(entry[0].replace("\\", "/")).name
        by_name.setdefault(name, []).append(entry)

    roots = []
    for entry in filtered:
        dest = entry[0].replace("\\", "/")
        if dest.startswith("PyQt6/") or "/lib-dynload/" in dest or dest.startswith("libpython"):
            roots.append(entry)

    needed = set()
    queue = [(entry[1], entry[0]) for entry in roots]
    while queue:
        src, dest = queue.pop()
        if dest in needed:
            continue
        needed.add(dest)
        try:
            imports = bindepend.get_imports(src)
        except Exception:
            imports = set()
        for name, _fullpath in imports:
            for dep in by_name.get(name, []):
                if dep[0] not in needed:
                    queue.append((dep[1], dep[0]))

    return [entry for entry in filtered if entry[0] in needed]


icon_file = None
if sys.platform == "win32":
    icon_file = ASSETS / "flowmodoro.ico"
elif sys.platform == "darwin":
    icon_file = ASSETS / "flowmodoro.icns"
icon_arg = str(icon_file) if icon_file is not None and icon_file.is_file() else None

a = Analysis(
    [str(ROOT / "flowmodoro.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=0,
)
a.binaries = prune_binaries(a.binaries)
pyz = PYZ(a.pure)

exe_kwargs = {}
if icon_arg:
    exe_kwargs["icon"] = icon_arg
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Flowmodoro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    **exe_kwargs,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Flowmodoro",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Flowmodoro.app",
        icon=icon_arg,
        bundle_identifier="org.flowmodoro.app",
        info_plist={
            "NSHighResolutionCapable": True,
            "CFBundleDisplayName": "Flowmodoro",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
        },
    )
