import itertools
import json
from datetime import datetime, timedelta

import pytest
from langchain_core.messages import AIMessageChunk, ToolMessage
from sqlalchemy import text

from app.agent import graph, orchestrator, tools
from app.config import get_settings
from app.providers.llm import LLMError, ToolCall, ToolResult
from app.services import weather
from app.sources import open_meteo
from app.sources.http import SourceError

CHENNAI = {"label": "Chennai", "lat": 13.08, "lon": 80.27}


def fake_forecast():
    d0 = datetime.now(tools.IST).date()
    days = [(d0 + timedelta(days=i)).isoformat() for i in range(7)]
    return {
        "source": "Open-Meteo", "kind": "model", "fetched_at": "2026-12-24T00:00:00+00:00",
        "current": {"time": f"{days[0]}T10:00", "temp_c": 27.1, "feels_like_c": 30.0, "humidity_pct": 81,
                    "rain_mm": 0.0, "wind_kmh": 11.2, "gust_kmh": 20.0, "code": 2},
        "hourly": [{"time": f"{d}T{h:02}:00", "temp_c": 25.0, "rain_mm": 0.0, "rain_chance_pct": 5, "wind_kmh": 9.0,
                    "code": 1} for d in days for h in range(24)],
        "daily": [{"time": d, "max_c": 29.4, "min_c": 23.6, "rain_mm": 12.5, "rain_chance_pct": 80,
                   "wind_max_kmh": 18.0, "gust_max_kmh": 30.0, "code": 63} for d in days],
    }  # fmt: skip


@pytest.fixture(autouse=True)
def sources(monkeypatch):
    async def forecast(lat, lon):
        return fake_forecast()

    async def geocode(q, lang="en", count=6):
        table = {
            "Madurai": [("Madurai", "Tamil Nadu", 9.92, 78.12, 900_000)],
            "Rampur": [("Rampur", "Uttar Pradesh", 28.8, 79.0, 9000), ("Rampur", "Bihar", 25.0, 84.0, 8000)],
        }
        return [dict(name=n, district=None, state=s, lat=a, lon=o, population=p) for n, s, a, o, p in table.get(q, [])]

    monkeypatch.setattr(open_meteo, "forecast", forecast)
    monkeypatch.setattr(open_meteo, "geocode", geocode)


class ClassicFake:
    """Stands in for a provider session of the hand-written loop."""

    def __init__(self, steps, seen):
        self.steps, self.seen = steps, seen

    async def step(self, results=None):
        self.seen.extend(results or [])
        for part in next(self.steps):
            if isinstance(part, Exception):
                raise part
            yield part


class GraphFake:
    """Stands in for a LangChain chat model."""

    def __init__(self, steps, seen, prompts):
        self.steps, self.seen, self.prompts = steps, seen, prompts

    async def astream(self, messages):
        self.prompts.append(messages)
        new = list(itertools.takewhile(lambda m: isinstance(m, ToolMessage), reversed(messages)))
        self.seen.extend(ToolResult(None, m.content, m.status == "error") for m in reversed(new))
        for i, part in enumerate(next(self.steps)):
            if isinstance(part, Exception):
                raise part
            if isinstance(part, ToolCall):
                call = {"name": part.name, "args": json.dumps(part.args), "id": part.id, "index": i}
                yield AIMessageChunk(content="", tool_call_chunks=[call])
            else:
                yield part if isinstance(part, AIMessageChunk) else AIMessageChunk(content=part)


@pytest.fixture(params=["classic", "graph"])
def engine_name(request, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_engine", request.param)
    return request.param


@pytest.fixture
def script(monkeypatch, engine_name):
    """Replace the model with scripted steps; returns the tool results it was given."""
    seen = []

    def install(*steps):
        it = iter(steps)
        monkeypatch.setattr(orchestrator, "start_session", lambda *a: ClassicFake(it, seen))
        monkeypatch.setattr(graph, "build_model", lambda: GraphFake(it, seen, []))
        return seen

    return install


async def ask(api, message="Will it rain tomorrow?", **kw):
    r = await api.post("/v1/chat", json={"message": message, "place": CHENNAI, **kw})
    assert r.status_code == 200, r.text
    blocks = [b.split("\n", 1) for b in r.text.strip().split("\n\n")]
    return [(a.removeprefix("event: "), json.loads(b.removeprefix("data: "))) for a, b in blocks]


FORECAST = ToolCall("1", "get_forecast", {"location_id": "here", "start_day": 1})


async def test_grounded_answer(api, script):
    script([FORECAST], ["Yes. Expect 12", ".5 mm, ", "80% chance."])
    ev = await ask(api)
    names = [n for n, _ in ev]
    assert names[0] == "alert" and names[-1] == "done" and "replace" not in names
    assert next(d for n, d in ev if n == "card")["days"][0]["rain_mm"] == 12.5
    assert ev[-1][1] == {"text": "Yes. Expect 12.5 mm, 80% chance.", "fallback": False}


async def test_invented_number_never_reaches_the_user(api, script):
    script([FORECAST], ["Rain is likely. ", "Expect 95 mm of rain. ", "Stay in."])
    ev = await ask(api)
    assert not any("95" in d["text"] for n, d in ev if n in ("token", "replace", "done"))
    assert "12.5 mm" in ev[-1][1]["text"] and ev[-1][1]["fallback"]


async def test_model_failure_still_answers_from_data_in_language(api, script):
    script([FORECAST], [LLMError("down")])
    ev = await ask(api, "क्या कल बारिश होगी?", lang="hi")
    assert "बारिश 12.5 मिमी" in ev[-1][1]["text"]


async def test_model_down_from_the_start(api, script):
    script([LLMError("down")])
    ev = await ask(api)
    assert ev[0][0] == "alert" and ev[-1][1]["fallback"]
    assert "12.5 mm" in ev[-1][1]["text"] and "Chennai" in ev[-1][1]["text"]


async def test_tool_errors_go_back_to_the_model(api, script, monkeypatch):
    seen = script(
        [
            ToolCall("1", "get_forecast", {"location_id": "L9"}),
            ToolCall("2", "get_forecast", {"location_id": "here", "start_day": 40}),
            ToolCall("3", "drop_tables", {}),
            ToolCall("4", "resolve_location", {"place": "Rampur"}),
            ToolCall("5", "resolve_location", {"place": "Madurai"}),
            ToolCall("6", "resolve_location", {"place": "Nowhereville"}),
        ],
        ["Which Rampur do you mean?"],
    )
    await ask(api)
    assert [r.is_error for r in seen] == [True, True, True, False, False, True]
    assert len(json.loads(seen[3].content)["ambiguous"]) == 2
    assert json.loads(seen[4].content)["match"]["name"] == "Madurai, Tamil Nadu"


async def test_no_place_asks(api, script):
    seen = script([FORECAST], ["Which place do you mean?"])
    r = await api.post("/v1/chat", json={"message": "rain?"})
    assert r.status_code == 200 and seen[0].is_error


async def test_endless_tool_loop_stops(api, script):
    script(*[[FORECAST]] * 10)
    assert (await ask(api))[-1][1]["fallback"]


async def test_rate_limit_and_validation(api, script, monkeypatch):
    monkeypatch.setattr(get_settings(), "chat_per_minute", 1)
    script(["Hello."])
    await ask(api)
    assert (await api.post("/v1/chat", json={"message": "again"})).status_code == 429
    assert (await api.post("/v1/chat", json={"message": ""})).status_code == 422
    assert (await api.get("/v1/weather?lat=51&lon=0")).status_code == 422


async def test_weather_cache_and_stale(api, monkeypatch):
    assert (await api.get("/v1/weather?lat=13.081&lon=80.271")).json()["district"] == "Chennai"

    async def down(lat, lon):
        raise SourceError("down")

    monkeypatch.setattr(open_meteo, "forecast", down)
    assert (await api.get("/v1/weather?lat=13.079&lon=80.269")).json()["stale"] is False
    monkeypatch.setattr(weather, "FRESH_S", 0)
    r = (await api.get("/v1/weather?lat=13.08&lon=80.27")).json()
    assert r["stale"] is True and r["daily"][0]["rain_mm"] == 12.5
    assert (await api.get("/v1/weather?lat=9.92&lon=78.12")).status_code == 503


async def test_device_secret_required(api):
    d = (await api.post("/v1/devices", json={})).json()
    url = f"/v1/devices/{d['id']}"
    assert (await api.put(url, json={}, headers={"X-Device-Secret": "wrong"})).status_code == 404
    assert (await api.put(url, json={"lang": "ta"}, headers={"X-Device-Secret": d["secret"]})).status_code == 204
    assert (await api.delete(url, headers={"X-Device-Secret": d["secret"]})).status_code == 204


async def test_alerts_are_shown_for_another_place_even_if_the_model_never_asks(api, script, db):
    await db.execute(
        text("""insert into alerts (feed_id, identifier, sender, msg_type, status, event, severity, urgency, certainty,
        sent_at, expires_at, area_desc, texts, feed_published, raw_xml, geom) values ('m1', 'i', 'IMD', 'Alert',
        'active', 'Cyclone', 'Extreme', 'x', 'x', now(), now() + interval '1 hour', '',
        '{"en": {"headline": "Cyclone near Madurai", "instruction": ""}}', 'p', '',
        ST_Multi(ST_Buffer(ST_SetSRID(ST_MakePoint(78.12, 9.92), 4326), 0.1)))""")
    )
    await db.commit()
    seen = script(
        [ToolCall("1", "resolve_location", {"place": "Madurai"})],
        [ToolCall("2", "get_forecast", {"location_id": "L1"})],
        ["Expect 12.5 mm."],
    )
    ev = await ask(api, "Will it rain in Madurai?")
    shown = [a["event"] for n, d in ev if n == "alert" for a in d["alerts"]]
    assert shown == ["Cyclone"]
    assert "Cyclone near Madurai" in seen[1].content
