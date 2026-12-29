"""Alert worker: python -m app.worker. Run exactly one instance."""

import asyncio
import logging

from app.config import get_settings
from app.db.session import sessions
from app.services import alerts, conversations, semantic
from app.sources.http import SourceError

log = logging.getLogger("worker")


async def tick() -> None:
    try:
        r = await alerts.poll_once()
        log.info("poll %s", r)
    except SourceError as e:
        log.error("alert feed unavailable: %s", e)
    # Search is optional: an embedding outage must never delay alerts or push.
    try:
        async with sessions()() as db:
            log.info("embedded %s", await semantic.index_missing(db))
    except Exception:
        log.exception("embedding failed; alert search may be incomplete")
    # Runs even when the poll failed, so stored alerts still reach devices.
    async with sessions()() as db:
        queued = await alerts.queue_notifications(db)
        while counts := await alerts.deliver(db):
            log.info("push queued=%s %s", queued, counts)
            if "failed" in counts:
                break  # retry on the next tick
        await conversations.purge(db)


async def main() -> None:
    s = get_settings()
    logging.basicConfig(level=s.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    while True:
        try:
            await tick()
        except Exception:
            log.exception("tick failed")
        await asyncio.sleep(s.sachet_poll_s)


if __name__ == "__main__":
    asyncio.run(main())
