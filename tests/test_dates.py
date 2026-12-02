"""Проверки дат и дней недели в просьбах."""

from datetime import datetime

import pytest

from app.understanding.time_parser import parse_exact_when, parse_when

# Понедельник, вечер.
NOW = datetime(2026, 11, 30, 20, 30)


@pytest.mark.parametrize(("text", "expected"), [
    ("5 декабря в 10:00", datetime(2026, 12, 5, 10)),
    ("на 5 декабря", datetime(2026, 12, 5, 9)),
    ("5 декабря 2027 года в 7 вечера", datetime(2027, 12, 5, 19)),
    # Этот день в этом году уже прошёл.
    ("5 января в 15:00", datetime(2027, 1, 5, 15)),
    ("05.12.2026 10:00", datetime(2026, 12, 5, 10)),
    ("5.12 в 10:00", datetime(2026, 12, 5, 10)),
    ("2026-12-05 10:00", datetime(2026, 12, 5, 10)),
    ("2026-12-05T10:00:00", datetime(2026, 12, 5, 10)),
    ("в пятницу в 10:00", datetime(2026, 12, 4, 10)),
    ("в субботу", datetime(2026, 12, 5, 9)),
    ("во вторник в 18:30", datetime(2026, 12, 1, 18, 30)),
    # Сегодня понедельник: время впереди — сегодня, прошло — через неделю.
    ("в понедельник в 21:00", datetime(2026, 11, 30, 21)),
    ("в понедельник в 10:00", datetime(2026, 12, 7, 10)),
    ("в следующую среду в 12:00", datetime(2026, 12, 9, 12)),
    ("через неделю в 12:00", datetime(2026, 12, 7, 12)),
    ("через 2 дня в 8 утра", datetime(2026, 12, 2, 8)),
    ("через 2 дня", datetime(2026, 12, 2, 20, 30)),
    # Точка в таком времени не превращает его в дату.
    ("в 22.10", datetime(2026, 11, 30, 22, 10)),
])
def test_date_is_understood(text, expected):
    assert parse_when(text, NOW)[0] == expected


@pytest.mark.parametrize("text", [
    "31 февраля в 10:00", "32.12.2026 10:00", "2026-13-05 10:00", "5 декабря в 25:00",
])
def test_impossible_date_is_not_replaced_with_another_one(text):
    assert parse_when(text, NOW)[0] is None


def test_29_february_moves_to_leap_year():
    assert parse_when("29 февраля в 10:00", NOW)[0] == datetime(2028, 2, 29, 10)


@pytest.mark.parametrize(("text", "rest"), [
    ("сдать проект 5 декабря в 10:00", "сдать проект"),
    ("позвонить маме в пятницу в 18:00", "позвонить маме"),
    ("купить торт через неделю в 12:00", "купить торт"),
])
def test_date_is_removed_from_reminder_text(text, rest):
    assert parse_when(text, NOW)[1] == rest


@pytest.mark.parametrize(("text", "expected"), [
    # Именно так дату передал GigaChat, и событие попало на завтра.
    ("следующую среду в 9:30", datetime(2026, 12, 9, 9, 30)),
    ("следующая среда в 9:30", datetime(2026, 12, 9, 9, 30)),
    ("на следующей неделе в среду в 9:30", datetime(2026, 12, 9, 9, 30)),
    ("в среду на следующей неделе в 9:30", datetime(2026, 12, 9, 9, 30)),
    ("в ближайшую пятницу в 10:00", datetime(2026, 12, 4, 10)),
    ("среда, 9 декабря в 9:30", datetime(2026, 12, 9, 9, 30)),
    ("завтра вечером", datetime(2026, 12, 1, 19)),
    ("завтра вечером в 8", datetime(2026, 12, 1, 20)),
    ("в пятницу утром", datetime(2026, 12, 4, 9)),
    ("5 декабря днём", datetime(2026, 12, 5, 14)),
    ("через 10 минут", datetime(2026, 11, 30, 20, 40)),
    ("завтра в 9 утра", datetime(2026, 12, 1, 9)),
])
def test_whole_date_from_ai_is_understood(text, expected):
    assert parse_exact_when(text, NOW) == expected


@pytest.mark.parametrize("text", [
    "в день рождения в 10:00", "после каникул в 9:00", "через месяц в 10:00",
    "в следующем месяце в 10:00", "15 числа в 10:00", "на выходных в 12:00",
])
def test_partly_unknown_date_is_refused(text):
    assert parse_exact_when(text, NOW) is None


@pytest.mark.parametrize("text", [
    "напомни через месяц в 10:00 оплатить", "напомни 15 числа в 10:00 сдать работу",
    "напомни на следующей неделе в 12:00 позвонить",
])
def test_unknown_date_in_request_is_not_skipped(text):
    assert parse_when(text, NOW)[0] is None


def test_date_words_in_reminder_text_do_not_matter():
    moment, rest = parse_when("завтра в 9:00 купить билеты на следующий месяц", NOW)
    assert moment == datetime(2026, 12, 1, 9) and "билеты" in rest
