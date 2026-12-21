#!/usr/bin/env python3
"""Flowmodoro minimalista y multiplataforma (Linux/KDE, Windows y macOS).

Toda la lógica de la aplicación vive en este único archivo Python + PyQt6.

Estados:
  Listo -> En foco (cronómetro ciego) -> Pausa sugerida -> Descanso -> Listo

La ventana nunca se marca como "siempre encima" ni se eleva mediante código:
si el usuario cambia a otra ventana, Flowmodoro permanece detrás.

Flag --test:
  Escala el reloj x60 (1 segundo real = 1 minuto lógico) para poder probar
  el ciclo completo y la notificación sin esperar.
"""

from __future__ import annotations

__version__ = "1.0.0"

import argparse
import csv
import io
import math
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

APP_NAME = "Flowmodoro"
APP_ID = "flowmodoro"

WINDOW_WIDTH = 360
WINDOW_HEIGHT = 420
TICK_MS = 33
PEEK_SECONDS = 3.0
TEST_TIME_SCALE = 60.0

BREAK_TITLE = "Descanso terminado"
BREAK_BODY = "Tu descanso ha terminado. Vuelve al enfoque."

# Paleta Tokyo Night (sobria, tema oscuro).
BG = "#1a1b26"
BG_DEEP = "#16161e"
SURFACE = "#24283b"
SURFACE_ALT = "#2f3549"
BORDER = "#30364f"
TEXT = "#c0caf5"
TEXT_MUTED = "#7f87b2"
TEXT_FAINT = "#565f89"
BLUE = "#7aa2f7"
CYAN = "#7dcfff"
PURPLE = "#bb9af7"
GREEN = "#9ece6a"
ORANGE = "#e0af68"
RED = "#f7768e"

# Fallbacks de fuentes por plataforma. Las fuentes empaquetadas (Noto Sans y
# JetBrains Mono) se cargan antes de resolver estos nombres.
SANS_CANDIDATES = (
    "Noto Sans",
    "Segoe UI",
    "SF Pro",
    "Helvetica Neue",
    "Cantarell",
    "DejaVu Sans",
)
MONO_CANDIDATES = (
    "JetBrains Mono",
    "Cascadia Mono",
    "Consolas",
    "SF Mono",
    "Menlo",
    "DejaVu Sans Mono",
)

CSV_FIELDS = [
    "date",
    "started_at",
    "ended_at",
    "focus_seconds",
    "focus_minutes",
    "rest_ratio",
    "rest_minutes",
    "test",
]


# ---------------------------------------------------------------------------
# Rutas multiplataforma, modo portable y recursos
# ---------------------------------------------------------------------------


def application_dir() -> Path:
    """Directorio de la app: carpeta del .exe congelado o del script fuente.

    En PyInstaller onedir el ejecutable está en la raíz de la distribución y
    los recursos internos en _internal (o _MEIPASS); el modo portable debe
    detectarse junto al ejecutable, no dentro de _internal.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(*parts: str) -> Path:
    """Ruta a un recurso, tanto desde el repo como dentro de PyInstaller."""
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(meipass).joinpath(*parts)
    return Path(__file__).resolve().parent.joinpath(*parts)


def default_data_dir(
    env: Mapping[str, str] | None = None,
    *,
    platform_name: str | None = None,
    home: Path | None = None,
    base_dir: Path | None = None,
) -> Path:
    """Directorio de datos con prioridad estricta:

    1. FLOWMODORO_DATA_DIR (definida y no vacía).
    2. Modo portable real: archivo ``portable`` o ``sessions.csv`` junto al
       ejecutable/script.
    3. Directorio estándar del sistema operativo.
    """
    env = os.environ if env is None else env
    platform_name = sys.platform if platform_name is None else platform_name
    home = Path.home() if home is None else Path(home)

    override = env.get("FLOWMODORO_DATA_DIR")
    if override:
        return Path(override).expanduser()

    app_dir = application_dir() if base_dir is None else Path(base_dir)
    if (app_dir / "portable").is_file() or (app_dir / "sessions.csv").is_file():
        return app_dir

    if platform_name == "win32":
        appdata = env.get("APPDATA")
        base = Path(appdata) if appdata else home / "AppData" / "Roaming"
        return base / APP_ID
    if platform_name == "darwin":
        return home / "Library" / "Application Support" / APP_ID

    # Linux y otros POSIX: XDG_DATA_HOME solo si es absoluto y no está vacío.
    xdg = env.get("XDG_DATA_HOME")
    if xdg and os.path.isabs(xdg):
        return Path(xdg) / APP_ID
    return home / ".local" / "share" / APP_ID


# ---------------------------------------------------------------------------
# Lógica pura (fácil de probar)
# ---------------------------------------------------------------------------


def suggested_break_minutes(focus_minutes: int, ratio_denominator: int) -> int:
    """Descanso sugerido: max(1, round(minutos / divisor))."""
    return max(1, round(focus_minutes / ratio_denominator))


def focus_minutes_from_seconds(seconds: float) -> int:
    """Minutos trabajados mostrados al usuario (mínimo 1)."""
    return max(1, round(seconds / 60.0))


def format_clock(seconds: float) -> str:
    """Formatea segundos como MM:SS (los minutos pueden superar 99)."""
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


def append_session(
    path: Path,
    *,
    started_at: datetime,
    ended_at: datetime,
    focus_seconds: int,
    focus_minutes: int,
    ratio_denominator: int,
    rest_minutes: int,
    test_mode: bool = False,
) -> None:
    """Añade un bloque enfocado al CSV, creando cabecera si hace falta.

    Todos los archivos se abren con UTF-8 y newline="" para evitar problemas
    de cp1252 o de líneas \r\r\n en Windows. Las filas de --test se marcan
    con test=1 para no ensuciar el total real.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_header = not path.exists() or path.stat().st_size == 0
    needs_newline = False
    if not needs_header:
        with path.open("rb") as raw:
            raw.seek(-1, os.SEEK_END)
            needs_newline = raw.read(1) not in (b"\n", b"\r")

    with path.open("a", encoding="utf-8", newline="") as handle:
        if needs_newline:
            handle.write("\n")
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, lineterminator="\n")
        if needs_header:
            writer.writeheader()
        writer.writerow(
            {
                "date": ended_at.date().isoformat(),
                "started_at": started_at.isoformat(timespec="seconds"),
                "ended_at": ended_at.isoformat(timespec="seconds"),
                "focus_seconds": int(focus_seconds),
                "focus_minutes": int(focus_minutes),
                "rest_ratio": f"1/{int(ratio_denominator)}",
                "rest_minutes": int(rest_minutes),
                "test": "1" if test_mode else "0",
            }
        )


def total_focus_seconds_for_date(
    path: Path, date_str: str, *, include_test: bool = False
) -> int:
    """Suma focus_seconds del día indicado; ignora filas rotas.

    Por defecto excluye las filas marcadas como test=1. En modo --test se
    llama con include_test=True para poder ver el total de la propia prueba.
    """
    path = Path(path)
    if not path.is_file():
        return 0
    total = 0
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if (row.get("date") or "").strip() != date_str:
                    continue
                if not include_test and (row.get("test") or "0").strip() == "1":
                    continue
                try:
                    seconds = int(float((row.get("focus_seconds") or "").strip()))
                except (TypeError, ValueError):
                    continue
                if seconds > 0:
                    total += seconds
    except OSError:
        return 0
    return total


def today_focus_minutes(
    path: Path, now: datetime | None = None, *, include_test: bool = False
) -> int:
    now = now or datetime.now().astimezone()
    seconds = total_focus_seconds_for_date(
        path, now.date().isoformat(), include_test=include_test
    )
    return max(0, round(seconds / 60.0))


# ---------------------------------------------------------------------------
# Procesos auxiliares, notificación, sonido y recursos del sistema
# ---------------------------------------------------------------------------


def _child_process_env() -> dict[str, str] | None:
    """Entorno para comandos del sistema lanzados desde un binario congelado.

    En Linux/POSIX, el bootloader de PyInstaller antepone el directorio de
    librerías del bundle a LD_LIBRARY_PATH y guarda el valor original en
    LD_LIBRARY_PATH_ORIG. Los comandos externos (notify-send, canberra-gtk-play,
    osascript, afplay...) no deben cargar las librerías empaquetadas de Qt/GLib.

    Devuelve None cuando no se está congelado (se hereda el entorno tal cual).
    Congelado: restaura LD_LIBRARY_PATH_ORIG si existe y no está vacío; en caso
    contrario elimina LD_LIBRARY_PATH del entorno del subproceso.
    """
    if not getattr(sys, "frozen", False) or sys.platform == "win32":
        return None
    env = os.environ.copy()
    original = env.get("LD_LIBRARY_PATH_ORIG", "")
    if original:
        env["LD_LIBRARY_PATH"] = original
    else:
        env.pop("LD_LIBRARY_PATH", None)
    return env


def _spawn_silently(args: list[str]) -> bool:
    """Lanza un proceso auxiliar sin bloquear y sin ruido en consola.

    start_new_session solo se pasa en POSIX; en Windows Popen no lo admite.
    En binarios congelados se sanea LD_LIBRARY_PATH para los comandos del
    sistema (ver _child_process_env).
    """
    kwargs: dict[str, object] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "posix":
        kwargs["start_new_session"] = True
    env = _child_process_env()
    if env is not None:
        kwargs["env"] = env
    try:
        subprocess.Popen(args, **kwargs)
        return True
    except (OSError, ValueError):
        return False


def _applescript_string(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _available_family(candidates: tuple[str, ...], fallback: str) -> str:
    families = set(QFontDatabase.families())
    for candidate in candidates:
        if candidate in families:
            return candidate
    return fallback


def _tracked_font(
    label: QLabel, pixel_size: int, weight: QFont.Weight, spacing: float
) -> None:
    font = label.font()
    font.setPixelSize(pixel_size)
    font.setWeight(weight)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    label.setFont(font)


def _draw_fallback_icon() -> QIcon:
    """Icono vectorial de respaldo si no hay ningún recurso de icono utilizable."""
    icon = QIcon()
    for size in (32, 64, 128, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        s = float(size)
        margin = s * 0.06
        radius_bg = s * 0.23
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(BG_DEEP))
        painter.drawRoundedRect(
            QRectF(margin, margin, s - 2 * margin, s - 2 * margin), radius_bg, radius_bg
        )

        center = QPointF(s / 2.0, s / 2.0)
        ring_radius = s * 0.285
        ring_width = max(2.0, s * 0.085)
        arc_rect = QRectF(
            center.x() - ring_radius,
            center.y() - ring_radius,
            2 * ring_radius,
            2 * ring_radius,
        )

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(
                QColor(SURFACE_ALT),
                ring_width,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        )
        painter.drawEllipse(center, ring_radius, ring_radius)

        gradient = QLinearGradient(
            center.x() - ring_radius,
            center.y() - ring_radius,
            center.x() + ring_radius,
            center.y() + ring_radius,
        )
        gradient.setColorAt(0.0, QColor(BLUE))
        gradient.setColorAt(1.0, QColor(PURPLE))
        painter.setPen(
            QPen(
                QBrush(gradient),
                ring_width,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        )
        painter.drawArc(arc_rect, 90 * 16, -255 * 16)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(BLUE))
        painter.drawEllipse(center, s * 0.065, s * 0.065)
        painter.end()
        icon.addPixmap(pixmap)
    return icon


class PlatformServices:
    """Integración con el sistema operativo (notificación, sonido, fuentes, icono).

    Los imports específicos de Windows (winsound, windows_toasts) se hacen
    exclusivamente dentro de if sys.platform == "win32" y en tiempo de uso.
    Cualquier fallo de una API o binario ausente se traduce en fallo silencioso.
    """

    FONT_FILES = (
        "NotoSans-Regular.ttf",
        "NotoSans-Medium.ttf",
        "NotoSans-SemiBold.ttf",
        "NotoSans-Bold.ttf",
        "JetBrainsMono-Regular.ttf",
        "JetBrainsMono-Medium.ttf",
        "JetBrainsMono-SemiBold.ttf",
        "JetBrainsMono-Bold.ttf",
    )

    def __init__(self, *, platform_name: str | None = None) -> None:
        self.platform = sys.platform if platform_name is None else platform_name
        self.loaded_fonts: list[str] = []
        self._toaster = None

    # -- Fuentes e iconos ---------------------------------------------------

    def load_fonts(self) -> list[str]:
        """Carga las fuentes empaquetadas. Debe llamarse tras crear QApplication."""
        if QApplication.instance() is None:
            return []
        loaded: list[str] = []
        for filename in self.FONT_FILES:
            path = resource_path("assets", "fonts", filename)
            if not path.is_file():
                continue
            font_id = QFontDatabase.addApplicationFont(str(path))
            if font_id != -1:
                loaded.append(filename)
        self.loaded_fonts = loaded
        return loaded

    def app_icon(self) -> QIcon:
        """Icono según plataforma; nunca usa fromTheme en Windows."""
        if self.platform == "win32":
            ico = resource_path("assets", "flowmodoro.ico")
            if ico.is_file():
                icon = QIcon(str(ico))
                if not icon.isNull():
                    return icon
        elif self.platform == "darwin":
            icns = resource_path("assets", "flowmodoro.icns")
            if icns.is_file():
                icon = QIcon(str(icns))
                if not icon.isNull():
                    return icon
        else:
            theme_icon = QIcon.fromTheme(APP_ID)
            if not theme_icon.isNull() and not theme_icon.pixmap(64, 64).isNull():
                return theme_icon

        for filename in (
            "flowmodoro-256.png",
            "flowmodoro-128.png",
            "flowmodoro-64.png",
            "flowmodoro-48.png",
        ):
            path = resource_path("assets", filename)
            if path.is_file():
                icon = QIcon(str(path))
                if not icon.isNull():
                    return icon
        return _draw_fallback_icon()

    # -- Notificación y sonido ---------------------------------------------

    def notify_break_finished(self) -> bool:
        try:
            if self.platform == "win32":
                return self._notify_windows()
            if self.platform == "darwin":
                return self._notify_macos()
            return self._notify_linux()
        except Exception:
            return False

    def play_complete_sound(self) -> bool:
        try:
            if self.platform == "win32":
                return self._sound_windows()
            if self.platform == "darwin":
                return self._sound_macos()
            return self._sound_linux()
        except Exception:
            return False

    def _notify_linux(self) -> bool:
        return _spawn_silently(
            [
                "notify-send",
                "-u",
                "critical",
                "-a",
                APP_NAME,
                "-i",
                APP_ID,
                BREAK_TITLE,
                BREAK_BODY,
            ]
        )

    def _sound_linux(self) -> bool:
        return _spawn_silently(["canberra-gtk-play", "-i", "complete"])

    def _notify_macos(self) -> bool:
        script = (
            f'display notification "{_applescript_string(BREAK_BODY)}" '
            f'with title "{_applescript_string(BREAK_TITLE)}"'
        )
        return _spawn_silently(["osascript", "-e", script])

    def _sound_macos(self) -> bool:
        return _spawn_silently(["afplay", "/System/Library/Sounds/Glass.aiff"])

    def _notify_windows(self) -> bool:
        if sys.platform == "win32":
            from windows_toasts import Toast, ToastAudio, ToastDuration, WindowsToaster

            if self._toaster is None:
                self._toaster = WindowsToaster(APP_NAME)
            # El toast va silencioso: el único sonido lo reproduce winsound.
            toast = Toast(
                text_fields=[BREAK_TITLE, BREAK_BODY],
                audio=ToastAudio(silent=True),
                duration=ToastDuration.Long,
            )
            self._toaster.show_toast(toast)
            return True
        return False

    def _sound_windows(self) -> bool:
        if sys.platform == "win32":
            import winsound

            # SND_ASYNC evita bloquear el hilo de la interfaz.
            winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
            return True
        return False


# ---------------------------------------------------------------------------
# Widgets personalizados
# ---------------------------------------------------------------------------


class BrandMark(QWidget):
    """Pequeño anillo de marca junto al título."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(22, 22)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:  # noqa: N802 (API Qt)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        radius = 7.0

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(QColor(SURFACE_ALT), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        painter.drawEllipse(center, radius, radius)

        arc_rect = QRectF(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius)
        painter.setPen(
            QPen(QColor(BLUE), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        painter.drawArc(arc_rect, 90 * 16, -255 * 16)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(PURPLE))
        painter.drawEllipse(center, 1.8, 1.8)
        painter.end()


class RingWidget(QWidget):
    """Anillo animado para el foco ciego y la cuenta atrás del descanso."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(224, 224)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._sans = _available_family(SANS_CANDIDATES, "Sans Serif")
        self._mono = _available_family(MONO_CANDIDATES, "Monospace")

        self._mode: str | None = None  # None | "focus" | "countdown"
        self._peek = False
        self._elapsed_text = "00:00"
        self._progress = 1.0
        self._time_text = "00:00"
        self._phase = 0.0
        self._anim_origin = time.monotonic()

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(33)
        self._anim_timer.timeout.connect(self._advance_animation)

    # -- API de estado ------------------------------------------------------

    @property
    def mode(self) -> str | None:
        return self._mode

    @property
    def peeking(self) -> bool:
        return self._peek

    @property
    def focus_time_text(self) -> str:
        return self._elapsed_text

    @property
    def progress(self) -> float:
        return self._progress

    @property
    def countdown_text(self) -> str:
        return self._time_text

    def set_focus_active(self, active: bool) -> None:
        if active:
            self._mode = "focus"
            self._peek = False
            self._elapsed_text = "00:00"
            self._phase = 0.0
            self._anim_origin = time.monotonic()
            if not self._anim_timer.isActive():
                self._anim_timer.start()
            self.setAccessibleName("En flujo")
        else:
            self._mode = None
            self._peek = False
            self._anim_timer.stop()
            self.setAccessibleName("")
        self.update()

    def set_focus_peek(self, peeking: bool, elapsed_text: str = "00:00") -> None:
        if self._mode != "focus":
            return
        self._peek = peeking
        self._elapsed_text = elapsed_text
        self.setAccessibleName(
            f"Tiempo transcurrido {elapsed_text}" if peeking else "En flujo"
        )
        self.update()

    def set_countdown(self, progress: float | None, time_text: str = "00:00") -> None:
        if progress is None:
            self._mode = None
            self._progress = 1.0
            self._time_text = "00:00"
            self.setAccessibleName("")
        else:
            self._mode = "countdown"
            self._peek = False
            self._progress = max(0.0, min(1.0, float(progress)))
            self._time_text = time_text
            self.setAccessibleName(f"Descanso, quedan {time_text}")
        self.update()

    # -- Animación ----------------------------------------------------------

    def _advance_animation(self) -> None:
        if self._mode != "focus":
            self._anim_timer.stop()
            return
        self._phase = time.monotonic() - self._anim_origin
        self.update()

    # -- Pintura ------------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802 (API Qt)
        if self._mode is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        side = float(min(self.width(), self.height()))
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        radius = side / 2.0 - 20.0
        arc_rect = QRectF(
            center.x() - radius,
            center.y() - radius,
            2 * radius,
            2 * radius,
        )

        if self._mode == "focus":
            self._paint_focus(painter, center, radius, arc_rect)
        elif self._mode == "countdown":
            self._paint_countdown(painter, center, radius, arc_rect)
        painter.end()

    def _paint_focus(
        self, painter: QPainter, center: QPointF, radius: float, rect: QRectF
    ) -> None:
        phase = self._phase
        # Respiración suave: 0 -> 1 -> 0 cada 3.6 s.
        pulse = 0.5 - 0.5 * math.cos(phase * (2.0 * math.pi / 3.6))

        # Halo exterior muy tenue que "respira".
        halo = QColor(BLUE)
        halo.setAlpha(int(14 + 24 * pulse))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(halo, 16.0 + 5.0 * pulse, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        painter.drawEllipse(center, radius, radius)

        # Pista del anillo.
        painter.setPen(
            QPen(QColor(SURFACE), 10.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        painter.drawEllipse(center, radius, radius)

        # Arco que gira despacio y cambia ligeramente de longitud.
        rotation = (phase * 26.0) % 360.0
        sweep = 94.0 + 14.0 * pulse
        gradient = QLinearGradient(
            center.x() - radius,
            center.y() - radius,
            center.x() + radius,
            center.y() + radius,
        )
        gradient.setColorAt(0.0, QColor(BLUE))
        gradient.setColorAt(0.55, QColor(PURPLE))
        gradient.setColorAt(1.0, QColor(CYAN))
        painter.setPen(
            QPen(
                QBrush(gradient),
                9.5 + 1.6 * pulse,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        )
        painter.drawArc(
            rect,
            int(round((90.0 - rotation) * 16.0)),
            int(round(-sweep * 16.0)),
        )

        # Texto central: nunca muestra el tiempo salvo en modo "ver tiempo".
        if self._peek:
            time_font = QFont(self._mono)
            time_font.setPixelSize(34)
            time_font.setWeight(QFont.Weight.DemiBold)
            self._draw_centered_text(
                painter, center.x(), center.y() - 8.0, self._elapsed_text, time_font, QColor(TEXT)
            )

            hint_font = QFont(self._sans)
            hint_font.setPixelSize(11)
            hint_font.setWeight(QFont.Weight.DemiBold)
            hint_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8)
            self._draw_centered_text(
                painter, center.x(), center.y() + 27.0, "En flujo", hint_font, QColor(BLUE)
            )
        else:
            flow_font = QFont(self._sans)
            flow_font.setPixelSize(20)
            flow_font.setWeight(QFont.Weight.DemiBold)
            self._draw_centered_text(
                painter, center.x(), center.y(), "En flujo", flow_font, QColor(TEXT)
            )

    def _paint_countdown(
        self, painter: QPainter, center: QPointF, radius: float, rect: QRectF
    ) -> None:
        progress = max(0.0, min(1.0, self._progress))

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(QColor(SURFACE), 10.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        painter.drawEllipse(center, radius, radius)

        if progress > 0.0005:
            gradient = QConicalGradient(center, 90.0)
            gradient.setColorAt(0.0, QColor(CYAN))
            gradient.setColorAt(0.5, QColor(BLUE))
            gradient.setColorAt(1.0, QColor(PURPLE))
            painter.setPen(
                QPen(
                    QBrush(gradient),
                    11.0,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            # Empieza arriba (90°) y se vacía en sentido horario.
            painter.drawArc(rect, 90 * 16, int(round(-360.0 * progress * 16.0)))

        time_font = QFont(self._mono)
        time_font.setPixelSize(34)
        time_font.setWeight(QFont.Weight.DemiBold)
        self._draw_centered_text(
            painter, center.x(), center.y() - 8.0, self._time_text, time_font, QColor(TEXT)
        )

        label_font = QFont(self._sans)
        label_font.setPixelSize(11)
        label_font.setWeight(QFont.Weight.DemiBold)
        label_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        self._draw_centered_text(
            painter, center.x(), center.y() + 27.0, "Descanso", label_font, QColor(CYAN)
        )

    @staticmethod
    def _draw_centered_text(
        painter: QPainter,
        cx: float,
        cy: float,
        text: str,
        font: QFont,
        color: QColor,
    ) -> None:
        metrics = QFontMetricsF(font)
        width = max(metrics.horizontalAdvance(text) + 12.0, 12.0)
        height = metrics.height() + 6.0
        painter.setFont(font)
        painter.setPen(color)
        painter.drawText(
            QRectF(cx - width / 2.0, cy - height / 2.0, width, height),
            Qt.AlignmentFlag.AlignCenter,
            text,
        )


# ---------------------------------------------------------------------------
# Estilos (QSS)
# ---------------------------------------------------------------------------

APP_STYLESHEET = """
QWidget#root {
    background-color: #1a1b26;
}
QStackedWidget#stack {
    background: transparent;
    border: none;
}
QWidget#page {
    background: transparent;
}
QLabel {
    background: transparent;
    color: #c0caf5;
}
QToolTip {
    background-color: #24283b;
    color: #c0caf5;
    border: 1px solid #3b4261;
    padding: 6px 8px;
}
QLabel#brandTitle {
    color: #c0caf5;
    font-size: 16px;
    font-weight: 700;
}
QLabel#statePill {
    background-color: #24283b;
    border: 1px solid #30364f;
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 10px;
    font-weight: 700;
}
QLabel#testPill {
    background-color: #2a261f;
    color: #e0af68;
    border: 1px solid #4a3f2d;
    border-radius: 11px;
    padding: 3px 8px;
    font-size: 9px;
    font-weight: 700;
}
QLabel#eyebrow {
    color: #7aa2f7;
}
QLabel#cardCaption {
    color: #7f87b2;
    font-size: 12px;
    font-weight: 500;
}
QFrame#todayCard {
    background-color: #24283b;
    border: 1px solid #30364f;
    border-radius: 18px;
}
QLabel#todayValue {
    color: #7aa2f7;
    font-size: 30px;
    font-weight: 700;
}
QLabel#sectionTitle {
    color: #c0caf5;
    font-size: 12px;
    font-weight: 600;
}
QFrame#segmented {
    background-color: #16161e;
    border: 1px solid #2a2f45;
    border-radius: 13px;
}
QPushButton#segment {
    background-color: transparent;
    color: #7f87b2;
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 0px;
    font-size: 13px;
    font-weight: 600;
    outline: none;
}
QPushButton#segment:hover {
    color: #c0caf5;
}
QPushButton#segment:checked {
    background-color: #2f3549;
    color: #c0caf5;
    border: 1px solid #4a5273;
}
QPushButton#segment:focus {
    border: 1px solid #7aa2f7;
}
QLabel#ratioHint {
    color: #7f87b2;
    font-size: 11px;
    font-weight: 500;
}
QPushButton#primary {
    background-color: #7aa2f7;
    color: #16161e;
    border: 1px solid #7aa2f7;
    border-radius: 15px;
    padding: 0px 18px;
    font-size: 15px;
    font-weight: 700;
    outline: none;
}
QPushButton#primary:hover {
    background-color: #8eb3f9;
    border-color: #8eb3f9;
}
QPushButton#primary:pressed {
    background-color: #668ee0;
    border-color: #668ee0;
}
QPushButton#primary:focus {
    border: 1px solid #e6ecff;
}
QPushButton#danger {
    background-color: #f7768e;
    color: #16161e;
    border: 1px solid #f7768e;
    border-radius: 15px;
    padding: 0px 18px;
    font-size: 15px;
    font-weight: 700;
    outline: none;
}
QPushButton#danger:hover {
    background-color: #ff8ba1;
    border-color: #ff8ba1;
}
QPushButton#danger:pressed {
    background-color: #df5f79;
    border-color: #df5f79;
}
QPushButton#danger:focus {
    border: 1px solid #ffe1e7;
}
QPushButton#secondary {
    background-color: #24283b;
    color: #c0caf5;
    border: 1px solid #3b4261;
    border-radius: 13px;
    padding: 0px 18px;
    font-size: 13px;
    font-weight: 600;
    outline: none;
}
QPushButton#secondary:hover {
    background-color: #2b3048;
    border-color: #4a5273;
}
QPushButton#secondary:pressed {
    background-color: #1f2335;
}
QPushButton#secondary:focus {
    border: 1px solid #7aa2f7;
}
QPushButton#ghost {
    background-color: transparent;
    color: #7f87b2;
    border: 1px solid #2a2f45;
    border-radius: 10px;
    padding: 4px 14px;
    font-size: 12px;
    font-weight: 600;
    outline: none;
}
QPushButton#ghost:hover {
    background-color: #202436;
    border-color: #3b4261;
    color: #c0caf5;
}
QPushButton#ghost:pressed {
    color: #7aa2f7;
}
QPushButton#ghost:focus {
    border: 1px solid #3b4261;
}
QFrame#summaryCard {
    background-color: #24283b;
    border: 1px solid #30364f;
    border-radius: 20px;
}
QLabel#summaryText {
    color: #c0caf5;
    font-size: 19px;
    font-weight: 700;
}
QLabel#summaryDetail {
    color: #7f87b2;
    font-size: 12px;
    font-weight: 500;
}
QLabel#saveWarning {
    color: #f7768e;
    font-size: 11px;
    font-weight: 500;
}
"""


# ---------------------------------------------------------------------------
# Ventana principal
# ---------------------------------------------------------------------------


class FlowmodoroWindow(QWidget):
    def __init__(
        self,
        data_dir: str | os.PathLike[str],
        test_mode: bool = False,
        services: PlatformServices | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.data_dir = Path(data_dir)
        self.sessions_file = self.data_dir / "sessions.csv"
        self.services = services if services is not None else PlatformServices()
        self.test_mode = bool(test_mode)
        self.time_scale = TEST_TIME_SCALE if self.test_mode else 1.0

        self.state = "ready"  # ready | focus | suggest | break
        self.ratio_denominator = 5
        self.pending_break_minutes: int | None = None
        self.focus_started_at: datetime | None = None
        self.focus_start_mono: float | None = None
        self.peek_visible = False
        self.peek_until = 0.0
        self.break_start_mono: float | None = None
        self.break_total_logical = 0.0
        self.last_session: dict | None = None
        self.alert_count = 0

        self.setObjectName("root")
        self.setWindowTitle(APP_NAME)
        self.setFixedSize(WINDOW_WIDTH, WINDOW_HEIGHT)
        # Nota deliberada: NO se usa Qt.WindowType.WindowStaysOnTopHint, ni
        # raise_()/activateWindow() al terminar el descanso. Así la ventana
        # queda detrás del trabajo y hay que cambiarse a ella a propósito.

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(TICK_MS)
        self._tick_timer.timeout.connect(self._on_tick)

        self._build_ui()
        self._refresh_today_total()
        self._show_ready()

    # -- Construcción de UI -------------------------------------------------

    def _make_header(self, pill_text: str, accent: str) -> QWidget:
        header = QWidget()
        header.setObjectName("header")
        header.setFixedHeight(28)
        row = QHBoxLayout(header)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        row.addWidget(BrandMark(), 0, Qt.AlignmentFlag.AlignVCenter)
        brand = QLabel(APP_NAME)
        brand.setObjectName("brandTitle")
        row.addWidget(brand, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)

        if self.test_mode:
            test_pill = QLabel("PRUEBA ×60")
            test_pill.setObjectName("testPill")
            test_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            test_pill.setToolTip("Modo prueba: 1 segundo equivale a 1 minuto")
            row.addWidget(test_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        state_pill = QLabel(pill_text)
        state_pill.setObjectName("statePill")
        state_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        state_pill.setStyleSheet(f"color: {accent};")
        row.addWidget(state_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        return header

    def _make_eyebrow(self, text: str, color: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("eyebrow")
        _tracked_font(label, 10, QFont.Weight.Bold, 1.4)
        label.setStyleSheet(f"color: {color};")
        return label

    @staticmethod
    def _make_page() -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(0)
        return page, layout

    @staticmethod
    def _ratio_hint_text(denominator: int) -> str:
        return f"1 min de descanso por cada {denominator} de enfoque"

    def _build_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.stack = QStackedWidget(self)
        self.stack.setObjectName("stack")
        root_layout.addWidget(self.stack)

        self.ready_page = self._build_ready_page()
        self.focus_page = self._build_focus_page()
        self.suggest_page = self._build_suggest_page()
        self.break_page = self._build_break_page()

        self.stack.addWidget(self.ready_page)
        self.stack.addWidget(self.focus_page)
        self.stack.addWidget(self.suggest_page)
        self.stack.addWidget(self.break_page)

    def _build_ready_page(self) -> QWidget:
        page, layout = self._make_page()
        page.setAccessibleName("Listo: iniciar enfoque")
        layout.addWidget(self._make_header("Listo", GREEN))
        layout.addSpacing(22)

        today_card = QFrame()
        today_card.setObjectName("todayCard")
        today_card.setFixedHeight(100)
        card_layout = QHBoxLayout(today_card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(10)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)
        left.addStretch(1)
        left.addWidget(self._make_eyebrow("ENFOQUE DE HOY", BLUE))
        left.addSpacing(5)
        caption = QLabel("Minutos enfocados")
        caption.setObjectName("cardCaption")
        left.addWidget(caption)
        left.addStretch(1)
        card_layout.addLayout(left, 1)

        self.today_value = QLabel("0 min")
        self.today_value.setObjectName("todayValue")
        self.today_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        card_layout.addWidget(self.today_value, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(today_card)
        layout.addSpacing(22)

        section_title = QLabel("Proporción del descanso")
        section_title.setObjectName("sectionTitle")
        layout.addWidget(section_title)
        layout.addSpacing(9)

        segmented = QFrame()
        segmented.setObjectName("segmented")
        segmented.setFixedHeight(46)
        seg_layout = QHBoxLayout(segmented)
        seg_layout.setContentsMargins(4, 4, 4, 4)
        seg_layout.setSpacing(4)

        self.ratio_group = QButtonGroup(self)
        self.ratio_group.setExclusive(True)
        self.ratio_buttons: dict[int, QPushButton] = {}
        for denominator, label_text in ((5, "1/5"), (4, "1/4"), (3, "1/3")):
            button = QPushButton(label_text)
            button.setObjectName("segment")
            button.setCheckable(True)
            button.setFixedHeight(36)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(
                lambda checked, d=denominator: self._on_ratio_clicked(d, checked)
            )
            self.ratio_group.addButton(button, denominator)
            self.ratio_buttons[denominator] = button
            seg_layout.addWidget(button, 1)
        self.ratio_buttons[5].setChecked(True)
        layout.addWidget(segmented)
        layout.addSpacing(8)

        self.ratio_hint = QLabel(self._ratio_hint_text(5))
        self.ratio_hint.setObjectName("ratioHint")
        self.ratio_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.ratio_hint)
        layout.addStretch(1)

        self.start_button = QPushButton("Iniciar")
        self.start_button.setObjectName("primary")
        self.start_button.setFixedHeight(54)
        self.start_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_button.clicked.connect(self.start_focus)
        layout.addWidget(self.start_button)
        return page

    def _build_focus_page(self) -> QWidget:
        page, layout = self._make_page()
        page.setAccessibleName("En foco: cronómetro ciego")
        layout.addWidget(self._make_header("En foco", BLUE))
        layout.addSpacing(4)

        self.focus_ring = RingWidget()
        ring_row = QHBoxLayout()
        ring_row.setContentsMargins(0, 0, 0, 0)
        ring_row.setSpacing(0)
        ring_row.addStretch(1)
        ring_row.addWidget(self.focus_ring)
        ring_row.addStretch(1)
        layout.addLayout(ring_row)
        layout.addStretch(1)

        self.peek_button = QPushButton("Ver tiempo")
        self.peek_button.setObjectName("ghost")
        self.peek_button.setFixedSize(142, 30)
        self.peek_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.peek_button.setToolTip(
            "Muestra el tiempo durante 3 segundos y se oculta automáticamente"
        )
        self.peek_button.clicked.connect(self.toggle_peek)
        peek_row = QHBoxLayout()
        peek_row.setContentsMargins(0, 0, 0, 0)
        peek_row.setSpacing(0)
        peek_row.addStretch(1)
        peek_row.addWidget(self.peek_button)
        peek_row.addStretch(1)
        layout.addLayout(peek_row)
        layout.addSpacing(8)

        self.stop_button = QPushButton("Parar")
        self.stop_button.setObjectName("danger")
        self.stop_button.setFixedHeight(54)
        self.stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button.clicked.connect(self.stop_focus)
        layout.addWidget(self.stop_button)
        return page

    def _build_suggest_page(self) -> QWidget:
        page, layout = self._make_page()
        page.setAccessibleName("Pausa sugerida")
        layout.addWidget(self._make_header("Pausa", ORANGE))
        layout.addStretch(1)

        card = QFrame()
        card.setObjectName("summaryCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 22, 24, 22)
        card_layout.setSpacing(0)

        eyebrow = self._make_eyebrow("BLOQUE COMPLETADO", GREEN)
        card_layout.addWidget(eyebrow, 0, Qt.AlignmentFlag.AlignHCenter)
        card_layout.addSpacing(12)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("summaryText")
        self.summary_label.setWordWrap(True)
        self.summary_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self.summary_label)
        card_layout.addSpacing(10)

        self.summary_detail = QLabel("")
        self.summary_detail.setObjectName("summaryDetail")
        self.summary_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self.summary_detail)

        self.save_warning = QLabel("")
        self.save_warning.setObjectName("saveWarning")
        self.save_warning.setWordWrap(True)
        self.save_warning.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.save_warning.setContentsMargins(0, 8, 0, 0)
        self.save_warning.hide()
        card_layout.addWidget(self.save_warning)

        layout.addWidget(card)
        layout.addStretch(1)

        self.start_break_button = QPushButton("Iniciar descanso")
        self.start_break_button.setObjectName("primary")
        self.start_break_button.setFixedHeight(52)
        self.start_break_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_break_button.clicked.connect(self.start_break)
        layout.addWidget(self.start_break_button)
        layout.addSpacing(10)

        self.skip_button = QPushButton("Saltar")
        self.skip_button.setObjectName("secondary")
        self.skip_button.setFixedHeight(44)
        self.skip_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_button.clicked.connect(self.skip_break)
        layout.addWidget(self.skip_button)
        return page

    def _build_break_page(self) -> QWidget:
        page, layout = self._make_page()
        page.setAccessibleName("Descanso en curso")
        layout.addWidget(self._make_header("Descanso", CYAN))
        layout.addSpacing(4)

        self.break_ring = RingWidget()
        ring_row = QHBoxLayout()
        ring_row.setContentsMargins(0, 0, 0, 0)
        ring_row.setSpacing(0)
        ring_row.addStretch(1)
        ring_row.addWidget(self.break_ring)
        ring_row.addStretch(1)
        layout.addLayout(ring_row)
        layout.addStretch(1)

        self.skip_break_button = QPushButton("Saltar descanso")
        self.skip_break_button.setObjectName("secondary")
        self.skip_break_button.setFixedHeight(46)
        self.skip_break_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_break_button.clicked.connect(self.skip_break)
        layout.addWidget(self.skip_break_button)
        return page

    # -- Estado Listo -------------------------------------------------------

    def _show_ready(self) -> None:
        self.state = "ready"
        self._refresh_today_total()
        self.stack.setCurrentWidget(self.ready_page)

    def _refresh_today_total(self) -> None:
        minutes = today_focus_minutes(self.sessions_file, include_test=self.test_mode)
        self.today_minutes = minutes
        self.today_value.setText(f"{minutes} min")

    # -- Estado En foco -----------------------------------------------------

    def _on_ratio_clicked(self, denominator: int, checked: bool) -> None:
        if not checked:
            return
        self.ratio_denominator = denominator
        self.ratio_hint.setText(self._ratio_hint_text(denominator))

    def _elapsed_focus_seconds(self, now: float | None = None) -> float:
        if self.focus_start_mono is None:
            return 0.0
        if now is None:
            now = time.monotonic()
        return max(0.0, (now - self.focus_start_mono) * self.time_scale)

    def start_focus(self, checked: bool = False) -> None:
        if self.state != "ready":
            return
        self.state = "focus"
        self.focus_start_mono = time.monotonic()
        self.focus_started_at = datetime.now().astimezone()
        self.peek_visible = False
        self.peek_until = 0.0
        self.peek_button.setText("Ver tiempo")
        self.focus_ring.set_focus_active(True)
        self.stack.setCurrentWidget(self.focus_page)
        self._tick_timer.start()

    def toggle_peek(self, checked: bool = False) -> None:
        if self.state != "focus":
            return
        if self.peek_visible:
            self._hide_peek()
            return
        now = time.monotonic()
        self.peek_visible = True
        self.peek_until = now + PEEK_SECONDS
        self.peek_button.setText("Ocultar tiempo")
        self.focus_ring.set_focus_peek(
            True, format_clock(self._elapsed_focus_seconds(now))
        )

    def _hide_peek(self) -> None:
        self.peek_visible = False
        self.peek_until = 0.0
        self.peek_button.setText("Ver tiempo")
        self.focus_ring.set_focus_peek(False)

    def stop_focus(self, checked: bool = False) -> None:
        if self.state != "focus":
            return
        now_mono = time.monotonic()
        elapsed_seconds = self._elapsed_focus_seconds(now_mono)
        ended_at = datetime.now().astimezone()
        started_at = self.focus_started_at or ended_at

        self._tick_timer.stop()
        self._hide_peek()
        self.focus_ring.set_focus_active(False)

        focus_seconds = max(1, round(elapsed_seconds))
        focus_minutes = focus_minutes_from_seconds(focus_seconds)
        rest_minutes = suggested_break_minutes(focus_minutes, self.ratio_denominator)

        save_error: str | None = None
        try:
            append_session(
                self.sessions_file,
                started_at=started_at,
                ended_at=ended_at,
                focus_seconds=focus_seconds,
                focus_minutes=focus_minutes,
                ratio_denominator=self.ratio_denominator,
                rest_minutes=rest_minutes,
                test_mode=self.test_mode,
            )
        except OSError as exc:
            save_error = str(exc)

        self.last_session = {
            "started_at": started_at,
            "ended_at": ended_at,
            "focus_seconds": focus_seconds,
            "focus_minutes": focus_minutes,
            "ratio_denominator": self.ratio_denominator,
            "rest_minutes": rest_minutes,
            "test_mode": self.test_mode,
            "save_error": save_error,
        }
        self.pending_break_minutes = rest_minutes
        self.focus_start_mono = None
        self.focus_started_at = None

        self.summary_label.setText(
            f"Trabajaste {focus_minutes} min →\n"
            f"Descanso sugerido: {rest_minutes} min"
        )
        self.summary_detail.setText(f"Proporción 1/{self.ratio_denominator}")
        if save_error:
            self.save_warning.setText(f"No se pudo guardar la sesión: {save_error}")
            self.save_warning.show()
        else:
            self.save_warning.clear()
            self.save_warning.hide()

        self.state = "suggest"
        self._refresh_today_total()
        self.stack.setCurrentWidget(self.suggest_page)

    # -- Estados Pausa sugerida / Descanso ----------------------------------

    def start_break(self, checked: bool = False) -> None:
        if self.state != "suggest":
            return
        minutes = self.pending_break_minutes or 1
        self.break_total_logical = float(minutes * 60)
        self.break_start_mono = time.monotonic()
        self.state = "break"
        self.break_ring.set_countdown(1.0, format_clock(self.break_total_logical))
        self.stack.setCurrentWidget(self.break_page)
        self._tick_timer.start()

    def skip_break(self, checked: bool = False) -> None:
        if self.state not in ("suggest", "break"):
            return
        self._tick_timer.stop()
        self.break_start_mono = None
        self.pending_break_minutes = None
        self.break_ring.set_countdown(None)
        self._show_ready()

    def _finish_break(self) -> None:
        if self.state != "break":
            return
        self._tick_timer.stop()
        self.break_start_mono = None
        self.pending_break_minutes = None
        self.break_ring.set_countdown(None)

        # Primero volvemos a Listo y lanzamos el aviso. No se eleva la ventana:
        # la notificación avisa y el usuario decide cuándo mirarla.
        self._show_ready()
        self.alert_count += 1
        self.services.notify_break_finished()
        self.services.play_complete_sound()

    def _on_tick(self) -> None:
        now = time.monotonic()
        if self.state == "focus":
            if self.peek_visible:
                if now >= self.peek_until:
                    self._hide_peek()
                else:
                    self.focus_ring.set_focus_peek(
                        True, format_clock(self._elapsed_focus_seconds(now))
                    )
        elif self.state == "break":
            if self.break_start_mono is None or self.break_total_logical <= 0:
                return
            elapsed_logical = (now - self.break_start_mono) * self.time_scale
            remaining = self.break_total_logical - elapsed_logical
            if remaining <= 0.0:
                self._finish_break()
                return
            progress = remaining / self.break_total_logical
            seconds_shown = math.ceil(remaining - 1e-9)
            self.break_ring.set_countdown(progress, format_clock(seconds_shown))

    # -- Cierre -------------------------------------------------------------

    def closeEvent(self, event) -> None:  # noqa: N802 (API Qt)
        self._tick_timer.stop()
        self.focus_ring.set_focus_active(False)
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# CLI (compatible con PyInstaller --windowed sin consola)
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="flowmodoro",
        description="Flowmodoro minimalista: foco ciego y descansos proporcionales.",
        epilog=(
            "Datos: FLOWMODORO_DATA_DIR, modo portable (archivo 'portable' o "
            "sessions.csv junto al ejecutable) o directorio estándar del SO."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
        help="Muestra la versión y sale.",
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Escala el tiempo ×60 (1 segundo real = 1 minuto) para probar el ciclo completo.",
    )
    return parser


def _show_cli_message(title: str, text: str, *, error: bool = False) -> None:
    """Muestra un mensaje CLI con Qt cuando no hay consola (--windowed)."""
    if QApplication.instance() is None:
        QApplication([sys.argv[0]])
    box = QMessageBox()
    box.setIcon(QMessageBox.Icon.Warning if error else QMessageBox.Icon.Information)
    box.setWindowTitle(title)
    box.setText(text)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setStandardButtons(QMessageBox.StandardButton.Ok)
    box.exec()


def parse_cli(
    argv: list[str] | None = None,
    *,
    dialog: Callable[..., None] | None = None,
) -> tuple[argparse.Namespace | None, int | None]:
    """Procesa --version/--help/errores también con sys.stdout/stderr = None.

    Devuelve (args, None) si hay que arrancar la GUI o (None, código) si el
    proceso debe terminar tras mostrar la salida por consola o por QMessageBox.
    """
    dialog = dialog or _show_cli_message
    parser = build_parser()

    out_buf = io.StringIO()
    err_buf = io.StringIO()
    real_out, real_err = sys.stdout, sys.stderr
    capture_out = real_out is None
    capture_err = real_err is None
    if capture_out:
        sys.stdout = out_buf
    if capture_err:
        sys.stderr = err_buf

    args: argparse.Namespace | None = None
    exit_code: int | None = None
    try:
        try:
            args = parser.parse_args(argv)
        except SystemExit as exc:
            raw = exc.code
            exit_code = raw if isinstance(raw, int) else (1 if raw else 0)
    finally:
        sys.stdout = real_out
        sys.stderr = real_err

    if exit_code is None:
        return args, None

    out_text = out_buf.getvalue()
    err_text = err_buf.getvalue()
    if capture_out and out_text:
        is_help = out_text.lstrip().startswith("usage:")
        title = f"{APP_NAME} — Ayuda" if is_help else APP_NAME
        dialog(title, out_text, error=False)
    if capture_err and err_text:
        dialog(f"{APP_NAME} — Error", err_text, error=True)
    return None, exit_code


# ---------------------------------------------------------------------------
# Arranque
# ---------------------------------------------------------------------------


def configure_application(app: QApplication) -> None:
    app.setStyle("Fusion")
    family = _available_family(SANS_CANDIDATES, "Sans Serif")
    font = QFont(family)
    font.setPixelSize(13)
    app.setFont(font)
    app.setStyleSheet(APP_STYLESHEET)


def main(argv: list[str] | None = None) -> int:
    args, exit_code = parse_cli(sys.argv[1:] if argv is None else argv)
    if exit_code is not None:
        return exit_code
    assert args is not None

    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_ID)
    app.setDesktopFileName(APP_ID)

    services = PlatformServices()
    services.load_fonts()
    configure_application(app)
    app.setWindowIcon(services.app_icon())

    window = FlowmodoroWindow(default_data_dir(), test_mode=args.test, services=services)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
