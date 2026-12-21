#!/usr/bin/env python3
"""Genera los iconos de Flowmodoro a partir de assets/flowmodoro.svg.

Requiere las dependencias de desarrollo (PyQt6, Pillow e icnsutil):
    python scripts/build_icons.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from icnsutil import IcnsFile  # noqa: E402
from PIL import Image  # noqa: E402
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QImage, QPainter  # noqa: E402
from PyQt6.QtSvg import QSvgRenderer  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SVG = ASSETS / "flowmodoro.svg"
ICONSET = ASSETS / "flowmodoro.iconset"

ICONSET_FILES = {
    "icon_16x16.png": 16,
    "icon_16x16@2x.png": 32,
    "icon_32x32.png": 32,
    "icon_32x32@2x.png": 64,
    "icon_128x128.png": 128,
    "icon_128x128@2x.png": 256,
    "icon_256x256.png": 256,
    "icon_256x256@2x.png": 512,
    "icon_512x512.png": 512,
    "icon_512x512@2x.png": 1024,
}

ICNS_MAP = {
    "icp4": "icon_16x16.png",
    "ic11": "icon_16x16@2x.png",
    "icp5": "icon_32x32.png",
    "ic12": "icon_32x32@2x.png",
    "icp6": "_icon_64x64.png",
    "ic07": "icon_128x128.png",
    "ic13": "icon_128x128@2x.png",
    "ic08": "icon_256x256.png",
    "ic14": "icon_256x256@2x.png",
    "ic09": "icon_512x512.png",
    "ic10": "icon_512x512@2x.png",
}


def render_png(renderer: QSvgRenderer, size: int, target: Path) -> None:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(painter)
    painter.end()
    target.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(target), "PNG"):
        raise RuntimeError(f"No se pudo guardar {target}")


def main() -> int:
    app = QApplication.instance() or QApplication([sys.argv[0]])  # noqa: F841
    renderer = QSvgRenderer(str(SVG))
    if not renderer.isValid():
        raise SystemExit(f"SVG inválido: {SVG}")

    # PNGs para Linux, macOS y icono de ventana.
    for size in (48, 64, 128, 256):
        render_png(renderer, size, ASSETS / f"flowmodoro-{size}.png")

    # Iconset completo (incluye tamaños Retina) para iconutil en macOS.
    ICONSET.mkdir(parents=True, exist_ok=True)
    for filename, size in ICONSET_FILES.items():
        render_png(renderer, size, ICONSET / filename)
    placeholder = ICONSET / ICNS_MAP["icp6"]
    render_png(renderer, 64, placeholder)

    # ICO multirresolución para Windows (16..256 px).
    ico_source = Image.open(ASSETS / "flowmodoro-256.png").convert("RGBA")
    ico_source.save(
        ASSETS / "flowmodoro.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    # ICNS válido generado en Linux (CI/macOS puede regenerarlo con iconutil).
    icns = IcnsFile()
    for key, filename in ICNS_MAP.items():
        icns.add_media(key, file=str(ICONSET / filename))
    icns.write(str(ASSETS / "flowmodoro.icns"))
    placeholder.unlink()

    print("Iconos generados en", ASSETS)
    for path in sorted(ASSETS.glob("flowmodoro.*")):
        print(f"  {path.name}: {path.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
