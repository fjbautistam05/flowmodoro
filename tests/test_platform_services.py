from __future__ import annotations

import builtins
import struct
import sys
import types

import pytest
from PyQt6.QtGui import QFontDatabase, QIcon

import flowmodoro as fm


class DummyProc:
    pass


# ---------------------------------------------------------------------------
# Linux
# ---------------------------------------------------------------------------


def test_linux_commands_and_posix_session(monkeypatch):
    calls = []

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))
        return DummyProc()

    monkeypatch.setattr(fm.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(fm.os, "name", "posix")
    services = fm.PlatformServices(platform_name="linux")

    assert services.notify_break_finished() is True
    assert services.play_complete_sound() is True
    assert len(calls) == 2

    notify_args, notify_kwargs = calls[0]
    assert notify_args == [
        "notify-send",
        "-u",
        "critical",
        "-a",
        "Flowmodoro",
        "-i",
        "flowmodoro",
        fm.BREAK_TITLE,
        fm.BREAK_BODY,
    ]
    sound_args, sound_kwargs = calls[1]
    assert sound_args == ["canberra-gtk-play", "-i", "complete"]
    for kwargs in (notify_kwargs, sound_kwargs):
        assert kwargs["stdout"] is fm.subprocess.DEVNULL
        assert kwargs["stderr"] is fm.subprocess.DEVNULL
        assert kwargs["start_new_session"] is True


def test_spawn_omits_start_new_session_when_not_posix(monkeypatch):
    calls = []

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))
        return DummyProc()

    monkeypatch.setattr(fm.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(fm.os, "name", "nt")
    assert fm._spawn_silently(["programa", "--flag"]) is True
    assert calls[0][0] == ["programa", "--flag"]
    assert "start_new_session" not in calls[0][1]


def test_frozen_spawn_restores_ld_library_path_orig(monkeypatch):
    calls = []

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))
        return DummyProc()

    monkeypatch.setattr(fm.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(fm.sys, "frozen", True, raising=False)
    monkeypatch.setattr(fm.sys, "platform", "linux")
    monkeypatch.setattr(fm.os, "name", "posix")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/bundle/_internal")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/opt/original/lib:/usr/local/lib")
    monkeypatch.setenv("FLOWMODORO_TEST_SENTINEL", "conservar")

    assert fm._spawn_silently(["notify-send", "x"]) is True
    env = calls[0][1]["env"]
    assert env["LD_LIBRARY_PATH"] == "/opt/original/lib:/usr/local/lib"
    assert env["LD_LIBRARY_PATH_ORIG"] == "/opt/original/lib:/usr/local/lib"
    assert env["FLOWMODORO_TEST_SENTINEL"] == "conservar"
    # El entorno del proceso padre no se muta.
    assert fm.os.environ["LD_LIBRARY_PATH"] == "/bundle/_internal"


@pytest.mark.parametrize("original", [None, ""])
def test_frozen_spawn_removes_bundle_ld_library_path_without_original(
    monkeypatch, original
):
    calls = []

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))
        return DummyProc()

    monkeypatch.setattr(fm.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(fm.sys, "frozen", True, raising=False)
    monkeypatch.setattr(fm.sys, "platform", "linux")
    monkeypatch.setattr(fm.os, "name", "posix")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/bundle/_internal")
    if original is None:
        monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    else:
        monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", original)
    monkeypatch.setenv("FLOWMODORO_TEST_SENTINEL", "conservar")

    assert fm._spawn_silently(["canberra-gtk-play", "-i", "complete"]) is True
    env = calls[0][1]["env"]
    assert "LD_LIBRARY_PATH" not in env
    assert env["FLOWMODORO_TEST_SENTINEL"] == "conservar"
    # El entorno del proceso padre no se muta.
    assert fm.os.environ["LD_LIBRARY_PATH"] == "/bundle/_internal"


def test_non_frozen_spawn_inherits_environment_unchanged(monkeypatch):
    calls = []

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))
        return DummyProc()

    monkeypatch.setattr(fm.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(fm.sys, "frozen", False, raising=False)
    monkeypatch.setattr(fm.sys, "platform", "linux")
    monkeypatch.setattr(fm.os, "name", "posix")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/custom/lib")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/no-se-debe-usar")

    assert fm._child_process_env() is None
    assert fm._spawn_silently(["herramienta"]) is True
    assert "env" not in calls[0][1]  # hereda el entorno sin pasarlo explícito
    assert fm.os.environ["LD_LIBRARY_PATH"] == "/custom/lib"


def test_silent_fallback_when_linux_binaries_missing(monkeypatch):
    def missing(args, **kwargs):
        raise FileNotFoundError(args[0])

    monkeypatch.setattr(fm.subprocess, "Popen", missing)
    services = fm.PlatformServices(platform_name="linux")
    assert services.notify_break_finished() is False
    assert services.play_complete_sound() is False


def test_linux_does_not_import_windows_modules(monkeypatch):
    calls = []
    real_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.split(".")[0] in ("winsound", "windows_toasts"):
            raise AssertionError(f"import específico de Windows fuera de win32: {name}")
        return real_import(name, *args, **kwargs)

    def fake_popen(args, **kwargs):
        calls.append(args)
        return DummyProc()

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(fm.subprocess, "Popen", fake_popen)
    services = fm.PlatformServices(platform_name="linux")
    assert services.notify_break_finished() is True
    assert services.play_complete_sound() is True
    assert len(calls) == 2


# ---------------------------------------------------------------------------
# macOS
# ---------------------------------------------------------------------------


def test_macos_commands(monkeypatch):
    calls = []

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))
        return DummyProc()

    monkeypatch.setattr(fm.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(fm.os, "name", "posix")
    services = fm.PlatformServices(platform_name="darwin")

    assert services.notify_break_finished() is True
    assert services.play_complete_sound() is True

    notify_args, notify_kwargs = calls[0]
    assert notify_args[0:2] == ["osascript", "-e"]
    assert notify_args[2].startswith("display notification ")
    assert fm.BREAK_BODY in notify_args[2]
    assert fm.BREAK_TITLE in notify_args[2]
    assert " with title " in notify_args[2]
    assert calls[1][0] == ["afplay", "/System/Library/Sounds/Glass.aiff"]
    assert notify_kwargs["start_new_session"] is True


def test_macos_silent_fallback(monkeypatch):
    def missing(args, **kwargs):
        raise FileNotFoundError(args[0])

    monkeypatch.setattr(fm.subprocess, "Popen", missing)
    services = fm.PlatformServices(platform_name="darwin")
    assert services.notify_break_finished() is False
    assert services.play_complete_sound() is False


# ---------------------------------------------------------------------------
# Windows (mocks; los imports reales solo ocurren con sys.platform == "win32")
# ---------------------------------------------------------------------------


def _install_fake_windows(monkeypatch):
    records = {"toasts": [], "sounds": [], "toaster_app": None, "audio": [], "durations": []}

    class FakeToaster:
        def __init__(self, application_text):
            records["toaster_app"] = application_text

        def show_toast(self, toast):
            records["toasts"].append(toast)

    class FakeToast:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class FakeToastAudio:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            records["audio"].append(kwargs)

    class FakeToastDuration:
        Long = "long"

    fake_windows_toasts = types.ModuleType("windows_toasts")
    fake_windows_toasts.WindowsToaster = FakeToaster
    fake_windows_toasts.Toast = FakeToast
    fake_windows_toasts.ToastAudio = FakeToastAudio
    fake_windows_toasts.ToastDuration = FakeToastDuration

    fake_winsound = types.ModuleType("winsound")
    fake_winsound.SND_ALIAS = 0x0001
    fake_winsound.SND_ASYNC = 0x0002

    def fake_play_sound(sound, flags):
        records["sounds"].append((sound, flags))

    fake_winsound.PlaySound = fake_play_sound

    monkeypatch.setattr(fm.sys, "platform", "win32")
    monkeypatch.setattr(fm.os, "name", "nt")
    monkeypatch.setitem(sys.modules, "windows_toasts", fake_windows_toasts)
    monkeypatch.setitem(sys.modules, "winsound", fake_winsound)
    return records


def test_windows_toast_silent_and_single_non_blocking_sound(monkeypatch):
    records = _install_fake_windows(monkeypatch)
    services = fm.PlatformServices()
    assert services.platform == "win32"

    assert services.notify_break_finished() is True
    assert records["toaster_app"] == "Flowmodoro"
    assert records["sounds"] == []  # el toast no dispara winsound
    assert len(records["toasts"]) == 1
    toast = records["toasts"][0]
    assert toast.kwargs["text_fields"] == [fm.BREAK_TITLE, fm.BREAK_BODY]
    assert toast.kwargs["audio"].kwargs == {"silent": True}
    assert toast.kwargs["duration"] == "long"
    assert records["audio"] == [{"silent": True}]

    assert services.play_complete_sound() is True
    assert records["sounds"] == [
        ("SystemAsterisk", 0x0001 | 0x0002)
    ]  # SND_ALIAS | SND_ASYNC
    assert len(records["toasts"]) == 1  # sin notificación duplicada
    assert len(records["sounds"]) == 1  # un único sonido


def test_windows_missing_libraries_fall_silently(monkeypatch):
    monkeypatch.setattr(fm.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "windows_toasts", None)
    monkeypatch.setitem(sys.modules, "winsound", None)
    services = fm.PlatformServices()
    assert services.notify_break_finished() is False
    assert services.play_complete_sound() is False


def test_windows_branch_requires_real_win32_for_imports(monkeypatch):
    monkeypatch.setattr(fm.sys, "platform", "linux")
    monkeypatch.setitem(sys.modules, "windows_toasts", None)
    monkeypatch.setitem(sys.modules, "winsound", None)
    # Aunque se fuerce platform_name, no se importa nada si sys.platform no es win32.
    services = fm.PlatformServices(platform_name="win32")
    assert services.notify_break_finished() is False
    assert services.play_complete_sound() is False


# ---------------------------------------------------------------------------
# Fuentes e iconos
# ---------------------------------------------------------------------------


def _sfnt_tables(data: bytes) -> set[bytes]:
    num_tables = struct.unpack(">H", data[4:6])[0]
    return {data[12 + 16 * i : 16 + 16 * i] for i in range(num_tables)}


def test_bundled_fonts_are_static_and_have_ofl(qapp):
    fonts_dir = fm.resource_path("assets", "fonts")
    expected = {
        "NotoSans-Regular.ttf",
        "NotoSans-Medium.ttf",
        "NotoSans-SemiBold.ttf",
        "NotoSans-Bold.ttf",
        "JetBrainsMono-Regular.ttf",
        "JetBrainsMono-Medium.ttf",
        "JetBrainsMono-SemiBold.ttf",
        "JetBrainsMono-Bold.ttf",
    }
    for name in expected:
        path = fonts_dir / name
        assert path.is_file(), name
        tables = _sfnt_tables(path.read_bytes())
        assert b"fvar" not in tables, f"{name} es una fuente variable"
    for license_name in ("OFL-NotoSans.txt", "OFL-JetBrainsMono.txt"):
        text = (fonts_dir / license_name).read_text(encoding="utf-8")
        assert "SIL Open Font License" in text

    services = fm.PlatformServices(platform_name="linux")
    loaded = services.load_fonts()
    assert set(loaded) == expected
    families = set(QFontDatabase.families())
    assert "Noto Sans" in families
    assert "JetBrains Mono" in families
    assert fm._available_family(fm.SANS_CANDIDATES, "x") == "Noto Sans"
    assert fm._available_family(fm.MONO_CANDIDATES, "x") == "JetBrains Mono"


def test_font_fallbacks_cover_all_platforms():
    for name in ("Segoe UI", "Cascadia Mono", "Consolas", "SF Pro", "Menlo", "DejaVu Sans"):
        assert name in fm.SANS_CANDIDATES or name in fm.MONO_CANDIDATES
    assert "DejaVu Sans Mono" in fm.MONO_CANDIDATES


def test_windows_icon_loads_ico_without_from_theme(qapp, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("QIcon.fromTheme no debe usarse en Windows")

    monkeypatch.setattr(QIcon, "fromTheme", forbidden)
    icon = fm.PlatformServices(platform_name="win32").app_icon()
    assert not icon.isNull()
    sizes = {size.width() for size in icon.availableSizes()}
    assert {16, 24, 32, 48, 64, 128, 256}.issubset(sizes)


def test_macos_icon_loads_icns(qapp):
    icon = fm.PlatformServices(platform_name="darwin").app_icon()
    assert not icon.isNull()


def test_linux_icon_uses_theme_then_png_fallback(qapp, monkeypatch):
    theme_icon = QIcon(str(fm.resource_path("assets", "flowmodoro-64.png")))
    monkeypatch.setattr(QIcon, "fromTheme", lambda name: theme_icon)
    assert fm.PlatformServices(platform_name="linux").app_icon().cacheKey() == theme_icon.cacheKey()

    monkeypatch.setattr(QIcon, "fromTheme", lambda name: QIcon())
    fallback = fm.PlatformServices(platform_name="linux").app_icon()
    assert not fallback.isNull()
    assert not fallback.pixmap(64, 64).isNull()


def test_fallback_icon_works_without_assets(qapp, monkeypatch):
    monkeypatch.setattr(QIcon, "fromTheme", lambda name: QIcon())
    monkeypatch.setattr(fm, "resource_path", lambda *parts: fm.Path("/ruta/que/no/existe"))
    icon = fm.PlatformServices(platform_name="win32").app_icon()
    assert not icon.isNull()
    assert not icon.pixmap(64, 64).isNull()


# ---------------------------------------------------------------------------
# CLI con y sin consola
# ---------------------------------------------------------------------------


def test_cli_version_and_help_with_console(capsys):
    args, code = fm.parse_cli(["--version"])
    assert args is None and code == 0
    assert f"flowmodoro {fm.__version__}" in capsys.readouterr().out

    args, code = fm.parse_cli(["--help"])
    assert args is None and code == 0
    out = capsys.readouterr().out
    assert "usage:" in out
    assert "--test" in out and "--version" in out


def test_cli_parse_normal_args():
    args, code = fm.parse_cli([])
    assert code is None and args is not None and args.test is False
    args, code = fm.parse_cli(["--test"])
    assert code is None and args is not None and args.test is True


def test_cli_parse_error_with_console(capsys):
    args, code = fm.parse_cli(["--no-existe"])
    assert args is None and code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


def test_cli_version_help_and_error_without_console(monkeypatch):
    shown = []

    def fake_dialog(title, text, *, error=False):
        shown.append((title, text, error))

    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    args, code = fm.parse_cli(["--version"], dialog=fake_dialog)
    assert args is None and code == 0
    assert shown[-1][0] == "Flowmodoro"
    assert fm.__version__ in shown[-1][1] and shown[-1][2] is False

    args, code = fm.parse_cli(["--help"], dialog=fake_dialog)
    assert args is None and code == 0
    assert "Ayuda" in shown[-1][0]
    assert "usage:" in shown[-1][1] and "--test" in shown[-1][1]
    assert shown[-1][2] is False

    args, code = fm.parse_cli(["--no-existe"], dialog=fake_dialog)
    assert args is None and code == 2
    assert shown[-1][0].endswith("Error") and shown[-1][2] is True
    assert "unrecognized arguments" in shown[-1][1]

    # Con argumentos normales no se muestra ningún diálogo.
    before = len(shown)
    args, code = fm.parse_cli([], dialog=fake_dialog)
    assert code is None and args is not None and len(shown) == before


def test_main_version_help_and_error_without_console_use_message_box(monkeypatch):
    # main() debe delegar la salida sin consola en _show_cli_message. No se usa
    # QMessageBox directamente para que el test sea portable a macOS (allí
    # windowTitle() puede devolver cadena vacía aunque el diálogo sea correcto).
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    shown = []

    def fake_dialog(title, text, *, error=False):
        shown.append((title, text, error))

    monkeypatch.setattr(fm, "_show_cli_message", fake_dialog)

    assert fm.main(["--version"]) == 0
    assert shown[-1][0] == "Flowmodoro"
    assert fm.__version__ in shown[-1][1] and shown[-1][2] is False

    assert fm.main(["--help"]) == 0
    assert "Ayuda" in shown[-1][0]
    assert "usage:" in shown[-1][1] and "--test" in shown[-1][1]
    assert shown[-1][2] is False

    assert fm.main(["--no-existe"]) == 2
    assert shown[-1][0].endswith("Error")
    assert "unrecognized arguments" in shown[-1][1] and shown[-1][2] is True


def test_show_cli_message_builds_qmessagebox(qapp, monkeypatch):
    # No debe lanzar excepción al construir el QMessageBox; se simula exec().
    # Se comprueban texto, icono y botón, no windowTitle (poco fiable en macOS).
    shown = {}

    def fake_exec(self):
        shown["text"] = self.text()
        shown["icon"] = self.icon()
        shown["buttons"] = self.standardButtons()
        return 0

    monkeypatch.setattr(fm.QMessageBox, "exec", fake_exec)
    fm._show_cli_message("Flowmodoro", "Texto de prueba")
    assert shown["text"] == "Texto de prueba"
    assert shown["icon"] == fm.QMessageBox.Icon.Information
    assert shown["buttons"] & fm.QMessageBox.StandardButton.Ok


def test_show_cli_message_creates_qapplication_if_missing(monkeypatch):
    # En un proceso sin QApplication, el diálogo debe poder construirse igual.
    shown = {}

    def fake_exec(self):
        shown["text"] = self.text()
        return 0

    class FakeApplication:
        _instance = None

        @classmethod
        def instance(cls):
            return cls._instance

        def __init__(self, argv):
            type(self)._instance = self

    monkeypatch.setattr(fm, "QApplication", FakeApplication)
    monkeypatch.setattr(fm.QMessageBox, "exec", fake_exec)
    fm._show_cli_message("Flowmodoro", "Texto")
    assert shown["text"] == "Texto"
    assert isinstance(FakeApplication._instance, FakeApplication)
