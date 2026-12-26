from app.sources.http import SourceError, fetch

BASE = "https://aviationweather.gov/api/data/"


async def report(icao: str) -> dict:
    out = {}
    for kind, key in (("metar", "rawOb"), ("taf", "rawTAF")):
        r = await fetch(BASE + kind, {"ids": icao, "format": "json"})
        # No report is an empty body (204) or an empty list.
        rows = r.json() if r.content.strip() else []
        out[kind] = rows[0].get(key) if rows else None
    if not any(out.values()):
        raise SourceError(f"aviationweather: no report for {icao}")
    return out
