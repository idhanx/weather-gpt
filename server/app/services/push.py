"""Expo push service client."""

import logging
from dataclasses import dataclass

import httpx

from app.sources.http import client

log = logging.getLogger(__name__)
URL = "https://exp.host/--/api/v2/push/send"
BATCH = 100


@dataclass
class Result:
    ok: bool
    error: str | None = None
    gone: bool = False


def message(token: str, alert: dict) -> dict:
    urgent = alert["severity"] in ("Severe", "Extreme")
    return {
        "to": token,
        "title": f"{alert['event']} - {alert['severity']}",
        "body": alert["headline"],
        "data": {"alertId": alert["id"]},
        "sound": "default",
        "priority": "high" if urgent else "default",
        "channelId": "alerts-urgent" if urgent else "alerts",
    }


async def send(messages: list[dict]) -> list[Result]:
    try:
        r = await client().post(URL, json=messages)
        r.raise_for_status()
        tickets = r.json()["data"]
        if len(tickets) != len(messages):
            raise ValueError("ticket count mismatch")
    except (httpx.HTTPError, KeyError, ValueError) as e:
        log.error("push batch failed: %s", e)
        return [Result(False, str(e)[:300])] * len(messages)
    out = []
    for t in tickets:
        code = (t.get("details") or {}).get("error")
        ok = t.get("status") == "ok"
        out.append(Result(ok, None if ok else (code or t.get("message", "unknown")), code == "DeviceNotRegistered"))
    return out
