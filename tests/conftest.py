from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

import flowmodoro  # noqa: E402


class RecordingServices(flowmodoro.PlatformServices):
    """Servicios de plataforma que registran llamadas sin tocar el sistema."""

    def __init__(self, *, platform_name: str = "linux") -> None:
        super().__init__(platform_name=platform_name)
        self.events: list[str] = []

    def notify_break_finished(self) -> bool:
        self.events.append("notify")
        return True

    def play_complete_sound(self) -> bool:
        self.events.append("sound")
        return True


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication(["pytest-flowmodoro"])
    services = flowmodoro.PlatformServices()
    services.load_fonts()
    flowmodoro.configure_application(app)
    yield app


@pytest.fixture
def services_factory():
    return RecordingServices


@pytest.fixture
def window(qapp, tmp_path, services_factory):
    services = services_factory()
    win = flowmodoro.FlowmodoroWindow(
        tmp_path / "datos", test_mode=True, services=services
    )
    win.show()
    QApplication.processEvents()
    yield win
    win.close()
    QApplication.processEvents()
