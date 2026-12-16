"""Current conditions and US forecast for a named city, or the asking device's home city, from the National Weather Service."""
import asyncio
import os
import sys
import threading
import time
from datetime import datetime, timezone

import yaml

from config.logger import setup_logging
from plugins_func.register import register_function, ToolType
from plugins_func.functions.local_common import fetch, answer, describe

STATES = dict(zip(
    "al ak az ar ca co ct de fl ga hi id il in ia ks ky la me md ma mi mn ms mo mt ne nv nh nj nm ny nc nd oh ok or pa ri sc sd tn tx ut vt va wa wv wi wy dc".split(),
    "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|District of Columbia".split("|"),
))

DESC = describe(
    "local_weather",
    "Get real-time weather for a US city, or for the user's home if no city is named: the current "
    "temperature and conditions measured just now, and the forecast for coming days. "
    "Always call this for any question about temperature, weather, rain, snow or wind, now or later.",
    {"location": {"type": "string", "description": "US city, optionally with state, e.g. 'Denver, Colorado'. Omit for home."}},
)


FRESH_SECONDS = 600     # how long a fetched report may be reused
REFRESH_SECONDS = 240   # how often home cities are fetched ahead of time
CITIES, REPORTS = {}, {}


async def find_city(location):
    """City lookup, remembered because places do not move."""
    key = location.strip().lower()
    if key not in CITIES:
        found = await search_city(location)
        if not found or len(CITIES) >= 500:
            return found
        CITIES[key] = found
    return CITIES[key]


async def search_city(location):
    name, _, state = (part.strip() for part in location.partition(","))
    data = (await fetch("https://geocoding-api.open-meteo.com/v1/search", {"name": name, "count": 10, "language": "en"})).json()
    state = STATES.get(state.lower(), state).lower()
    for match in data.get("results", []):
        region = match.get("admin1", "")
        if match.get("country_code") == "US" and region.lower().startswith(state):
            return match["latitude"], match["longitude"], f"{match['name']}, {region}"
    return None


async def current_conditions(stations_url):
    """Latest measurement from the nearest station that has a recent temperature, or None."""
    try:
        stations = (await fetch(stations_url)).json()["features"]
    except Exception:
        return None
    for station in stations[:3]:
        try:
            now = (await fetch(station["id"] + "/observations/latest")).json()["properties"]
            celsius = now["temperature"]["value"]
            age = datetime.now(timezone.utc) - datetime.fromisoformat(now["timestamp"])
            if celsius is None or age.total_seconds() > 2 * 3600:
                continue
            sky = now.get("textDescription") or "conditions not reported"
            return f"Right now: {round(celsius * 9 / 5 + 32)} degrees Fahrenheit, {sky}."
        except Exception:
            continue
    return None


DEVICES_FILE = "data/devices.yaml"


def home_city(conn):
    """This device's city from data/devices.yaml, read on every call so edits apply at once."""
    try:
        with open(DEVICES_FILE, encoding="utf-8") as handle:
            devices = yaml.safe_load(handle)["devices"]
        return (devices.get(str(conn.device_id).lower()) or {}).get("city")
    except (OSError, KeyError, TypeError, AttributeError, yaml.YAMLError):
        return None


async def build_report(lat, lon, place):
    """Fetches current conditions and forecast, and remembers the result."""
    point = (await fetch(f"https://api.weather.gov/points/{float(lat):.4f},{float(lon):.4f}")).json()
    forecast, current = await asyncio.gather(
        fetch(point["properties"]["forecast"]),
        current_conditions(point["properties"]["observationStations"]),
    )
    lines = [f"{p['name']}: {p['detailedForecast']}" for p in forecast.json()["properties"]["periods"][:6]]
    reading = current or "No current reading is available; give the forecast instead."
    text = f"Weather for {place}.\n{reading}\nForecast:\n" + "\n".join(lines)
    if current:
        REPORTS[place] = (time.monotonic(), text)
    return text


async def weather_report(lat, lon, place):
    saved = REPORTS.get(place)
    if saved and time.monotonic() - saved[0] < FRESH_SECONDS:
        return saved[1]
    return await build_report(lat, lon, place)


def home_cities():
    try:
        with open(DEVICES_FILE, encoding="utf-8") as handle:
            devices = yaml.safe_load(handle)["devices"]
        return sorted({entry["city"] for entry in devices.values() if entry.get("city")})
    except (OSError, KeyError, TypeError, AttributeError, yaml.YAMLError):
        return []


async def refresh_homes():
    """Fetches every device's home city ahead of time, so asking about it is immediate."""
    while True:
        for city in home_cities():
            try:
                found = await find_city(city)
                if found:
                    await build_report(*found)
                    setup_logging().bind(tag=__name__).info(f"weather fetched ahead for {found[2]}")
            except Exception as error:
                setup_logging().bind(tag=__name__).warning(f"weather prefetch for {city} failed: {type(error).__name__}")
        await asyncio.sleep(REFRESH_SECONDS)


# Only in the running server, not in scripts that import this module.
if os.path.basename(sys.argv[0]) == "app.py":
    threading.Thread(target=lambda: asyncio.run(refresh_homes()), daemon=True).start()


@register_function("local_weather", DESC, ToolType.SYSTEM_CTL)
async def local_weather(conn, location: str = None):
    try:
        wanted = location or home_city(conn)
        if not wanted:
            return answer("No home location is set for this device. Ask the user which city they mean.")
        found = await find_city(wanted)
        if not found:
            return answer(f"No US city called '{wanted}' was found. Only US forecasts are available.")
        report = await weather_report(*found)
    except Exception as error:
        return answer(f"The weather service could not be reached ({type(error).__name__}).")
    return answer(report)
