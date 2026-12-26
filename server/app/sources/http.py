import asyncio
from functools import lru_cache

import httpx


class SourceError(Exception):
    """An upstream weather source failed or returned something unusable."""


@lru_cache
def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(12, connect=5), headers={"User-Agent": "weather-app/0.1"})


async def fetch(url: str, params: dict | None = None, attempts: int = 3) -> httpx.Response:
    """GET with retries for transport errors, 429 and 5xx. Other 4xx fail at once."""
    err = "unknown"
    for i in range(attempts):
        try:
            r = await client().get(url, params=params)
            if r.status_code < 400:
                return r
            err = f"HTTP {r.status_code}"
            if r.status_code != 429 and r.status_code < 500:
                break
        except httpx.TransportError as e:
            err = type(e).__name__
        if i + 1 < attempts:
            await asyncio.sleep(0.5 * 2**i)
    raise SourceError(f"{httpx.URL(url).host}: {err}")
