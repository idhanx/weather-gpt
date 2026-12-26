import logging
from datetime import UTC, datetime

from app.cache import get_cache
from app.sources import open_meteo
from app.sources.http import SourceError

log = logging.getLogger(__name__)
FRESH_S = 15 * 60
KEEP_S = 24 * 3600


async def cached(key: str, fresh_s: int, keep_s: int, load) -> tuple[object, str, bool]:
    """Return (value, saved_at, stale). Old data is served only when the source fails."""
    cache = get_cache()
    hit = await cache.get(key)
    now = datetime.now(UTC)
    if hit and (now - datetime.fromisoformat(hit["at"])).total_seconds() < fresh_s:
        return hit["v"], hit["at"], False
    try:
        v = await load()
    except SourceError as e:
        if hit:
            log.warning("serving stale %s: %s", key, e)
            return hit["v"], hit["at"], True
        raise
    at = now.isoformat(timespec="seconds")
    await cache.set(key, {"at": at, "v": v}, keep_s)
    return v, at, False


async def get_weather(lat: float, lon: float) -> dict:
    # Two decimals is about 1 km, finer than the models, so neighbours share a cache entry.
    lat, lon = round(lat, 2), round(lon, 2)
    v, _, stale = await cached(f"wx:{lat}:{lon}", FRESH_S, KEEP_S, lambda: open_meteo.forecast(lat, lon))
    return {**v, "stale": stale}


async def search_places(q: str, lang: str = "en") -> list[dict]:
    q = " ".join(q.split())
    v, _, _ = await cached(f"geo:{lang}:{q.lower()}", 7 * 86400, 30 * 86400, lambda: open_meteo.geocode(q, lang))
    return v
