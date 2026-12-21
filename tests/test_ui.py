from __future__ import annotations

import csv
from datetime import datetime, timedelta

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import flowmodoro as fm


def _today_morning() -> datetime:
    now = datetime.now().astimezone()
    return now.replace(hour=9, minute=0, second=0, microsecond=0)


def _process_events():
    QApplication.processEvents()


def test_initial_ready_state_and_window_flags(window):
    win = window
    assert (win.width(), win.height()) == (360, 420)
    flags = win.windowFlags()
    assert not bool(flags & Qt.WindowType.WindowStaysOnTopHint)
    assert win.test_mode and win.time_scale == 60.0
    assert win.state == "ready" and win.stack.currentWidget() is win.ready_page
    assert win.ratio_denominator == 5 and win.ratio_buttons[5].isChecked()
    assert win.ratio_hint.text() == "1 min de descanso por cada 5 de enfoque"
    assert win.today_value.text() == "0 min"
    assert not win.sessions_file.exists()


def test_ratio_selector_is_exclusive_and_updates_hint(window):
    win = window
    win.ratio_buttons[4].click()
    _process_events()
    assert win.ratio_denominator == 4 and win.ratio_buttons[4].isChecked()
    assert win.ratio_buttons[5].isChecked() is False
    assert win.ratio_hint.text() == "1 min de descanso por cada 4 de enfoque"
    win.ratio_buttons[3].click()
    assert win.ratio_denominator == 3
    assert win.ratio_hint.text() == "1 min de descanso por cada 3 de enfoque"
    win.ratio_buttons[5].click()
    assert win.ratio_denominator == 5


def test_full_cycle_accelerated(window, monkeypatch):
    win = window
    services = win.services
    foreground_calls: list[str] = []
    monkeypatch.setattr(
        fm.FlowmodoroWindow, "raise_", lambda self: foreground_calls.append("raise_")
    )
    monkeypatch.setattr(
        fm.FlowmodoroWindow,
        "activateWindow",
        lambda self: foreground_calls.append("activateWindow"),
    )

    # -- En foco ------------------------------------------------------------
    win.start_button.click()
    _process_events()
    assert win.state == "focus" and win.stack.currentWidget() is win.focus_page
    assert win._tick_timer.isActive()
    assert win.focus_ring.mode == "focus" and win.focus_ring.peeking is False
    assert win.focus_ring.accessibleName() == "En flujo"
    assert win.peek_button.text() == "Ver tiempo"
    QTest.qWait(500)
    _process_events()
    assert win.focus_ring.peeking is False

    # Ver tiempo: visible y autoocultable.
    win.peek_button.click()
    _process_events()
    elapsed_text = win.focus_ring.focus_time_text
    assert win.focus_ring.peeking is True
    assert win.peek_button.text() == "Ocultar tiempo"
    minutes, seconds = (int(part) for part in elapsed_text.split(":"))
    assert 20 <= minutes * 60 + seconds <= 90

    win.peek_button.click()
    _process_events()
    assert win.focus_ring.peeking is False
    assert win.peek_button.text() == "Ver tiempo"

    win.peek_button.click()
    QTest.qWait(3250)
    _process_events()
    assert win.focus_ring.peeking is False
    assert win.peek_button.text() == "Ver tiempo"
    assert win.state == "focus"

    # -- Parar: guarda CSV y sugiere descanso -------------------------------
    win.stop_button.click()
    _process_events()
    assert win.state == "suggest" and win.stack.currentWidget() is win.suggest_page
    assert not win._tick_timer.isActive()
    assert win.focus_ring.mode is None
    session = win.last_session
    assert session is not None
    focus_minutes = session["focus_minutes"]
    rest_minutes = session["rest_minutes"]
    assert rest_minutes == max(1, round(focus_minutes / 5))
    assert 4 <= focus_minutes <= 7  # ~3.8 s reales x60
    expected_summary = (
        f"Trabajaste {focus_minutes} min →\n"
        f"Descanso sugerido: {rest_minutes} min"
    )
    assert win.summary_label.text() == expected_summary
    assert win.summary_detail.text() == "Proporción 1/5"
    assert win.save_warning.isHidden()
    assert win.sessions_file.is_file()

    with win.sessions_file.open(encoding="utf-8", newline="") as handle:
        saved_rows = list(csv.DictReader(handle))
    assert len(saved_rows) == 1
    row = saved_rows[0]
    assert row["date"] == session["ended_at"].date().isoformat()
    assert int(row["focus_seconds"]) == session["focus_seconds"]
    assert int(row["focus_minutes"]) == focus_minutes
    assert row["rest_ratio"] == "1/5" and int(row["rest_minutes"]) == rest_minutes
    assert row["started_at"] and row["ended_at"]
    assert row["test"] == "1"
    assert win.today_value.text() == f"{focus_minutes} min"

    # -- Descanso: cuenta atrás visible con anillo que se vacía -------------
    win.start_break_button.click()
    _process_events()
    assert win.state == "break" and win.stack.currentWidget() is win.break_page
    assert win.break_ring.mode == "countdown"
    assert win.break_ring.countdown_text == "01:00"
    assert 0.99 <= win.break_ring.progress <= 1.0
    assert win.break_ring.accessibleName().startswith("Descanso, quedan 01:")
    QTest.qWait(300)
    _process_events()
    mid_progress = win.break_ring.progress
    mid_text = win.break_ring.countdown_text
    assert 0.0 < mid_progress < 0.95
    assert mid_text != "01:00" and mid_text.startswith("00:")

    # -- Fin del descanso: Listo + notificación + sonido una sola vez --------
    QTest.qWait(950)
    _process_events()
    assert win.state == "ready" and win.stack.currentWidget() is win.ready_page
    assert services.events == ["notify", "sound"]
    assert win.alert_count == 1
    assert win.break_ring.mode is None
    assert win.today_value.text() == f"{focus_minutes} min"
    with win.sessions_file.open(encoding="utf-8", newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 1
    QTest.qWait(250)
    _process_events()
    assert services.events == ["notify", "sound"] and win.alert_count == 1
    assert foreground_calls == []  # nunca se eleva la ventana al terminar


def test_second_session_skip_and_running_break_skip(window):
    win = window
    services = win.services

    # Segunda sesión con proporción 1/3 y Saltar desde la pausa sugerida.
    win.ratio_buttons[3].click()
    win.start_button.click()
    QTest.qWait(1200)
    win.stop_button.click()
    _process_events()
    session2 = win.last_session
    assert session2 is not None
    focus2 = session2["focus_minutes"]
    rest2 = session2["rest_minutes"]
    assert session2["ratio_denominator"] == 3
    assert rest2 == max(1, round(focus2 / 3))
    assert win.summary_label.text() == (
        f"Trabajaste {focus2} min →\nDescanso sugerido: {rest2} min"
    )
    win.skip_button.click()
    _process_events()
    assert win.state == "ready" and win.stack.currentWidget() is win.ready_page
    assert services.events == [] and win.alert_count == 0

    with win.sessions_file.open(encoding="utf-8", newline="") as handle:
        saved_rows = list(csv.DictReader(handle))
    assert len(saved_rows) == 1
    total_seconds = sum(int(item["focus_seconds"]) for item in saved_rows)
    expected_today = max(0, round(total_seconds / 60.0))
    assert win.today_value.text() == f"{expected_today} min"
    assert win.today_minutes == expected_today

    # Tercera sesión: saltar un descanso en curso no notifica.
    win.ratio_buttons[5].click()
    win.start_button.click()
    QTest.qWait(250)
    win.stop_button.click()
    win.start_break_button.click()
    _process_events()
    assert win.state == "break"
    win.skip_break_button.click()
    _process_events()
    assert win.state == "ready" and win.stack.currentWidget() is win.ready_page
    QTest.qWait(1150)
    _process_events()
    assert services.events == [] and win.alert_count == 0
    with win.sessions_file.open(encoding="utf-8", newline="") as handle:
        saved_rows = list(csv.DictReader(handle))
    assert len(saved_rows) == 2
    total_seconds = sum(int(item["focus_seconds"]) for item in saved_rows)
    assert win.today_value.text() == f"{max(0, round(total_seconds / 60.0))} min"


def test_new_window_reads_existing_csv(qapp, tmp_path, services_factory):
    data_dir = tmp_path / "datos-nueva"
    path = data_dir / "sessions.csv"
    start = _today_morning()
    fm.append_session(
        path,
        started_at=start,
        ended_at=start + timedelta(minutes=25),
        focus_seconds=1500,
        focus_minutes=25,
        ratio_denominator=5,
        rest_minutes=5,
    )
    win = fm.FlowmodoroWindow(data_dir, test_mode=False, services=services_factory())
    win.show()
    _process_events()
    assert win.today_value.text() == "25 min"
    assert win.state == "ready" and win.ratio_denominator == 5
    win.close()


def test_normal_mode_clock_is_not_scaled_and_ignores_test_rows(
    qapp, tmp_path, services_factory
):
    data_dir = tmp_path / "datos-normales"
    path = data_dir / "sessions.csv"
    start = _today_morning()
    fm.append_session(
        path,
        started_at=start,
        ended_at=start + timedelta(minutes=5),
        focus_seconds=300,
        focus_minutes=5,
        ratio_denominator=5,
        rest_minutes=1,
        test_mode=True,
    )
    services = services_factory(platform_name="linux")
    win = fm.FlowmodoroWindow(data_dir, test_mode=False, services=services)
    win.show()
    _process_events()
    today = _today_morning().date().isoformat()
    assert win.time_scale == 1.0
    assert win.today_value.text() == "0 min"  # fila test=1 ignorada en modo normal
    assert fm.total_focus_seconds_for_date(path, today) == 0

    win.start_focus()
    QTest.qWait(250)
    elapsed_now = win._elapsed_focus_seconds()
    win.stop_focus()
    _process_events()
    session = win.last_session
    assert session is not None
    assert 0.15 <= elapsed_now <= 0.8
    assert session["focus_seconds"] == 1
    assert session["focus_minutes"] == 1
    assert session["test_mode"] is False
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[-1]["test"] == "0"
    session_day = session["ended_at"].date().isoformat()
    assert (
        fm.total_focus_seconds_for_date(path, session_day)
        == session["focus_seconds"]
    )
    win.skip_button.click()
    win.close()


def test_save_error_shows_warning_and_still_suggests_break(
    qapp, tmp_path, services_factory
):
    not_a_dir = tmp_path / "archivo"
    not_a_dir.write_text("no soy un directorio", encoding="utf-8")
    win = fm.FlowmodoroWindow(not_a_dir, test_mode=True, services=services_factory())
    win.show()
    _process_events()
    win.start_focus()
    QTest.qWait(80)
    win.stop_focus()
    _process_events()
    assert win.state == "suggest"
    assert win.last_session["save_error"]
    assert not win.save_warning.isHidden()
    assert "No se pudo guardar" in win.save_warning.text()
    win.close()
