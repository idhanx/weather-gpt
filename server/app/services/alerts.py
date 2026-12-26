"""Official alert ingestion, lookup and push matching. Nothing here depends on the LLM."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from geoalchemy2.shape import from_shape
from sqlalchemy import and_, delete, exists, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Alert, AlertDistrict, Device, DevicePlace, District, FeedStatus, Notification
from app.db.session import sessions
from app.services import push
from app.services.geo import district_at, point
from app.sources import sachet
from app.sources.http import SourceError

log = logging.getLogger(__name__)
FEED = "sachet"
IST = ZoneInfo("Asia/Kolkata")
RANK = {"Unknown": 0, "Minor": 1, "Moderate": 2, "Severe": 3, "Extreme": 4}
MAX_ATTEMPTS = 3


# ---------- ingestion ----------


async def ingest(db: AsyncSession, item: sachet.FeedItem) -> None:
    cap, raw = await sachet.fetch_cap(item.feed_id)
    geom, codes = None, cap.lgd_codes
    over = cap.msg_type == "Cancel" or cap.expires_at <= datetime.now(UTC)
    # Boundaries can be 2 MB each and most listed alerts have ended, so fetch only live ones.
    if cap.has_polygon and not over:
        try:
            geom = await sachet.fetch_polygon(item.feed_id)
        except SourceError:
            if not codes:
                raise  # nothing left to locate it by: fail so the next poll retries
            log.warning("alert %s: polygon unavailable, using district codes", item.feed_id)
    if geom is None and not codes and not over:
        log.error("alert %s has no usable area; listed but never matched to a place", item.feed_id)

    status = "active"
    if cap.msg_type == "Cancel":
        status = "cancelled"
    elif cap.status != "Actual" or cap.msg_type not in ("Alert", "Update"):
        status = "ignored"  # tests, exercises, acks
    values = {
        "feed_id": item.feed_id,
        "identifier": cap.identifier,
        "sender": cap.sender,
        "msg_type": cap.msg_type,
        "status": status,
        "event": cap.event,
        "severity": cap.severity,
        "urgency": cap.urgency,
        "certainty": cap.certainty,
        "sent_at": cap.sent_at,
        "effective_at": cap.effective_at,
        "expires_at": cap.expires_at,
        "area_desc": cap.area_desc,
        "texts": cap.texts,
        "geom": from_shape(geom, srid=4326) if geom is not None else None,
        "feed_published": item.published,
        "raw_xml": raw,
    }
    q = insert(Alert).values(values)
    await db.execute(
        q.on_conflict_do_update(
            index_elements=["feed_id"],
            set_={**{k: q.excluded[k] for k in values if k != "feed_id"}, "updated_at": func.now()},
        )
    )
    await db.execute(delete(AlertDistrict).where(AlertDistrict.feed_id == item.feed_id))
    if codes:
        await db.execute(insert(AlertDistrict).values([{"feed_id": item.feed_id, "lgd_code": c} for c in codes]))


async def poll_once() -> dict:
    """Fetch the index and every new or changed alert. One bad alert never blocks the others."""
    try:
        items = await sachet.fetch_index()
    except SourceError as e:
        await _feed_status(error=str(e))
        raise
    async with sessions()() as db:
        known = {i: p for i, p in await db.execute(select(Alert.feed_id, Alert.feed_published))}
    todo = [i for i in items if known.get(i.feed_id) != i.published]
    failed = []
    gate = asyncio.Semaphore(2)  # the server drops connections at higher concurrency

    async def one(item: sachet.FeedItem) -> None:
        async with gate:
            try:
                async with sessions()() as db:
                    await ingest(db, item)
                    await db.commit()
            except Exception as e:  # isolate the item; it is retried on the next poll
                log.exception("alert %s failed", item.feed_id)
                failed.append(f"{item.feed_id}: {e}")

    await asyncio.gather(*(one(i) for i in todo))
    await _feed_status(ok=not failed, error="; ".join(failed)[:2000] or None)
    return {"listed": len(items), "changed": len(todo), "failed": len(failed)}


async def _feed_status(ok: bool = False, error: str | None = None) -> None:
    """An incomplete poll is not a success: users must learn that alerts may be missing."""
    v = {"last_error": error} | ({"last_success_at": datetime.now(UTC)} if ok else {})
    async with sessions()() as db:
        await db.execute(
            insert(FeedStatus).values(name=FEED, **v).on_conflict_do_update(index_elements=["name"], set_=v)
        )
        await db.commit()


# ---------- lookup ----------


def _live():
    return and_(Alert.status == "active", Alert.expires_at > func.now())


def _covers(p, lgd):
    """Exact polygon when we have one (with about 1 km margin), else the issuer's district list."""
    by_code = exists().where(AlertDistrict.feed_id == Alert.feed_id, AlertDistrict.lgd_code == lgd)
    return or_(func.ST_DWithin(Alert.geom, p, 0.01), and_(Alert.geom.is_(None), by_code))


async def feed_health(db: AsyncSession) -> dict:
    s = await db.get(FeedStatus, FEED, populate_existing=True)
    at = s.last_success_at if s else None
    stale = at is None or datetime.now(UTC) - at > timedelta(seconds=get_settings().alert_feed_stale_s)
    return {"last_checked": at.isoformat(timespec="seconds") if at else None, "delayed": stale}


def present(a: Alert, lang: str) -> dict:
    """Issuer's own words only. If they did not publish `lang`, return English and say so."""
    use = lang if a.texts.get(lang, {}).get("headline") else ("en" if "en" in a.texts else next(iter(a.texts)))
    return {
        "id": a.feed_id,
        "event": a.event,
        "severity": a.severity,
        "urgency": a.urgency,
        "certainty": a.certainty,
        "headline": a.texts[use]["headline"],
        "instruction": a.texts[use]["instruction"],
        "lang": use,
        "issuer": a.sender,
        "area": a.area_desc,
        "sent_at": a.sent_at.isoformat(),
        "effective_at": a.effective_at.isoformat() if a.effective_at else None,
        "expires_at": a.expires_at.isoformat(),
        "status": a.status if a.expires_at > datetime.now(UTC) or a.status != "active" else "expired",
    }


def _worst_first(rows: list[Alert]) -> list[Alert]:
    return sorted(rows, key=lambda a: (-RANK.get(a.severity, 0), -a.sent_at.timestamp()))


async def alerts_at(db: AsyncSession, lat: float, lon: float, lang: str = "en") -> dict:
    d = await district_at(db, lat, lon)
    rows = (await db.execute(select(Alert).where(_live(), _covers(point(lat, lon), d.lgd_code if d else -1)))).scalars()
    return {
        "district": d.name if d else None,
        "state": d.state if d else None,
        "alerts": [present(a, lang) for a in _worst_first(list(rows))],
        "feed": await feed_health(db),
    }


async def all_live(db: AsyncSession, lang: str = "en") -> dict:
    rows = (await db.execute(select(Alert).where(_live()))).scalars()
    return {"alerts": [present(a, lang) for a in _worst_first(list(rows))], "feed": await feed_health(db)}


async def alert_detail(db: AsyncSession, feed_id: str, lang: str = "en") -> dict | None:
    a = await db.get(Alert, feed_id)
    if not a:
        return None
    geo = (await db.execute(select(func.ST_AsGeoJSON(Alert.geom, 4)).where(Alert.feed_id == feed_id))).scalar()
    names = (
        await db.execute(
            select(District.name)
            .join(AlertDistrict, AlertDistrict.lgd_code == District.lgd_code)
            .where(AlertDistrict.feed_id == feed_id)
            .order_by(District.name)
        )
    ).scalars()
    return {**present(a, lang), "texts": a.texts, "districts": list(names), "geojson": geo}


# ---------- push ----------


def in_quiet_hours(start: int | None, end: int | None, hour: int) -> bool:
    if start is None or end is None or start == end:
        return False
    return start <= hour < end if start < end else hour >= start or hour < end


async def queue_notifications(db: AsyncSession, now: datetime | None = None) -> int:
    """Create a pending row per (alert, device) that should be told and has not been."""
    hour = (now or datetime.now(UTC)).astimezone(IST).hour
    lgd = (
        select(District.lgd_code)
        .where(func.ST_DWithin(District.geom, DevicePlace.point, 0.02))
        .order_by(func.ST_Distance(District.geom, DevicePlace.point), District.lgd_code)
        .limit(1)
        .correlate(DevicePlace)
        .scalar_subquery()
    )
    pairs = await db.execute(
        select(Alert.feed_id, Alert.severity, Device)
        .ext(distinct_on(Alert.feed_id, Device.id))
        .select_from(Alert)
        .join(DevicePlace, _covers(DevicePlace.point, lgd))
        .join(Device, Device.id == DevicePlace.device_id)
        .where(_live(), Device.push_token.is_not(None))
    )
    told: dict[tuple[str, str], int] = {}
    for f, d, s in await db.execute(
        select(Notification.feed_id, Notification.device_id, Notification.severity)
        .join(Alert, Alert.feed_id == Notification.feed_id)
        .where(_live())
    ):
        told[(f, d)] = max(told.get((f, d), -1), RANK.get(s, 0))
    new = []
    for feed_id, severity, dev in pairs:
        rank = RANK.get(severity, 0)
        # An unrated alert is sent rather than silently dropped.
        if severity in RANK and rank and rank < RANK.get(dev.min_severity, 0):
            continue
        if rank <= told.get((feed_id, dev.id), -1):
            continue
        # Held, not dropped: still matched on the first pass after quiet hours if still live.
        if rank < RANK["Severe"] and in_quiet_hours(dev.quiet_start, dev.quiet_end, hour):
            continue
        new.append({"feed_id": feed_id, "device_id": dev.id, "severity": severity, "status": "pending"})
    if new:
        await db.execute(insert(Notification).values(new).on_conflict_do_nothing())
    await db.commit()
    return len(new)


async def deliver(db: AsyncSession) -> dict[str, int]:
    rows = (
        await db.execute(
            select(Notification, Alert, Device)
            .join(Alert, Alert.feed_id == Notification.feed_id)
            .join(Device, Device.id == Notification.device_id)
            .where(
                _live(),
                Notification.status.in_(("pending", "failed")),
                Notification.attempts < MAX_ATTEMPTS,
                Device.push_token.is_not(None),
            )
            .order_by(Notification.id)
            .limit(push.BATCH)
        )
    ).all()
    counts: dict[str, int] = {}
    if not rows:
        return counts
    if not get_settings().push_enabled:
        for n, *_ in rows:
            n.status = "dry_run"
        await db.commit()
        return {"dry_run": len(rows)}
    messages = [push.message(d.push_token, present(a, d.lang)) for _, a, d in rows]
    results = await push.send(messages)
    for (n, _, d), r in zip(rows, results, strict=True):
        n.attempts += 1
        n.status, n.error = ("sent", None) if r.ok else ("failed", r.error)
        if r.gone:
            d.push_token = None  # app uninstalled
        counts[n.status] = counts.get(n.status, 0) + 1
    await db.commit()
    return counts
