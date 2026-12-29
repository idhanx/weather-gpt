"""Tools the LLM may call. Every weather fact in an answer originates here."""

import calendar
import json
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.agent.wmo import describe
from app.db.session import sessions
from app.services import alerts, geo, semantic, weather
from app.sources import aviation, open_meteo
from app.sources.http import SourceError

log = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")
PLACE = Field(description='"here" for the user\'s own location, or an id such as "L1" from resolve_location')


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Resolve(Args):
    place: str = Field(min_length=2, max_length=80, description="Town, village or district only, in English letters")


class Place(Args):
    location_id: str = PLACE


class Forecast(Place):
    start_day: int = Field(0, ge=0, le=6, description="0 = today, 1 = tomorrow, 2 = day after tomorrow")
    days: int = Field(1, ge=1, le=7, description="How many days to return")
    detail: Literal["daily", "hourly"] = Field("daily", description='"hourly" for questions about a time of day')


class History(Place):
    month: int = Field(ge=1, le=12)


class Airport(Args):
    icao: str = Field(pattern=r"^[A-Z]{4}$", description="ICAO code, e.g. VOMM for Chennai, VIDP for Delhi")


class Search(Args):
    query: str = Field(min_length=3, max_length=200, description="What kind of alert, in the user's own words")


@dataclass
class Location:
    name: str
    lat: float
    lon: float


@dataclass
class Context:
    """State for one user turn. Location ids live here, so the model cannot invent coordinates."""

    lang: str
    now: datetime
    locations: dict[str, Location] = field(default_factory=dict)
    results: list[tuple[str, dict]] = field(default_factory=list)
    cards: list[dict] = field(default_factory=list)
    alerts: dict[str, dict] = field(default_factory=dict)
    sources: dict[str, dict] = field(default_factory=dict)

    def loc(self, id_: str) -> Location:
        if id_ not in self.locations:
            raise ToolError(
                "The user's location is unknown. Ask which place they mean."
                if id_ == "here"
                else f"Unknown location_id {id_!r}. Call resolve_location first."
            )
        return self.locations[id_]

    def source(self, name: str, at: str | None, note: str = "") -> None:
        self.sources[name] = {"name": name, "at": at, "note": note}


class ToolError(Exception):
    """Message is safe to show to the model."""


def day_label(d: date, today: date) -> str:
    rel = {0: "today", 1: "tomorrow", 2: "day after tomorrow"}.get((d - today).days)
    return f"{rel}, {d:%A %d %B}" if rel else f"{d:%A %d %B}"


def _wx(row: dict) -> dict:
    return {k: v for k, v in row.items() if k != "code"} | {"conditions": describe(row.get("code"))}


async def resolve_location(c: Context, a: Resolve) -> dict:
    # The geocoder only matches Indian scripts when told the language.
    found = await weather.search_places(a.place, "en" if a.place.isascii() else c.lang)
    if not found:
        async with sessions()() as db:
            found = await geo.district_search(db, a.place)
    if not found:
        raise ToolError(f"No place in India matches {a.place!r}. Ask the user for the nearest town or district.")
    exact = [f for f in found if f["name"].lower() == a.place.strip().lower()]
    pool = sorted(exact or found, key=lambda f: -f["population"])
    # One dominant match is chosen; otherwise the user must decide.
    clear = len(pool) == 1 or pool[0]["population"] >= max(20_000, 5 * pool[1]["population"])
    out = []
    for f in pool[: 1 if clear else 4]:
        id_ = f"L{len([k for k in c.locations if k != 'here']) + 1}"
        parts = [f["name"], f.get("district"), f.get("state")]
        name = ", ".join(dict.fromkeys(p for p in parts if p))
        c.locations[id_] = Location(name, f["lat"], f["lon"])
        out.append({"location_id": id_, "name": name})
    if clear:
        return {"match": out[0]}
    return {
        "ambiguous": out,
        "next": "Ask the user which one they mean, unless they already said the district or state.",
    }


async def _alerts(c: Context, p: Location) -> dict:
    async with sessions()() as db:
        r = await alerts.alerts_at(db, p.lat, p.lon, c.lang)
    c.source("NDMA SACHET", r["feed"]["last_checked"], "delayed" if r["feed"]["delayed"] else "")
    c.alerts.update({x["id"]: x for x in r["alerts"]})
    return alert_summary(p.name, r)


async def _with_alerts(c: Context, a: Place, out: dict) -> dict:
    """Attach official alerts to weather for any place other than the user's own.

    The model has been seen saying "no alerts" for a place it never checked, so this is not left to it.
    Alerts for "here" are already in the system prompt.
    """
    return out if a.location_id == "here" else {**out, **await _alerts(c, c.loc(a.location_id))}


async def get_active_alerts(c: Context, a: Place) -> dict:
    return await _alerts(c, c.loc(a.location_id))


async def search_alerts(c: Context, a: Search) -> dict:
    try:
        async with sessions()() as db:
            r = await semantic.search(db, a.query, c.lang)
    except SourceError:
        raise ToolError("Alert search is unavailable. Ask for a place and use get_active_alerts.") from None
    c.source("NDMA SACHET", r["feed"]["last_checked"], "delayed" if r["feed"]["delayed"] else "")
    c.alerts.update({x["id"]: x for x in r["alerts"]})
    out = alert_summary("India", r)
    for row, x in zip(out["official_alerts"], r["alerts"], strict=False):
        row["area"] = x["area"]
    out["scope"] = "Closest matches by meaning across India, not a complete list. It may not cover the user's location."
    return out


async def get_current_weather(c: Context, a: Place) -> dict:
    p = c.loc(a.location_id)
    w = await weather.get_weather(p.lat, p.lon)
    c.source(w["source"], w["fetched_at"], "stale" if w["stale"] else "")
    c.cards.append({"type": "current", "place": p.name, **w["current"], "stale": w["stale"], "source": w["source"]})
    out = {
        "place": p.name,
        "kind": "weather model estimate, not a station reading",
        "data_is_old": w["stale"],
        **_wx(w["current"]),
    }
    return await _with_alerts(c, a, out)


async def get_forecast(c: Context, a: Forecast) -> dict:
    p = c.loc(a.location_id)
    w = await weather.get_weather(p.lat, p.lon)
    c.source(w["source"], w["fetched_at"], "stale" if w["stale"] else "")
    today = c.now.date()
    lo = today + timedelta(days=a.start_day)
    hi = lo + timedelta(days=a.days)
    days = [d for d in w["daily"] if lo <= date.fromisoformat(d["time"]) < hi]
    if not days:
        raise ToolError("No forecast for those days. The forecast covers the next 7 days.")
    c.cards.append({"type": "daily", "place": p.name, "days": days, "stale": w["stale"], "source": w["source"]})
    out: dict[str, Any] = {
        "place": p.name,
        "data_is_old": w["stale"],
        "days": [{"day": day_label(date.fromisoformat(d["time"]), today), **_wx(d)} for d in days],
    }
    if len(days) > 1:
        out["period_total"] = {"rain_mm": round(sum(d["rain_mm"] or 0 for d in days), 1)}
    if a.detail == "hourly":
        now = c.now.replace(tzinfo=None) - timedelta(hours=1)
        rows = [
            h for h in w["hourly"]
            if lo <= (t := datetime.fromisoformat(h["time"])).date() < hi and t >= now
        ]  # fmt: skip
        step = 1 if a.days == 1 else 3
        out["hours"] = [{**_wx(h), "time": f"{datetime.fromisoformat(h['time']):%a %d %b %H:%M}"} for h in rows[::step]]
        if step > 1:
            out["hours_note"] = "Every third hour only; use the daily rows for totals and extremes."
    return await _with_alerts(c, a, out)


def alert_summary(place: str, r: dict) -> dict:
    keys = ("event", "severity", "headline", "instruction", "issuer", "expires_at")
    out = {"place": place, "official_alerts": [{k: x[k] for k in keys} for x in r["alerts"][:5]]}
    if r["feed"]["delayed"]:
        out["warning"] = "The alert feed is delayed. Tell the user that alerts may be missing."
    elif not r["alerts"]:
        out["note"] = "No official alert found. This does not mean conditions are safe."
    return out


async def get_climate_history(c: Context, a: History) -> dict:
    p = c.loc(a.location_id)
    lat, lon = round(p.lat, 1), round(p.lon, 1)
    rows, at, _ = await weather.cached(
        f"hist:{lat}:{lon}:{a.month}", 30 * 86400, 60 * 86400, lambda: open_meteo.month_history(lat, lon, a.month)
    )
    c.source("Open-Meteo historical reanalysis", at)

    def mean(k: str) -> float:
        return round(sum(r[k] for r in rows) / len(rows), 1)

    c.cards.append({"type": "climate", "place": p.name, "month": a.month, "years": rows})
    return {
        "place": p.name,
        "month": calendar.month_name[a.month],
        "kind": "gridded reanalysis, not station records",
        "average": {k: mean(k) for k in ("avg_max_c", "avg_min_c", "total_rain_mm", "rainy_days")},
        "wettest_year": max(rows, key=lambda r: r["total_rain_mm"]),
        "driest_year": min(rows, key=lambda r: r["total_rain_mm"]),
        "years": rows,
    }


async def compare_models(c: Context, a: Place) -> dict:
    p = c.loc(a.location_id)
    lat, lon = round(p.lat, 2), round(p.lon, 2)
    r, at, _ = await weather.cached(f"cmp:{lat}:{lon}", 3600, 86400, lambda: open_meteo.model_comparison(lat, lon))
    c.source("GFS and ECMWF via Open-Meteo", at)
    today = c.now.date()
    return {
        "place": p.name,
        "models": {
            m: [{**d, "day": day_label(date.fromisoformat(d["time"]), today)} for d in days] for m, days in r.items()
        },
        "note": "Large differences between models mean low confidence.",
    }


async def get_marine_forecast(c: Context, a: Place) -> dict:
    p = c.loc(a.location_id)
    lat, lon = round(p.lat, 2), round(p.lon, 2)
    r, at, _ = await weather.cached(f"sea:{lat}:{lon}", 3 * 3600, 86400, lambda: open_meteo.marine(lat, lon))
    c.source("Open-Meteo marine", at)
    today = c.now.date()
    out = {
        "place": p.name,
        "days": [{**d, "day": day_label(date.fromisoformat(d["time"]), today)} for d in r],
        "sea_note": "Model estimate. Tell the user to follow official IMD and port warnings before going to sea.",
    }
    return await _with_alerts(c, a, out)


async def get_aviation_report(c: Context, a: Airport) -> dict:
    r, at, stale = await weather.cached(f"avn:{a.icao}", 600, 3 * 3600, lambda: aviation.report(a.icao))
    c.source("AviationWeather.gov", at, "stale" if stale else "")
    c.cards.append({"type": "aviation", "icao": a.icao, **r})
    return {"icao": a.icao, **r, "note": "Not an official briefing; say so."}


TOOLS = {
    "resolve_location": (
        resolve_location,
        Resolve,
        "Find a place in India by name. Use whenever the user names a place.",
    ),
    "get_current_weather": (get_current_weather, Place, "Weather right now at a location."),
    "get_forecast": (get_forecast, Forecast, "Forecast for the next 7 days: rain, temperature, wind."),
    "get_active_alerts": (get_active_alerts, Place, "Official government disaster and weather alerts in force."),
    "search_alerts": (
        search_alerts,
        Search,
        "Search live official alerts across India by topic, e.g. coastal flooding or heatwave. "
        "For alerts at a known place use get_active_alerts.",
    ),
    "get_climate_history": (
        get_climate_history,
        History,
        "What a calendar month is usually like: temperature and rain over the past 10 years.",
    ),
    "compare_models": (compare_models, Place, "GFS versus ECMWF forecasts, for questions about forecast confidence."),
    "get_marine_forecast": (get_marine_forecast, Place, "Waves and swell at a coastal location."),
    "get_aviation_report": (get_aviation_report, Airport, "Current METAR and TAF for an airport."),
}


def _schema(model: type[BaseModel]) -> dict:
    s = model.model_json_schema()
    s.pop("title", None)
    for p in s["properties"].values():
        p.pop("title", None)
    return s


SPECS = [{"name": n, "description": d, "schema": _schema(m)} for n, (_, m, d) in TOOLS.items()]


async def run(c: Context, name: str, args: dict) -> tuple[str, bool]:
    """Execute one call. Returns (content for the model, is_error)."""
    if name not in TOOLS:
        return f"No tool named {name!r}.", True
    fn, model, _ = TOOLS[name]
    try:
        out = await fn(c, model.model_validate(args))
    except ValidationError as e:
        return "Invalid arguments: " + "; ".join(f"{x['loc']}: {x['msg']}" for x in e.errors()), True
    except ToolError as e:
        return str(e), True
    except SourceError as e:
        log.warning("%s: %s", name, e)
        return "The data source is unavailable right now. Tell the user; do not guess values.", True
    c.results.append((name, out))
    return json.dumps(out, ensure_ascii=False), False
