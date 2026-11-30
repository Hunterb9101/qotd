"""Game Day calendar rules. Expected dates were taken from a calendar, not the code."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from qotd.domain.dates import (
    MOUNTAIN_TIME,
    answer_cutoff_at,
    is_final_weekday_of_month,
    is_weekday,
    monthly_series,
    next_scoring_day,
    previous_game_day,
    question_subject,
)

# 2026-11-23 is a Monday.
WEEK = [date(2026, 11, 23) + timedelta(days=offset) for offset in range(7)]


@pytest.mark.behavior("game-day-calendar")
@pytest.mark.parametrize(("day", "expected"), list(zip(WEEK, [True, True, True, True, True, False, False])))
def test_is_weekday_accepts_monday_through_friday_only(day: date, expected: bool) -> None:
    assert is_weekday(day) is expected


@pytest.mark.behavior("game-day-calendar")
@pytest.mark.parametrize(
    ("scoring_day", "game_day"),
    [
        (date(2026, 11, 24), date(2026, 11, 23)),  # Tue -> Mon
        (date(2026, 11, 30), date(2026, 11, 27)),  # Mon -> Fri
        (date(2026, 11, 29), date(2026, 11, 27)),  # Sun -> Fri
        (date(2026, 11, 28), date(2026, 11, 27)),  # Sat -> Fri
        (date(2026, 11, 2), date(2026, 10, 30)),  # Mon -> Fri across a month
        (date(2027, 1, 1), date(2026, 12, 31)),  # Fri -> Thu across a year
        (date(2027, 1, 4), date(2027, 1, 1)),  # Mon -> Fri New Year's Day
    ],
)
def test_previous_game_day_is_the_most_recent_earlier_weekday(scoring_day: date, game_day: date) -> None:
    assert previous_game_day(scoring_day) == game_day


@pytest.mark.behavior("game-day-calendar")
@pytest.mark.parametrize(
    ("game_day", "scoring_day"),
    [
        (date(2026, 11, 26), date(2026, 11, 27)),  # Thu -> Fri
        (date(2026, 11, 27), date(2026, 11, 30)),  # Fri -> Mon
        (date(2026, 11, 28), date(2026, 11, 30)),  # Sat -> Mon
        (date(2026, 11, 29), date(2026, 11, 30)),  # Sun -> Mon
        (date(2026, 10, 30), date(2026, 11, 2)),  # Fri -> Mon across a month
        (date(2026, 12, 31), date(2027, 1, 1)),  # Thu -> Fri across a year
    ],
)
def test_next_scoring_day_is_the_next_weekday(game_day: date, scoring_day: date) -> None:
    assert next_scoring_day(game_day) == scoring_day


@pytest.mark.behavior("game-day-calendar")
@pytest.mark.parametrize(
    ("scoring_day", "utc_instant"),
    [
        (date(2026, 10, 30), datetime(2026, 10, 30, 13, tzinfo=UTC)),  # MDT, -06:00
        (date(2026, 11, 2), datetime(2026, 11, 2, 14, tzinfo=UTC)),  # MST, -07:00 (DST ended 2026-11-01)
        (date(2026, 3, 6), datetime(2026, 3, 6, 14, tzinfo=UTC)),  # MST, before DST starts 2026-03-08
        (date(2026, 3, 9), datetime(2026, 3, 9, 13, tzinfo=UTC)),  # MDT
    ],
)
def test_answer_cutoff_is_seven_am_mountain_on_either_side_of_dst(scoring_day: date, utc_instant: datetime) -> None:
    cutoff = answer_cutoff_at(scoring_day)

    assert cutoff == utc_instant
    assert cutoff.astimezone(MOUNTAIN_TIME).date() == scoring_day
    assert (cutoff.astimezone(MOUNTAIN_TIME).hour, cutoff.astimezone(MOUNTAIN_TIME).minute) == (7, 0)


@pytest.mark.behavior("game-day-calendar")
def test_friday_game_deadline_is_monday_seven_am_mountain() -> None:
    friday = date(2026, 10, 30)

    assert answer_cutoff_at(next_scoring_day(friday)) == datetime(2026, 11, 2, 14, tzinfo=UTC)


@pytest.mark.behavior("game-day-calendar")
@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 11, 30), True),  # month ends on a Monday
        (date(2026, 11, 27), False),  # a later weekday remains
        (date(2027, 1, 29), True),  # month ends on Sunday; Friday is final
        (date(2027, 1, 28), False),
        (date(2027, 1, 30), False),  # weekend days are never Game Days
        (date(2027, 1, 31), False),
        (date(2027, 2, 26), True),  # February ends on Sunday the 28th
        (date(2026, 10, 30), True),  # month ends on Saturday the 31st
        (date(2026, 10, 31), False),
    ],
)
def test_is_final_weekday_of_month(day: date, expected: bool) -> None:
    assert is_final_weekday_of_month(day) is expected


def test_question_subject_formats_the_day_for_dates_and_iso_strings() -> None:
    assert question_subject(date(2026, 11, 30)) == "QOTD - 11-30-26"
    assert question_subject("2026-01-05") == "QOTD - 01-05-26"


def test_monthly_series_is_month_and_two_digit_year() -> None:
    assert monthly_series(date(2026, 1, 5)) == "0126"
    assert monthly_series(date(2027, 12, 31)) == "1227"
