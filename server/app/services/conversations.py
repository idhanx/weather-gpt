"""Saved chats: an unguessable token held by the app, a row for expiry, and LangGraph checkpoints for the text.

Create the checkpoint tables with: python -m app.services.conversations
"""

import asyncio
import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import delete, func, make_url, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Conversation
from app.db.session import sessions

log = logging.getLogger(__name__)
SCHEMA = "agent"  # keeps the library's tables apart from ours
_pool: AsyncConnectionPool | None = None
_saver: AsyncPostgresSaver | None = None
_lock = asyncio.Lock()


def _dsn() -> str:
    return make_url(get_settings().database_url).set(drivername="postgresql").render_as_string(hide_password=False)


async def saver() -> AsyncPostgresSaver:
    global _pool, _saver
    async with _lock:
        if _saver is None:
            pool = AsyncConnectionPool(
                _dsn(),
                min_size=0,
                max_size=5,
                timeout=10,
                open=False,
                kwargs={
                    "autocommit": True,
                    "prepare_threshold": 0,
                    "row_factory": dict_row,
                    "options": f"-c search_path={SCHEMA}",
                },
            )
            await pool.open()
            # Saved state is plain data; refuse to rebuild any other type from the database.
            _pool, _saver = pool, AsyncPostgresSaver(pool, serde=JsonPlusSerializer(allowed_msgpack_modules=[]))
    return _saver


async def close() -> None:
    global _pool, _saver
    if _pool:
        await _pool.close()
    _pool = _saver = None


async def setup() -> None:
    async with await AsyncConnection.connect(_dsn(), autocommit=True) as c:
        await c.execute(f"create schema if not exists {SCHEMA}")
    await (await saver()).setup()


def _id(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def create(db: AsyncSession) -> str:
    token = secrets.token_urlsafe(32)
    db.add(Conversation(id=_id(token)))
    await db.commit()
    return token


async def find(db: AsyncSession, token: str) -> str | None:
    cutoff = datetime.now(UTC) - timedelta(days=get_settings().conversation_days)
    return await db.scalar(
        select(Conversation.id).where(Conversation.id == _id(token), Conversation.last_used_at > cutoff)
    )


async def touch(id_: str) -> None:
    """Record use. If the chat was deleted while an answer was being written, remove what was just saved."""
    async with sessions()() as db:
        r = await db.execute(update(Conversation).where(Conversation.id == id_).values(last_used_at=func.now()))
        await db.commit()
    if not r.rowcount:
        await (await saver()).adelete_thread(id_)


async def remove(db: AsyncSession, id_: str) -> None:
    # Row first: a turn still running then sees it gone and cleans up after itself in touch().
    await db.execute(delete(Conversation).where(Conversation.id == id_))
    await db.commit()
    await (await saver()).adelete_thread(id_)


async def purge(db: AsyncSession, batch: int = 200) -> int:
    """Delete expired chats. The text goes first, so a failure leaves the row and is retried."""
    cutoff = datetime.now(UTC) - timedelta(days=get_settings().conversation_days)
    old = (await db.scalars(select(Conversation.id).where(Conversation.last_used_at <= cutoff).limit(batch))).all()
    for id_ in old:
        await (await saver()).adelete_thread(id_)
    if old:
        await db.execute(delete(Conversation).where(Conversation.id.in_(old)))
        await db.commit()
        log.info("deleted %d expired conversations", len(old))
    return len(old)


async def main() -> None:
    await setup()
    await close()
    print("checkpoint tables ready")


if __name__ == "__main__":
    asyncio.run(main())
