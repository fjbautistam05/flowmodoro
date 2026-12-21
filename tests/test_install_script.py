from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
INSTALL = REPO / "packaging" / "linux" / "install.sh"

pytestmark = pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="install.sh solo aplica a Linux"
)


def _run_install(tmp_path: Path, *, optional_tools: bool):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    # PATH mínimo: solo las herramientas que necesita el script. Así se simula
    # de forma fiable un sistema sin notify-send/canberra ni cachés de escritorio.
    for name in ("dirname", "mkdir", "install", "cp", "rm", "chmod", "cat"):
        target = shutil.which(name)
        assert target, f"falta {name} en el entorno de test"
        (bindir / name).symlink_to(target)
    if optional_tools:
        for name in (
            "notify-send",
            "canberra-gtk-play",
            "update-desktop-database",
            "kbuildsycoca6",
        ):
            stub = bindir / name
            stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            stub.chmod(0o755)

    home = tmp_path / "home"
    home.mkdir()
    xdg = tmp_path / "xdg"
    xdg.mkdir()
    env = {
        "HOME": str(home),
        "XDG_DATA_HOME": str(xdg),
        "PATH": str(bindir),
        "FLOWMODORO_PYTHON": sys.executable,
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }
    result = subprocess.run(
        ["/bin/bash", str(INSTALL)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return result, home, xdg


def test_install_preflight_reports_missing_optional_tools(tmp_path):
    result, home, xdg = _run_install(tmp_path, optional_tools=False)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "[OK] python3" in output
    assert "[OK] PyQt6" in output
    assert "[AVISO] Falta notify-send: no se mostrarán notificaciones." in output
    assert "sudo dnf install libnotify" in output
    assert "sudo apt install libnotify-bin" in output
    assert "[AVISO] Falta canberra-gtk-play: no sonará el aviso." in output
    assert "sudo dnf install libcanberra-gtk3" in output
    assert "[INFO] update-desktop-database no está" in output
    assert "[INFO] kbuildsycoca6 no está" in output
    assert "Avisos de dependencias opcionales: 2" in output
    assert "instalado correctamente" in output

    installed = home / ".local/lib/flowmodoro/flowmodoro.py"
    assert installed.is_file()
    desktop = xdg / "applications/flowmodoro.desktop"
    assert desktop.is_file()
    desktop_text = desktop.read_text(encoding="utf-8")
    assert f'Exec="{sys.executable}" "{installed}"' in desktop_text
    # El instalador no crea ni toca el directorio de datos.
    assert not (xdg / "flowmodoro").exists()
    assert not (home / ".local/share/flowmodoro").exists()


def test_install_preflight_ok_with_optional_tools(tmp_path):
    result, home, xdg = _run_install(tmp_path, optional_tools=True)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "[AVISO]" not in output
    assert "[OK] notify-send" in output
    assert "[OK] canberra-gtk-play" in output
    assert "[OK] update-desktop-database" in output
    assert "[OK] kbuildsycoca6" in output
    assert "Dependencias comprobadas: todas disponibles." in output
    assert (home / ".local/lib/flowmodoro/flowmodoro.py").is_file()
    assert not (xdg / "flowmodoro").exists()
