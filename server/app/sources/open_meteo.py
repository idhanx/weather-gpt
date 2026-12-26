"""Open-Meteo adapter. The free tier is for non-commercial use only; data is CC BY 4.0.

Key suffixes (_c, _mm, _kmh, _pct, _hpa, _m) are load-bearing: the answer checker uses them
to know which unit a number belongs to.
"""

import asyncio
from datetime import UTC, date, datetime, timedelta

from app.sources.http import SourceError, fetch

FORECAST = "https://api.open-meteo.com/v1/forecast"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
MARINE = "https://marine-api.open-meteo.com/v1/marine"
GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
TZ = "Asia/Kolkata"

CURRENT = {
    "temperature_2m": "temp_c",
    "apparent_temperature": "feels_like_c",
    "relative_humidity_2m": "humidity_pct",
    "precipitation": "rain_mm",
    "wind_speed_10m": "wind_kmh",
    "wind_gusts_10m": "gust_kmh",
    "weather_code": "code",
}
HOURLY = {
    "temperature_2m": "temp_c",
    "precipitation": "rain_mm",
    "precipitation_probability": "rain_chance_pct",
    "wind_speed_10m": "wind_kmh",
    "weather_code": "code",
}
DAILY = {
    "temperature_2m_max": "max_c",
    "temperature_2m_min": "min_c",
    "precipitation_sum": "rain_mm",
    "precipitation_probability_max": "rain_chance_pct",
    "wind_speed_10m_max": "wind_max_kmh",
    "wind_gusts_10m_max": "gust_max_kmh",
    "weather_code": "code",
}


def _rows(block: dict, names: dict[str, str]) -> list[dict]:
    return [
        {"time": t, **{out: block[src][i] for src, out in names.items() if src in block}}
        for i, t in enumerate(block["time"])
    ]


def _parse(fn, *args):
    try:
        return fn(*args)
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise SourceError(f"open-meteo: unexpected response ({type(e).__name__})") from e


async def forecast(lat: float, lon: float) -> dict:
    r = await fetch(
        FORECAST,
        {
            "latitude": lat,
            "longitude": lon,
            "timezone": TZ,
            "forecast_days": 7,
            "current": ",".join(CURRENT),
            "hourly": ",".join(HOURLY),
            "daily": ",".join(DAILY),
        },
    )

    def build(d: dict) -> dict:
        return {
            "source": "Open-Meteo",
            "kind": "model",  # not a station observation
            "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "current": {"time": d["current"]["time"], **{o: d["current"][s] for s, o in CURRENT.items()}},
            "hourly": _rows(d["hourly"], HOURLY),
            "daily": _rows(d["daily"], DAILY),
        }

    return _parse(lambda: build(r.json()))


async def geocode(q: str, lang: str = "en", count: int = 6) -> list[dict]:
    r = await fetch(GEOCODE, {"name": q, "count": count, "countryCode": "IN", "language": lang})
    return _parse(
        lambda: [
            {
                "name": x["name"],
                "district": x.get("admin2"),
                "state": x.get("admin1"),
                "lat": x["latitude"],
                "lon": x["longitude"],
                "population": x.get("population") or 0,
            }
            for x in r.json().get("results", [])
        ]
    )


async def model_comparison(lat: float, lon: float) -> dict:
    models = {"gfs_seamless": "GFS", "ecmwf_ifs025": "ECMWF"}
    names = {"temperature_2m_max": "max_c", "temperature_2m_min": "min_c", "precipitation_sum": "rain_mm"}
    r = await fetch(
        FORECAST,
        {
            "latitude": lat,
            "longitude": lon,
            "timezone": TZ,
            "forecast_days": 5,
            "daily": ",".join(names),
            "models": ",".join(models),
        },
    )
    return _parse(
        lambda: {
            label: _rows(d, {f"{v}_{m}": out for v, out in names.items()})
            for d in [r.json()["daily"]]
            for m, label in models.items()
        }
    )


async def marine(lat: float, lon: float) -> list[dict]:
    names = {
        "wave_height_max": "wave_max_m",
        "swell_wave_height_max": "swell_max_m",
        "wave_direction_dominant": "wave_direction_deg",
    }
    r = await fetch(
        MARINE,
        {"latitude": lat, "longitude": lon, "timezone": TZ, "forecast_days": 5, "daily": ",".join(names)},
    )
    rows = _parse(lambda: _rows(r.json()["daily"], names))
    if all(x["wave_max_m"] is None for x in rows):
        raise SourceError("open-meteo: no sea data at this point")
    return rows


async def month_history(lat: float, lon: float, month: int, years: int = 10) -> list[dict]:
    """Same calendar month over past years. ERA5-style gridded reanalysis, not station records."""
    today = date.today()
    # The archive lags by several days, so only use months that ended at least 10 days ago.
    last = today.year
    while _month_end(last, month) > today - timedelta(days=10):
        last -= 1
    gate = asyncio.Semaphore(4)

    async def one(y: int) -> dict:
        async with gate:
            r = await fetch(
                ARCHIVE,
                {
                    "latitude": lat,
                    "longitude": lon,
                    "timezone": TZ,
                    "start_date": date(y, month, 1).isoformat(),
                    "end_date": _month_end(y, month).isoformat(),
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
                },
            )

        def build(d: dict) -> dict:
            hi, lo, rain = (
                [v for v in d[k] if v is not None]
                for k in ("temperature_2m_max", "temperature_2m_min", "precipitation_sum")
            )
            return {
                "year": y,
                "avg_max_c": round(sum(hi) / len(hi), 1),
                "avg_min_c": round(sum(lo) / len(lo), 1),
                "total_rain_mm": round(sum(rain), 1),
                "rainy_days": sum(v >= 2.5 for v in rain),  # IMD rainy-day threshold
            }

        return _parse(lambda: build(r.json()["daily"]))

    return list(await asyncio.gather(*(one(y) for y in range(last - years + 1, last + 1))))


def _month_end(y: int, m: int) -> date:
    return (date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)) - timedelta(days=1)
