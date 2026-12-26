import hashlib
import json
import logging
import secrets
import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import graph, orchestrator
from app.agent.tools import Location
from app.agent.wmo import describe
from app.cache import get_cache
from app.config import get_settings
from app.db.models import Device, DevicePlace
from app.db.session import get_db, sessions
from app.services import alerts, conversations, geo, weather
from app.sources.http import SourceError

log = logging.getLogger(__name__)
router = APIRouter()
v1 = APIRouter(prefix="/v1")
Db = Annotated[AsyncSession, Depends(get_db)]
# Bounding box for India including the islands.
Lat = Annotated[float, Query(ge=6, le=38)]
Lon = Annotated[float, Query(ge=68, le=98)]
Lang = Literal["en", "hi", "ta", "te", "bn", "mr", "pa"]


@router.get("/health")
async def health() -> dict:
    return {"ok": True}


@router.get("/ready")
async def ready(db: Db):
    try:
        await db.execute(text("select 1"))
        feed = await alerts.feed_health(db)
    except Exception:
        log.exception("not ready")
        return JSONResponse({"ok": False}, 503)
    return {"ok": True, "alert_feed": feed}


@v1.get("/weather")
async def get_weather(lat: Lat, lon: Lon, db: Db) -> dict:
    try:
        w = await weather.get_weather(lat, lon)
    except SourceError as e:
        raise HTTPException(503, "Weather data is unavailable right now") from e
    d = await geo.district_at(db, lat, lon)
    for row in (w["current"], *w["hourly"], *w["daily"]):
        row["conditions"] = describe(row.get("code"))
    return {**w, "district": d.name if d else None, "state": d.state if d else None}


@v1.get("/locations/search")
async def search(q: Annotated[str, Query(min_length=2, max_length=80)], db: Db, lang: Lang = "en") -> list[dict]:
    try:
        found = await weather.search_places(q, lang)
    except SourceError:
        found = []
    return found or await geo.district_search(db, q)


@v1.get("/alerts")
async def list_alerts(db: Db, lat: Lat | None = None, lon: Lon | None = None, lang: Lang = "en") -> dict:
    if (lat is None) != (lon is None):
        raise HTTPException(422, "Give both lat and lon, or neither")
    return await (alerts.all_live(db, lang) if lat is None else alerts.alerts_at(db, lat, lon, lang))


@v1.get("/alerts/{alert_id}")
async def get_alert(alert_id: str, db: Db, lang: Lang = "en") -> dict:
    a = await alerts.alert_detail(db, alert_id, lang)
    if not a:
        raise HTTPException(404, "Alert not found")
    return {**a, "geojson": json.loads(a["geojson"]) if a["geojson"] else None}


# ---------- devices ----------


class PlaceIn(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    lat: float = Field(ge=6, le=38)
    lon: float = Field(ge=68, le=98)


class DeviceIn(BaseModel):
    push_token: str | None = Field(None, pattern=r"^Expo(nent)?PushToken\[[\w-]+\]$")
    lang: Lang = "en"
    min_severity: Literal["Minor", "Moderate", "Severe", "Extreme"] = "Moderate"
    quiet_start: int | None = Field(None, ge=0, le=23)
    quiet_end: int | None = Field(None, ge=0, le=23)
    places: list[PlaceIn] = Field(default_factory=list, max_length=10)


async def _limit(request: Request, bucket: str, per_minute: int) -> None:
    # Behind a proxy, run uvicorn with --proxy-headers and a trusted --forwarded-allow-ips.
    ip = request.client.host if request.client else "?"
    n = await get_cache().hit(f"rl:{bucket}:{ip}", 60)
    if n and n > per_minute:
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")


async def _save(db: AsyncSession, dev: Device, body: DeviceIn) -> None:
    for k in ("push_token", "lang", "min_severity", "quiet_start", "quiet_end"):
        setattr(dev, k, getattr(body, k))
    db.add(dev)
    await db.flush()
    await db.execute(delete(DevicePlace).where(DevicePlace.device_id == dev.id))
    for p in body.places:
        db.add(DevicePlace(device_id=dev.id, label=p.label, point=geo.point(p.lat, p.lon)))
    await db.commit()


async def _device(device_id: str, db: Db, x_device_secret: Annotated[str, Header()]) -> Device:
    dev = await db.get(Device, device_id)
    given = hashlib.sha256(x_device_secret.encode()).hexdigest()
    if not dev or not secrets.compare_digest(dev.secret_hash, given):
        raise HTTPException(404, "Device not found")
    return dev


@v1.post("/devices", status_code=201)
async def register(body: DeviceIn, request: Request, db: Db) -> dict:
    await _limit(request, "dev", 10)
    secret = secrets.token_urlsafe(32)
    dev = Device(id=str(uuid.uuid4()), secret_hash=hashlib.sha256(secret.encode()).hexdigest())
    await _save(db, dev, body)
    return {"id": dev.id, "secret": secret}


@v1.put("/devices/{device_id}", status_code=204)
async def update(body: DeviceIn, dev: Annotated[Device, Depends(_device)], db: Db) -> None:
    await _save(db, dev, body)


@v1.delete("/devices/{device_id}", status_code=204)
async def forget(dev: Annotated[Device, Depends(_device)], db: Db) -> None:
    await db.delete(dev)
    await db.commit()


# ---------- chat ----------


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=12)
    lang: Lang = "en"
    place: PlaceIn | None = None


# The token goes in a header, not the URL, so it stays out of access logs.
Token = Annotated[str | None, Header(alias="X-Conversation", max_length=100)]


async def _thread(token: Token = None) -> str | None:
    """The saved conversation named by the header; None when the client sends no header."""
    if token is None:
        return None
    async with sessions()() as db:  # not get_db: that would hold a connection for the whole streamed answer
        id_ = await conversations.find(db, token)
    if not id_:
        raise HTTPException(404, "Conversation not found")
    return id_


async def _need_thread(thread: Annotated[str | None, Depends(_thread)]) -> str:
    if not thread:
        raise HTTPException(404, "Conversation not found")
    return thread


@v1.post("/conversations", status_code=201)
async def start_conversation(request: Request, db: Db) -> dict:
    await _limit(request, "conv", 10)
    if get_settings().agent_engine != "graph":
        raise HTTPException(501, "Saved conversations are not enabled")
    return {"token": await conversations.create(db)}


@v1.get("/conversations/current")
async def read_conversation(thread: Annotated[str, Depends(_need_thread)]) -> dict:
    return {"turns": await graph.saved_turns(thread, await conversations.saver())}


@v1.delete("/conversations/current", status_code=204)
async def delete_conversation(thread: Annotated[str, Depends(_need_thread)], db: Db) -> None:
    await conversations.remove(db, thread)


@v1.post("/chat")
async def chat(body: ChatIn, request: Request, thread: Annotated[str | None, Depends(_thread)]) -> StreamingResponse:
    s = get_settings()
    await _limit(request, "chat", s.chat_per_minute)
    n = await get_cache().hit(f"chat:{date.today()}", 86400)
    if n is None and s.llm_provider != "ollama":
        raise HTTPException(503, "Chat is unavailable right now")  # never spend without the cap
    if n and n > s.chat_daily_cap:
        raise HTTPException(429, "Chat has reached today's limit. Weather and alerts still work.")
    here = Location(body.place.label, body.place.lat, body.place.lon) if body.place else None

    args = (body.message, [t.model_dump() for t in body.history], body.lang, here)

    async def events():
        try:
            if s.agent_engine == "graph":
                stream = graph.answer(*args, thread, await conversations.saver() if thread else None)
            else:
                stream = orchestrator.answer(*args)
            async for name, data in stream:
                yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        except Exception:
            log.exception("chat failed")
            yield f"event: error\ndata: {json.dumps({'message': 'Something went wrong. Please try again.'})}\n\n"
            return
        if thread:
            try:
                await conversations.touch(thread)
            except Exception:  # the answer has already been delivered
                log.exception("conversation not updated")

    return StreamingResponse(
        events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


router.include_router(v1)
