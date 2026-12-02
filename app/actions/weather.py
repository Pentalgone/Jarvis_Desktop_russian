"""Погода с бесплатного сервиса Open-Meteo. Ключ для него не нужен."""

import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.secure_connection import SECURE_CONTEXT

TIMEOUT_SECONDS = 6
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
MAX_FORECAST_DAYS = 7
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# Коды погоды из документации Open-Meteo (стандарт WMO).
WEATHER_CODES = {
    0: "ясно", 1: "почти ясно", 2: "переменная облачность", 3: "пасмурно",
    45: "туман", 48: "туман с изморозью", 51: "лёгкая морось", 53: "морось", 55: "сильная морось",
    56: "ледяная морось", 57: "сильная ледяная морось", 61: "небольшой дождь", 63: "дождь",
    65: "сильный дождь", 66: "ледяной дождь", 67: "сильный ледяной дождь",
    71: "небольшой снег", 73: "снег", 75: "сильный снег", 77: "снежная крупа",
    80: "небольшой ливень", 81: "ливень", 82: "сильный ливень", 85: "снегопад",
    86: "сильный снегопад", 95: "гроза", 96: "гроза с градом", 99: "сильная гроза с градом",
}


class WeatherError(Exception):
    """Погоду узнать не удалось."""


def city_name_variants(spoken: str) -> list[str]:
    """Подбирает начальную форму: «в Москве» -> «Москва», «в Минске» -> «Минск»."""
    name = spoken.strip()
    if name.endswith("е"):
        return [name[:-1] + "а", name[:-1], name[:-1] + "ь", name]
    if name.endswith("и"):
        return [name, name[:-1] + "ь", name[:-1] + "я"]
    return [name]


def _get_json(url: str, parameters: dict) -> dict:
    request = Request(f"{url}?{urlencode(parameters)}", headers={"User-Agent": "desktop-assistant"})
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS, context=SECURE_CONTEXT) as response:
            return json.load(response)
    except (OSError, ValueError) as error:
        # OSError включает и ошибки сети, и слишком долгое ожидание.
        raise WeatherError("сервис погоды не отвечает, проверьте интернет") from error


def find_place(spoken_city: str) -> dict:
    """Проверяет все варианты названия и выбирает самый населённый город."""
    places = []
    for name in city_name_variants(spoken_city):
        found = _get_json(GEOCODING_URL, {"name": name, "language": "ru", "count": 5})
        # Поиск неточный, поэтому берём только города с таким же названием.
        places += [
            place for place in found.get("results", [])
            if place.get("name", "").lower() == name.lower()
        ]
    if not places:
        raise WeatherError(f"не нашёл город «{spoken_city}»")
    # У деревень население часто не указано, тогда считаем его нулевым.
    return max(places, key=lambda place: place.get("population") or 0)


def get_weather(spoken_city: str) -> str:
    """Возвращает короткое описание текущей погоды."""
    place = find_place(spoken_city)
    try:
        forecast = _get_json(FORECAST_URL, {
            "latitude": place["latitude"], "longitude": place["longitude"],
            "current": "temperature_2m,weather_code,wind_speed_10m", "wind_speed_unit": "ms",
        })
        current = forecast["current"]
        temperature = round(current["temperature_2m"])
        description = WEATHER_CODES.get(current["weather_code"], "погода без точного описания")
        wind = round(current["wind_speed_10m"])
    except (KeyError, TypeError) as error:
        raise WeatherError("сервис погоды прислал непонятный ответ") from error
    return f"{place['name']}: {temperature:+d}°, {description}, ветер {wind} м/с"


def get_forecast(spoken_city: str, days: int = 3) -> str:
    """Возвращает прогноз на несколько дней, начиная с сегодняшнего."""
    if not 1 <= days <= MAX_FORECAST_DAYS:
        raise WeatherError(f"прогноз есть только на срок от 1 до {MAX_FORECAST_DAYS} дней")
    place = find_place(spoken_city)
    try:
        daily = _get_json(FORECAST_URL, {
            "latitude": place["latitude"], "longitude": place["longitude"],
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                     "precipitation_probability_max",
            "timezone": "auto", "forecast_days": days,
        })["daily"]
        lines = [
            f"{date}: от {round(low):+d}° до {round(high):+d}°, "
            f"{WEATHER_CODES.get(code, 'погода без точного описания')}, "
            f"вероятность осадков {'неизвестна' if rain is None else f'{round(rain)}%'}"
            for date, code, high, low, rain in zip(
                daily["time"], daily["weather_code"], daily["temperature_2m_max"],
                daily["temperature_2m_min"], daily["precipitation_probability_max"],
            )
        ]
    except (KeyError, TypeError) as error:
        raise WeatherError("сервис погоды прислал непонятный ответ") from error
    return f"{place['name']}. " + "; ".join(lines)
