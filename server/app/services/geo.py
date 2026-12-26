from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import District


def point(lat: float, lon: float):
    return func.ST_SetSRID(func.ST_MakePoint(lon, lat), 4326)


async def district_at(db: AsyncSession, lat: float, lon: float) -> District | None:
    p = point(lat, lon)
    # Tolerance covers coastal points lost to boundary simplification.
    q = (
        select(District)
        .where(func.ST_DWithin(District.geom, p, 0.02))
        .order_by(func.ST_Distance(District.geom, p), District.lgd_code)
        .limit(1)
    )
    return (await db.execute(q)).scalars().first()


async def district_search(db: AsyncSession, q: str, limit: int = 3) -> list[dict]:
    c = func.ST_PointOnSurface(District.geom)
    rows = await db.execute(
        select(District.name, District.state, func.ST_Y(c), func.ST_X(c))
        .where(func.lower(District.name) == q.strip().lower())
        .limit(limit)
    )
    return [
        {"name": f"{n} district", "district": n, "state": s, "lat": lat, "lon": lon, "population": 0}
        for n, s, lat, lon in rows
    ]
