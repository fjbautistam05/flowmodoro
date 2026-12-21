from __future__ import annotations

import flowmodoro as fm


def test_format_clock():
    assert fm.format_clock(0) == "00:00"
    assert fm.format_clock(65.9) == "01:05"
    assert fm.format_clock(3600) == "60:00"


def test_suggested_break_minutes_examples():
    assert fm.suggested_break_minutes(25, 5) == 5
    assert fm.suggested_break_minutes(12, 5) == 2
    assert fm.suggested_break_minutes(8, 4) == 2
    assert fm.suggested_break_minutes(12, 4) == 3
    assert fm.suggested_break_minutes(6, 3) == 2
    assert fm.suggested_break_minutes(1, 5) == 1
    assert fm.suggested_break_minutes(1, 3) == 1


def test_suggested_break_minutes_formula():
    for minutes in range(1, 80):
        for denominator in (3, 4, 5):
            assert fm.suggested_break_minutes(minutes, denominator) == max(
                1, round(minutes / denominator)
            )


def test_focus_minutes_from_seconds():
    assert fm.focus_minutes_from_seconds(1) == 1
    assert fm.focus_minutes_from_seconds(300) == 5


def test_version_single_source():
    assert fm.__version__ == "1.0.1"
