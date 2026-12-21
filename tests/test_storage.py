from __future__ import annotations

import csv
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import flowmodoro as fm

T0 = datetime(2026, 12, 21, 9, 0, tzinfo=timezone(timedelta(hours=1)))


def _session(
    path,
    *,
    minutes=25,
    focus_seconds=1500,
    ratio=5,
    rest=5,
    test_mode=False,
):
    fm.append_session(
        path,
        started_at=T0,
        ended_at=T0 + timedelta(minutes=minutes),
        focus_seconds=focus_seconds,
        focus_minutes=minutes,
        ratio_denominator=ratio,
        rest_minutes=rest,
        test_mode=test_mode,
    )


def test_append_session_header_and_rows(tmp_path):
    path = tmp_path / "sessions.csv"
    _session(path, minutes=25, focus_seconds=1500, ratio=5, rest=5)
    _session(path, minutes=10, focus_seconds=600, ratio=4, rest=3)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    assert rows[0]["rest_ratio"] == "1/5" and rows[0]["rest_minutes"] == "5"
    assert rows[0]["date"] == "2026-12-21"
    assert all(row["test"] == "0" for row in rows)


def test_totals_by_date_and_test_filter(tmp_path):
    path = tmp_path / "sessions.csv"
    _session(path, minutes=25, focus_seconds=1500, ratio=5, rest=5)
    _session(path, minutes=10, focus_seconds=600, ratio=4, rest=3)
    assert fm.total_focus_seconds_for_date(path, "2026-12-21") == 2100
    assert fm.total_focus_seconds_for_date(path, "2026-12-20") == 0

    _session(path, minutes=5, focus_seconds=300, ratio=5, rest=1, test_mode=True)
    assert fm.total_focus_seconds_for_date(path, "2026-12-21") == 2100
    assert (
        fm.total_focus_seconds_for_date(path, "2026-12-21", include_test=True) == 2400
    )

    with path.open("a", encoding="utf-8") as handle:
        handle.write("2026-12-21,fila,rota\n")
    assert fm.total_focus_seconds_for_date(path, "2026-12-21") == 2100
    assert fm.total_focus_seconds_for_date(tmp_path / "no-existe.csv", "2026-12-21") == 0


def test_csv_utf8_without_crlf_or_blank_lines(tmp_path):
    directory = tmp_path / "datos ñandú"
    path = directory / "sessions.csv"
    _session(path, minutes=4, focus_seconds=240, ratio=5, rest=1)
    _session(path, minutes=1, focus_seconds=60, ratio=5, rest=1, test_mode=True)

    data = path.read_bytes()
    assert b"\r" not in data
    assert b"\n\n" not in data
    assert data.endswith(b"\n")
    text = data.decode("utf-8")
    assert text.count("\n") == 3  # cabecera + 2 filas

    # Una columna extra con caracteres especiales se lee sin UnicodeDecodeError.
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write("2026-12-21,2026-12-21T09:00:00+01:00,2026-12-21T09:05:00+01:00,"
                     "300,5,1/5,1,0,sesión ñandú\n")
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[-1][None] == ["sesión ñandú"]
    assert fm.total_focus_seconds_for_date(path, "2026-12-21") == 540


def test_append_adds_newline_to_unterminated_file(tmp_path):
    path = tmp_path / "sessions.csv"
    path.write_text(
        "date,started_at,ended_at,focus_seconds,focus_minutes,rest_ratio,rest_minutes,test\n"
        "2026-12-21,a,b,60,1,1/5,1,0",
        encoding="utf-8",
    )
    _session(path, minutes=2, focus_seconds=120, ratio=5, rest=1)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    assert fm.total_focus_seconds_for_date(path, "2026-12-21") == 180


def test_today_focus_minutes(tmp_path):
    path = tmp_path / "sessions.csv"
    now = datetime(2026, 12, 21, 18, 0, tzinfo=T0.tzinfo)
    _session(path, minutes=5, focus_seconds=300, ratio=5, rest=1, test_mode=True)
    assert fm.today_focus_minutes(path, now) == 0
    assert fm.today_focus_minutes(path, now, include_test=True) == 5


# ---------------------------------------------------------------------------
# Prioridad de rutas: FLOWMODORO_DATA_DIR > portable > SO
# ---------------------------------------------------------------------------


def test_env_override_has_top_priority(tmp_path):
    base = tmp_path / "app"
    base.mkdir()
    (base / "portable").write_text("", encoding="utf-8")
    (base / "sessions.csv").write_text("", encoding="utf-8")
    override = tmp_path / "override"
    choices = {
        "FLOWMODORO_DATA_DIR": str(override),
        "XDG_DATA_HOME": str(tmp_path / "xdg"),
        "APPDATA": str(tmp_path / "appdata"),
    }
    for platform_name in ("linux", "win32", "darwin"):
        result = fm.default_data_dir(
            choices, platform_name=platform_name, home=tmp_path / "home", base_dir=base
        )
        assert result == override


def test_empty_env_override_is_ignored(tmp_path):
    base = tmp_path / "app"
    base.mkdir()
    (base / "portable").write_text("", encoding="utf-8")
    result = fm.default_data_dir(
        {"FLOWMODORO_DATA_DIR": ""},
        platform_name="linux",
        home=tmp_path / "home",
        base_dir=base,
    )
    assert result == base


def test_portable_marker_file_wins_over_os_dir(tmp_path):
    base = tmp_path / "portable-app"
    base.mkdir()
    (base / "portable").write_text("", encoding="utf-8")
    result = fm.default_data_dir(
        {"XDG_DATA_HOME": str(tmp_path / "xdg")},
        platform_name="linux",
        home=tmp_path / "home",
        base_dir=base,
    )
    assert result == base


def test_sessions_csv_next_to_executable_enables_portable_mode(tmp_path):
    base = tmp_path / "portable-app"
    base.mkdir()
    (base / "sessions.csv").write_text("", encoding="utf-8")
    for platform_name, env in (
        ("linux", {"XDG_DATA_HOME": str(tmp_path / "xdg")}),
        ("win32", {"APPDATA": str(tmp_path / "appdata")}),
        ("darwin", {}),
    ):
        result = fm.default_data_dir(
            env, platform_name=platform_name, home=tmp_path / "home", base_dir=base
        )
        assert result == base


def test_directory_named_portable_does_not_enable_portable_mode(tmp_path):
    base = tmp_path / "app"
    (base / "portable").mkdir(parents=True)
    result = fm.default_data_dir(
        {}, platform_name="linux", home=tmp_path / "home", base_dir=base
    )
    assert result == tmp_path / "home" / ".local" / "share" / "flowmodoro"


def test_linux_xdg_data_home_rules(tmp_path):
    home = tmp_path / "home"
    base = tmp_path / "app"
    base.mkdir()
    xdg = tmp_path / "xdg"
    assert (
        fm.default_data_dir(
            {"XDG_DATA_HOME": str(xdg)}, platform_name="linux", home=home, base_dir=base
        )
        == xdg / "flowmodoro"
    )
    fallback = home / ".local" / "share" / "flowmodoro"
    assert fm.default_data_dir({}, platform_name="linux", home=home, base_dir=base) == fallback
    assert (
        fm.default_data_dir(
            {"XDG_DATA_HOME": ""}, platform_name="linux", home=home, base_dir=base
        )
        == fallback
    )
    assert (
        fm.default_data_dir(
            {"XDG_DATA_HOME": "ruta/relativa"}, platform_name="linux", home=home, base_dir=base
        )
        == fallback
    )


def test_windows_appdata_rules(tmp_path):
    home = tmp_path / "home"
    base = tmp_path / "app"
    base.mkdir()
    appdata = tmp_path / "AppData" / "Roaming"
    assert (
        fm.default_data_dir(
            {"APPDATA": str(appdata)}, platform_name="win32", home=home, base_dir=base
        )
        == appdata / "flowmodoro"
    )
    for env in ({}, {"APPDATA": ""}):
        assert (
            fm.default_data_dir(env, platform_name="win32", home=home, base_dir=base)
            == home / "AppData" / "Roaming" / "flowmodoro"
        )


def test_macos_application_support(tmp_path):
    home = tmp_path / "home"
    base = tmp_path / "app"
    base.mkdir()
    expected = home / "Library" / "Application Support" / "flowmodoro"
    assert (
        fm.default_data_dir({}, platform_name="darwin", home=home, base_dir=base) == expected
    )
    assert (
        fm.default_data_dir(
            {"APPDATA": str(tmp_path / "x"), "XDG_DATA_HOME": str(tmp_path / "y")},
            platform_name="darwin",
            home=home,
            base_dir=base,
        )
        == expected
    )


def test_application_dir_frozen_uses_executable_folder(tmp_path, monkeypatch):
    exe = tmp_path / "Flowmodoro" / "Flowmodoro.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert fm.application_dir() == exe.parent

    # El marcador portable debe estar junto al .exe, no en _internal.
    (exe.parent / "portable").write_text("", encoding="utf-8")
    result = fm.default_data_dir(
        {"APPDATA": str(tmp_path / "appdata")}, platform_name="win32", home=tmp_path / "home"
    )
    assert result == exe.parent
    (exe.parent / "portable").unlink()
    result = fm.default_data_dir(
        {"APPDATA": str(tmp_path / "appdata")}, platform_name="win32", home=tmp_path / "home"
    )
    assert result == tmp_path / "appdata" / "flowmodoro"


def test_application_dir_from_source(monkeypatch):
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert fm.application_dir() == Path(fm.__file__).resolve().parent


def test_resource_path_frozen_and_source(tmp_path, monkeypatch):
    assert fm.resource_path("assets", "fonts") == (
        Path(fm.__file__).resolve().parent / "assets" / "fonts"
    )
    meipass = tmp_path / "_MEIPASS"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    assert fm.resource_path("assets", "fonts") == meipass / "assets" / "fonts"
