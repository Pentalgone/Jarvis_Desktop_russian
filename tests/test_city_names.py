import pytest

from app.memory.city_names import to_nominative


@pytest.mark.parametrize(("spoken", "expected"), [
    ("Липецке", "Липецк"), ("липецке", "Липецк"), ("Москве", "Москва"), ("Минске", "Минск"),
    ("Ростове", "Ростов"), ("Воронеже", "Воронеж"), ("Екатеринбурге", "Екатеринбург"),
    ("Тюмени", "Тюмень"), ("Самаре", "Самара"), ("Нижнем Новгороде", "Нижний Новгород"),
    ("Владивостоке", "Владивосток"), ("Сочи", "Сочи"),
])
def test_city_from_locative(spoken, expected):
    assert to_nominative(spoken) == expected


@pytest.mark.parametrize("city", ["Липецк", "Москва", "Тверь", "Химки", "Санкт-Петербург"])
def test_nominative_stays_the_same(city):
    assert to_nominative(city) == city
