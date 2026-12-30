"""Data for the idle screen: outside weather and coming reminders for one device.

Served as GET /xiaozhi/ota/?bulletin=1. The public route has already checked that the
Device-Id header belongs to the key the device sent.
"""
import time
from datetime import date

from aiohttp import web

from config.logger import setup_logging
from plugins_func.functions import local_weather as weather
from plugins_func.functions.local_common import fetch
from plugins_func.functions.mochi_reminders import upcoming, spoken_day

CACHE = {}


class _Device:
    def __init__(self, device_id):
        self.device_id = device_id


async def outside(city):
    saved = CACHE.get(city)
    if saved and time.monotonic() - saved[0] < 600:
        return saved[1]
    lat, lon, place = await weather.find_city(city)
    point = (await fetch(f"https://api.weather.gov/points/{float(lat):.4f},{float(lon):.4f}")).json()["properties"]
    data = {"place": place.split(",")[0]}
    for station in (await fetch(point["observationStations"])).json()["features"][:3]:
        try:
            now = (await fetch(station["id"] + "/observations/latest")).json()["properties"]
            celsius, humidity = now["temperature"]["value"], now["relativeHumidity"]["value"]
            if celsius is None or humidity is None:
                continue
            data.update(temp=round(celsius * 9 / 5 + 32), humidity=round(humidity),
                        sky=(now.get("textDescription") or "")[:24])
            break
        except Exception:
            continue
    for period in (await fetch(point["forecast"])).json()["properties"]["periods"][:3]:
        data.setdefault("high" if period["isDaytime"] else "low", period["temperature"])
    if "temp" in data:
        CACHE[city] = (time.monotonic(), data)
    return data


async def feed(request):
    device = request.headers.get("Device-Id", "").lower()
    today = date.today()
    body = {"reminders": [
        {"text": item["text"], "when": spoken_day(day, today), "date": day.isoformat(), "time": item.get("time", "")}
        for day, item in upcoming(device, today)[:4]
    ]}
    city = weather.home_city(_Device(device))
    if city:
        try:
            body["weather"] = await outside(city)
        except Exception as error:
            setup_logging().bind(tag=__name__).warning(f"bulletin weather failed: {type(error).__name__}")
    return web.json_response(body)
