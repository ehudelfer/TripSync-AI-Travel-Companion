import hashlib
import logging
import math
from dataclasses import dataclass
from datetime import date

import httpx
import pycountry


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WeatherResult:
    summary: str
    tip: str
    fallback: bool = False


def demo_weather(city: str, day: date, fallback: bool = False) -> WeatherResult:
    seed = int(hashlib.sha256(f"{city}|{day}".encode()).hexdigest()[:4], 16)
    low, high, rain, wind = 10 + seed % 8, 20 + seed % 8, (seed % 5) * 10, 5 + seed % 20
    prefix = "Offline demo" if fallback else "Demo"
    return WeatherResult(
        f"{prefix}: {low}–{high}°C · rain {rain}% · wind {wind} km/h",
        "Illustrative only: check a real forecast before choosing layers and outdoor plans.",
        fallback,
    )


def _tip(low: float, high: float, rain: float, wind: float) -> str:
    tips = ["Bring a warm layer." if low < 10 else "Dress in light layers."]
    if rain >= 40:
        tips.append("Pack a rain jacket and consider indoor alternatives.")
    if wind >= 35:
        tips.append("Bring a windproof layer and check outdoor conditions.")
    if high >= 30:
        tips.append("Carry water and seek shade during the hottest hours.")
    return " ".join(tips)


class WeatherAgent:
    def __init__(self, client: httpx.Client, demo: bool):
        self.client = client
        self.demo = demo
        self.cache = {}

    def forecast(self, city: str, country: str, day: date) -> WeatherResult:
        if self.demo:
            return demo_weather(city, day)
        key = (city, country)
        if key not in self.cache:
            try:
                self.cache[key] = self._fetch(city, country)
            except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
                logger.warning("Weather lookup failed; using offline demo data", exc_info=True)
                self.cache[key] = None
        daily = self.cache[key]
        if daily is None:
            return demo_weather(city, day, fallback=True)
        forecast = daily.get(day.isoformat())
        if forecast is None:
            return WeatherResult(
                "Forecast unavailable for this date (forecast window is up to 16 days).",
                "Check the forecast closer to travel.",
            )
        low, high, rain, wind = forecast
        return WeatherResult(
            f"{low:g}–{high:g}°C · rain {rain:g}% · wind {wind:g} km/h",
            _tip(low, high, rain, wind),
        )

    def _fetch(self, city: str, country: str):
        if not city.strip() or not country.strip():
            raise ValueError("A city and country are required for weather lookup")
        params = {"name": city.split(",")[0].strip(), "count": 1, "language": "en"}
        if country:
            matches = [
                item for item in pycountry.countries
                if getattr(item, "common_name", item.name).upper() == country
            ]
            if matches:
                params["countryCode"] = matches[0].alpha_2
        if "countryCode" not in params:
            raise ValueError("Unrecognized weather country")
        response = self.client.get("https://geocoding-api.open-meteo.com/v1/search", params=params)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list) or not payload["results"]:
            raise ValueError("No matching weather location")
        locations = payload["results"]
        location = locations[0]
        if not isinstance(location, dict) or (
            params.get("countryCode") and location.get("country_code") != params["countryCode"]
        ) or not isinstance(location.get("name"), str) or location["name"].casefold() != params["name"].casefold():
            raise ValueError("Unverified weather location")
        response = self.client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": location["latitude"], "longitude": location["longitude"], "timezone": "auto",
                "forecast_days": 16,
                "daily": "temperature_2m_min,temperature_2m_max,precipitation_probability_max,wind_speed_10m_max",
            },
        )
        response.raise_for_status()
        payload = response.json()
        daily = payload["daily"]
        keys = ("temperature_2m_min", "temperature_2m_max", "precipitation_probability_max", "wind_speed_10m_max")
        result = {}
        for index, day in enumerate(daily["time"]):
            values = [daily[key][index] for key in keys]
            if all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) for value in values) and 0 <= values[2] <= 100 and values[3] >= 0:
                result[day] = tuple(values)
        logger.info(
            "Synchronized %s forecast days for %s, %s from Open-Meteo",
            len(result), city, country,
        )
        return result
