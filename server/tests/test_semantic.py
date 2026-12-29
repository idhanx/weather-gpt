from datetime import UTC, datetime, timedelta

import pytest

from app.db.models import Alert
from app.services import semantic
from app.sources.http import SourceError


def vec(i):
    v = [0.0] * 1024
    v[i] = 1.0
    return v


async def fake_embed(texts):
    return [vec(0 if "flood" in t.lower() else 1) for t in texts]


def alert(feed_id, event, hours=6, status="active"):
    now = datetime.now(UTC)
    return Alert(
        feed_id=feed_id, identifier=feed_id, sender="IMD", msg_type="Alert", status=status, event=event,
        severity="Severe", urgency="Expected", certainty="Likely", sent_at=now, effective_at=now,
        expires_at=now + timedelta(hours=hours), area_desc="Test area",
        texts={"en": {"headline": event, "instruction": ""}}, feed_published="x", raw_xml="<a/>",
    )  # fmt: skip


@pytest.fixture(autouse=True)
def embedder(monkeypatch):
    monkeypatch.setattr(semantic, "embed", fake_embed)


async def test_search_returns_only_close_live_alerts(db):
    db.add_all(
        [alert("1", "Flood"), alert("2", "Heatwave"), alert("3", "Flood", hours=-1),
         alert("4", "Flood", status="cancelled")]
    )  # fmt: skip
    await db.commit()
    assert await semantic.index_missing(db) == 2
    assert [a["id"] for a in (await semantic.search(db, "flooding"))["alerts"]] == ["1"]


async def test_reindexes_only_changed_text(db):
    db.add(alert("1", "Flood"))
    await db.commit()
    assert await semantic.index_missing(db) == 1
    assert await semantic.index_missing(db) == 0
    (await db.get(Alert, "1")).event = "Flash flood"
    await db.commit()
    assert await semantic.index_missing(db) == 1


async def test_embedding_outage_is_reported(db, monkeypatch):
    async def down(texts):
        raise SourceError("down")

    monkeypatch.setattr(semantic, "embed", down)
    with pytest.raises(SourceError):
        await semantic.search(db, "flood")
