"""NDMA SACHET feed. The "RSS" URL returns HTML; each linked item is a CAP 1.2 document."""

import html
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime

from defusedxml.ElementTree import ParseError, fromstring
from shapely import make_valid
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

from app.config import get_settings
from app.sources.http import SourceError, fetch

log = logging.getLogger(__name__)
NS = {"c": "urn:oasis:names:tc:emergency:cap:1.2"}
ITEM = re.compile(
    r"FetchXMLFile\?identifier=(\w+)\"[^>]*>(.*?)</a>.*?<span class=\"comments\">\s*(.*?)\s*</span>", re.S
)
# The feed uses its own labels (e.g. "PN" for Punjabi), not only BCP-47.
LANGS = {"PN": "pa"}


@dataclass
class FeedItem:
    feed_id: str
    title: str
    published: str


@dataclass
class CapAlert:
    identifier: str
    sender: str
    status: str
    msg_type: str
    sent_at: datetime
    event: str
    severity: str
    urgency: str
    certainty: str
    effective_at: datetime | None
    expires_at: datetime
    area_desc: str
    texts: dict[str, dict[str, str]]
    lgd_codes: set[int] = field(default_factory=set)
    has_polygon: bool = False


def parse_index(page: str) -> list[FeedItem]:
    items = [FeedItem(i, html.unescape(t).strip(), p) for i, t, p in ITEM.findall(page)]
    # An empty but healthy feed still has the page title; anything else means the format changed.
    if not items and "CAP" not in page:
        raise SourceError("sachet: feed page not recognised")
    if len(items) != page.count("FetchXMLFile?identifier="):
        raise SourceError("sachet: feed page layout changed")
    return items


def parse_cap(xml: str) -> CapAlert:
    try:
        root = fromstring(xml)
        infos = root.findall("c:info", NS)
        if not infos:
            raise ValueError("no info block")

        def txt(node, tag: str) -> str:
            return (node.findtext(f"c:{tag}", "", NS) or "").strip()

        texts, codes, polygon = {}, set(), False
        for i in infos:
            raw = txt(i, "language") or "en"
            lang = LANGS.get(raw.upper(), raw.split("-")[0].lower())
            texts[lang] = {"headline": txt(i, "headline"), "instruction": txt(i, "instruction")}
            for g in i.iterfind(".//c:geocode", NS):
                if txt(g, "valueName") == "LGD District Code" and txt(g, "value").isdigit():
                    codes.add(int(txt(g, "value")))
            polygon |= any(txt(p, "valueName") == "Polygon URL" for p in i.findall("c:parameter", NS))
        main = next((i for i in infos if txt(i, "language").lower().startswith("en")), infos[0])
        return CapAlert(
            identifier=txt(root, "identifier"),
            sender=txt(root, "sender"),
            status=txt(root, "status"),
            msg_type=txt(root, "msgType"),
            sent_at=datetime.fromisoformat(txt(root, "sent")),
            event=txt(main, "event"),
            severity=txt(main, "severity") or "Unknown",
            urgency=txt(main, "urgency") or "Unknown",
            certainty=txt(main, "certainty") or "Unknown",
            effective_at=datetime.fromisoformat(e) if (e := txt(main, "effective")) else None,
            expires_at=datetime.fromisoformat(txt(main, "expires")),
            area_desc=(main.findtext("c:area/c:areaDesc", "", NS) or "").strip(),
            texts=texts,
            lgd_codes=codes,
            has_polygon=polygon,
        )
    except (ParseError, ValueError) as e:
        raise SourceError(f"sachet: bad CAP document ({e})") from e


def parse_polygon(xml: str, tolerance: float = 0.003) -> MultiPolygon | None:
    """CAP polygons are "lat,lon"; geometry needs lon,lat. Simplified to roughly 300 m."""
    try:
        root = fromstring(xml)
        shapes = []
        for el in root.iter():
            if el.tag.rsplit("}", 1)[-1] != "polygon" or not (el.text or "").strip():
                continue
            pts = [tuple(map(float, p.split(",")[:2])) for p in el.text.split()]
            if len(pts) >= 4:
                shapes.append(make_valid(Polygon([(lon, lat) for lat, lon in pts])))
    except (ParseError, ValueError) as e:
        raise SourceError(f"sachet: bad polygon ({e})") from e
    if not shapes:
        return None
    merged = make_valid(unary_union(shapes).simplify(tolerance))
    parts = [g for g in getattr(merged, "geoms", [merged]) if g.geom_type in ("Polygon", "MultiPolygon")]
    polys = [p for g in parts for p in getattr(g, "geoms", [g])]
    return MultiPolygon(polys) if polys else None


async def fetch_index() -> list[FeedItem]:
    return parse_index((await fetch(get_settings().sachet_base + "rss/rss_india.xml")).text)


async def fetch_cap(feed_id: str) -> tuple[CapAlert, str]:
    r = await fetch(get_settings().sachet_base + "FetchXMLFile", {"identifier": feed_id})
    return parse_cap(r.text), r.text


async def fetch_polygon(feed_id: str) -> MultiPolygon | None:
    r = await fetch(get_settings().sachet_base + "FetchPolygonXMLFile", {"identifier": feed_id})
    return parse_polygon(r.text)
