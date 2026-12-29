"""Search live official alerts by meaning (pgvector + a local Ollama embedding model)."""

import hashlib

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Alert, AlertEmbedding
from app.services import alerts
from app.sources.http import SourceError

BATCH = 32


async def embed(texts: list[str]) -> list[list[float]]:
    s = get_settings()
    try:
        async with httpx.AsyncClient(timeout=s.llm_timeout_s) as client:
            r = await client.post(f"{s.ollama_url}/api/embed", json={"model": s.embed_model, "input": texts})
            r.raise_for_status()
            vectors = r.json()["embeddings"]
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise SourceError(f"embedding failed: {e}") from e
    if len(vectors) != len(texts):
        raise SourceError("embedding failed: wrong number of vectors")
    return vectors


def document(a: Alert) -> str:
    t = a.texts.get("en") or next(iter(a.texts.values()), {})
    return "\n".join(x for x in (a.event, t.get("headline"), t.get("instruction"), a.area_desc) if x)


def _hash(text: str) -> str:
    return hashlib.sha256(f"{get_settings().embed_model}\n{text}".encode()).hexdigest()


async def index_missing(db: AsyncSession) -> int:
    """Embed live alerts that are new or whose text changed."""
    rows = await db.execute(
        select(Alert, AlertEmbedding.content_hash)
        .outerjoin(AlertEmbedding, AlertEmbedding.feed_id == Alert.feed_id)
        .where(alerts._live())
    )
    todo = []
    for a, old in rows:
        text = document(a)
        if old != _hash(text):
            todo.append((a.feed_id, text))
    for i in range(0, len(todo), BATCH):
        part = todo[i : i + BATCH]
        vectors = await embed([text for _, text in part])
        q = insert(AlertEmbedding).values(
            [{"feed_id": f, "content_hash": _hash(t), "embedding": v} for (f, t), v in zip(part, vectors, strict=True)]
        )
        await db.execute(
            q.on_conflict_do_update(
                index_elements=["feed_id"],
                set_={"content_hash": q.excluded.content_hash, "embedding": q.excluded.embedding},
            )
        )
        await db.commit()
    return len(todo)


async def search(db: AsyncSession, query: str, lang: str = "en", limit: int = 5) -> dict:
    [vector] = await embed([query])
    distance = AlertEmbedding.embedding.cosine_distance(vector)
    rows = await db.execute(
        select(Alert)
        .join(AlertEmbedding, AlertEmbedding.feed_id == Alert.feed_id)
        .where(alerts._live(), distance <= get_settings().search_max_distance)
        .order_by(distance)
        .limit(limit)
    )
    return {"alerts": [alerts.present(a, lang) for a in rows.scalars()], "feed": await alerts.feed_health(db)}
