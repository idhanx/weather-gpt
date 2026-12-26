"""Build data/districts.geojson.gz from the LGD_Districts.parquet release.

Source: github.com/ramSeraph/indian_admin_boundaries (release "districts"), CC0 1.0; attribute
DataMeet and LGD/BharatMaps.
Run: uv run --with pyarrow python scripts/build_districts.py LGD_Districts.parquet
"""

import gzip
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq
import shapely

OUT = Path(__file__).parents[1] / "data" / "districts.geojson.gz"
SMALL = {"And", "Of", "The"}


def title(s: str) -> str:
    words = s.replace("&", "and").title().split()
    return " ".join(w.lower() if i and w in SMALL else w for i, w in enumerate(words))


t = pq.read_table(sys.argv[1], columns=["dtname", "stname", "dist_lgd", "geometry"]).to_pylist()


def polygons(g) -> shapely.MultiPolygon:
    """make_valid can return collections with stray lines; keep only the areas."""
    parts = [q for p in shapely.get_parts(g) if "Polygon" in p.geom_type for q in shapely.get_parts(p)]
    return shapely.MultiPolygon(parts)


by_code: dict[int, list] = {}
for r in t:
    if r["dist_lgd"]:
        by_code.setdefault(r["dist_lgd"], []).append(r)
    else:
        print("skipped, no LGD code:", r["dtname"], r["stname"])
codes = list(by_code)
geoms = [
    polygons(shapely.union_all([polygons(shapely.make_valid(shapely.from_wkb(r["geometry"]))) for r in by_code[c]]))
    for c in codes
]
# Simplifies shared borders identically, so neighbouring districts gain no gaps or overlaps.
simple = shapely.coverage_simplify(geoms, 0.004)
features = []
for c, g in zip(codes, simple, strict=True):
    mp = polygons(shapely.make_valid(shapely.set_precision(polygons(shapely.make_valid(g)), 0.0001)))
    r = by_code[c][0]
    features.append(
        {
            "type": "Feature",
            "properties": {"lgd_code": c, "name": r["dtname"].strip(), "state": title(r["stname"].strip())},
            "geometry": shapely.geometry.mapping(mp),
        }
    )
OUT.parent.mkdir(exist_ok=True)
with gzip.open(OUT, "wt") as f:
    json.dump({"type": "FeatureCollection", "features": features}, f, separators=(",", ":"))
print(len(features), "districts,", OUT.stat().st_size // 1024, "KB")
