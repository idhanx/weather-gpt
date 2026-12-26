"""Load district boundaries. Safe to run repeatedly: python -m app.seed"""

import asyncio
import gzip
import json
from pathlib import Path

from geoalchemy2.shape import from_shape
from shapely.geometry import MultiPolygon, shape
from sqlalchemy.dialects.postgresql import insert

from app.db.models import District
from app.db.session import engine, sessions

DATA = Path(__file__).parents[1] / "data" / "districts.geojson.gz"


async def seed() -> int:
    with gzip.open(DATA, "rt") as f:
        features = json.load(f)["features"]
    rows = []
    for f in features:
        g = shape(f["geometry"])
        g = g if g.geom_type == "MultiPolygon" else MultiPolygon([g])
        rows.append({**f["properties"], "geom": from_shape(g, srid=4326)})
    async with sessions()() as db:
        for i in range(0, len(rows), 100):
            q = insert(District).values(rows[i : i + 100])
            await db.execute(
                q.on_conflict_do_update(
                    index_elements=["lgd_code"],
                    set_={"name": q.excluded.name, "state": q.excluded.state, "geom": q.excluded.geom},
                )
            )
        await db.commit()
    return len(rows)


async def main() -> None:
    print(f"seeded {await seed()} districts")
    await engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
