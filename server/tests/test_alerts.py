from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.config import get_settings
from app.db.models import Alert, Notification
from app.services import alerts, push
from app.sources import sachet
from app.sources.http import SourceError
from tests.conftest import FIX

CHENNAI, MADURAI = (13.08, 80.27), (9.92, 78.12)
CHENNAI_LGD = 568
AROUND_CHENNAI = "<a><polygon>12.9,80.1 12.9,80.4 13.3,80.4 13.3,80.1 12.9,80.1</polygon></a>"


def cap_xml(kind="Alert", severity="Severe", hours=3, codes=(), polygon=True, status="Actual"):
    now = datetime.now(UTC)
    geo = "".join(
        f"<cap:geocode><cap:valueName>LGD District Code</cap:valueName><cap:value>{c}</cap:value></cap:geocode>"
        for c in codes
    )
    poly = "<cap:parameter><cap:valueName>Polygon URL</cap:valueName><cap:value>x</cap:value></cap:parameter>"
    return f"""<cap:alert xmlns:cap="urn:oasis:names:tc:emergency:cap:1.2"><cap:identifier>IN-1_0</cap:identifier>
<cap:sender>TEST</cap:sender><cap:sent>{now.isoformat()}</cap:sent><cap:status>{status}</cap:status>
<cap:msgType>{kind}</cap:msgType><cap:info><cap:language>en-IN</cap:language><cap:event>Rain</cap:event>
<cap:urgency>Expected</cap:urgency><cap:severity>{severity}</cap:severity><cap:certainty>Likely</cap:certainty>
<cap:expires>{(now + timedelta(hours=hours)).isoformat()}</cap:expires><cap:headline>Heavy rain</cap:headline>
{poly if polygon else ""}<cap:area><cap:areaDesc>x</cap:areaDesc>{geo}</cap:area></cap:info></cap:alert>"""


class Feed:
    """Stands in for the SACHET server."""

    def __init__(self, monkeypatch):
        self.docs: dict[str, tuple[str, str]] = {}
        self.polygon: str | None = AROUND_CHENNAI
        self.down = False
        self.fetched: list[str] = []
        monkeypatch.setattr(sachet, "fetch", self.fetch)

    async def fetch(self, url, params=None):
        class R:
            text = ""

        if self.down:
            raise SourceError("down")
        r = R()
        if "rss" in url:
            r.text = "CAP" + "".join(
                f'<a href="FetchXMLFile?identifier={i}">t</a><span class="comments">{p}</span>'
                for i, (p, _) in self.docs.items()
            )
        elif "Polygon" in url:
            if self.polygon is None:
                raise SourceError("no polygon")
            r.text = self.polygon
        else:
            self.fetched.append(params["identifier"])
            r.text = self.docs[params["identifier"]][1]
        return r


@pytest.fixture
def feed(monkeypatch):
    return Feed(monkeypatch)


async def found(db, where):
    return [a["event"] for a in (await alerts.alerts_at(db, *where))["alerts"]]


async def device(api, where=CHENNAI, token="ExponentPushToken[abc]", **kw):
    r = await api.post(
        "/v1/devices",
        json={"push_token": token, "places": [{"label": "p", "lat": where[0], "lon": where[1]}], **kw},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_polygon_match_only_inside(db, feed):
    # District code covers Madurai too, but the exact polygon wins.
    feed.docs["1"] = ("t1", cap_xml(codes=[CHENNAI_LGD]))
    assert await alerts.poll_once() == {"listed": 1, "changed": 1, "failed": 0}
    assert await found(db, CHENNAI) == ["Rain"]
    assert await found(db, MADURAI) == []


async def test_district_codes_used_when_polygon_unavailable(db, feed):
    feed.polygon = None
    lgd = (await db.execute(text("select lgd_code from districts where name='Chennai'"))).scalar_one()
    feed.docs["1"] = ("t1", cap_xml(codes=[lgd]))
    await alerts.poll_once()
    assert await found(db, CHENNAI) == ["Rain"]
    assert await found(db, MADURAI) == []


async def test_alert_with_no_location_fails_loudly(db, feed):
    feed.polygon = None
    feed.docs["1"] = ("t1", cap_xml())
    assert (await alerts.poll_once())["failed"] == 1
    assert (await alerts.feed_health(db))["delayed"]


async def test_update_cancel_and_expiry(db, feed):
    feed.docs["1"] = ("t1", cap_xml(severity="Moderate"))
    await alerts.poll_once()
    assert (await alerts.poll_once())["changed"] == 0  # unchanged items are not refetched
    feed.docs["1"] = ("t2", cap_xml("Update", severity="Extreme"))
    await alerts.poll_once()
    r = await alerts.alerts_at(db, *CHENNAI)
    assert [a["severity"] for a in r["alerts"]] == ["Extreme"]
    feed.docs["1"] = ("t3", cap_xml("Cancel"))
    await alerts.poll_once()
    assert await found(db, CHENNAI) == []
    feed.docs["2"] = ("t1", cap_xml(hours=-1))
    feed.docs["3"] = ("t1", cap_xml(status="Exercise"))
    await alerts.poll_once()
    assert await found(db, CHENNAI) == []


async def test_one_bad_alert_does_not_block_others(db, feed):
    feed.docs = {"1": ("t", "garbage"), "2": ("t", cap_xml())}
    assert (await alerts.poll_once())["failed"] == 1
    assert await found(db, CHENNAI) == ["Rain"]


async def test_outage_marks_feed_delayed_and_keeps_alerts(db, feed):
    feed.docs["1"] = ("t", cap_xml())
    await alerts.poll_once()
    assert not (await alerts.feed_health(db))["delayed"]
    feed.down = True
    with pytest.raises(SourceError):
        await alerts.poll_once()
    assert await found(db, CHENNAI) == ["Rain"]
    await db.execute(text("update feed_status set last_success_at = now() - interval '1 hour'"))
    assert (await alerts.feed_health(db))["delayed"]


async def test_real_recorded_alert_reaches_amritsar(db, feed):
    raw = (FIX / "cap" / "1798117991216036.xml").read_text().replace("2026-12-25T00:41", "2099-12-25T00:41")
    feed.docs["1"], feed.polygon = ("t", raw), None
    await alerts.poll_once()
    r = await alerts.alerts_at(db, 31.63, 74.87)
    assert (r["district"], [a["event"] for a in r["alerts"]]) == ("Amritsar", ["Very Dense Fog"])


async def test_push_targets_only_affected_devices_once(db, feed, api):
    await device(api)
    await device(api, MADURAI, "ExponentPushToken[far]")
    feed.docs["1"] = ("t1", cap_xml(severity="Moderate"))
    await alerts.poll_once()
    assert await alerts.queue_notifications(db) == 1
    assert await alerts.queue_notifications(db) == 0
    # Same severity: silent. Escalation: notify again.
    feed.docs["1"] = ("t2", cap_xml("Update", severity="Moderate"))
    await alerts.poll_once()
    assert await alerts.queue_notifications(db) == 0
    feed.docs["1"] = ("t3", cap_xml("Update", severity="Extreme"))
    await alerts.poll_once()
    assert await alerts.queue_notifications(db) == 1


async def test_push_severity_filter_and_quiet_hours(db, feed, api):
    night = datetime(2026, 12, 24, 18, 30, tzinfo=UTC)  # midnight IST
    await device(api, min_severity="Severe")
    await device(api, token="ExponentPushToken[quiet]", quiet_start=22, quiet_end=6)
    feed.docs["1"] = ("t1", cap_xml(severity="Moderate"))
    await alerts.poll_once()
    assert await alerts.queue_notifications(db, night) == 0
    assert await alerts.queue_notifications(db, night + timedelta(hours=8)) == 1  # held, not lost
    feed.docs["2"] = ("t1", cap_xml(severity="Severe"))
    await alerts.poll_once()
    assert await alerts.queue_notifications(db, night) == 2  # bypasses quiet hours


async def test_delivery_dry_run_then_retry_and_uninstall(db, feed, api, monkeypatch):
    await device(api)
    feed.docs["1"] = ("t1", cap_xml())
    await alerts.poll_once()
    await alerts.queue_notifications(db)

    async def never(_):
        raise AssertionError("push must stay off by default")

    monkeypatch.setattr(push, "send", never)
    assert await alerts.deliver(db) == {"dry_run": 1}

    monkeypatch.setattr(get_settings(), "push_enabled", True)
    feed.docs["1"] = ("t2", cap_xml("Update", severity="Extreme"))
    await alerts.poll_once()
    await alerts.queue_notifications(db)
    outcome = [push.Result(False, "timeout")]

    async def send(msgs):
        assert msgs[0]["priority"] == "high" and msgs[0]["body"] == "Heavy rain"
        return outcome

    monkeypatch.setattr(push, "send", send)
    assert await alerts.deliver(db) == {"failed": 1}
    outcome[0] = push.Result(False, "DeviceNotRegistered", gone=True)
    assert await alerts.deliver(db) == {"failed": 1}
    assert await alerts.deliver(db) == {}  # token removed, no more attempts
    assert len((await db.execute(select(Notification))).all()) == 2


async def test_api_alert_detail_and_language(db, feed, api):
    raw = (FIX / "cap" / "1797824383804036.xml").read_text()
    feed.docs["9"], feed.polygon = ("t", raw), None
    await alerts.poll_once()
    r = (await api.get("/v1/alerts/9?lang=pa")).json()
    assert r["lang"] == "pa" and r["districts"] == ["Patiala"] and r["status"] == "expired"
    assert (await api.get("/v1/alerts/9?lang=ta")).json()["lang"] == "en"  # never silently translated
    assert (await api.get("/v1/alerts/nope")).status_code == 404
    assert (await db.get(Alert, "9")).geom is None
