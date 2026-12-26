"""Behaviour only the LangGraph engine has: saved conversations and stream clean-up."""

import asyncio
import json

import pytest
from langchain_core.messages import AIMessageChunk
from sqlalchemy import text

from app.agent import graph
from app.config import get_settings
from app.db.session import sessions
from app.providers.llm import ToolCall
from app.services import conversations
from tests.test_chat import FORECAST, GraphFake, ask, sources  # noqa: F401

URL = "/v1/conversations/current"


@pytest.fixture(autouse=True)
def engine(monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_engine", "graph")


@pytest.fixture
def model(monkeypatch):
    prompts = []

    def install(*steps):
        it = iter(steps)
        monkeypatch.setattr(graph, "build_model", lambda: GraphFake(it, [], prompts))
        return prompts

    return install


async def new(api) -> dict:
    r = await api.post("/v1/conversations")
    assert r.status_code == 201
    return {"X-Conversation": r.json()["token"]}


async def say(api, headers, message):
    r = await api.post("/v1/chat", headers=headers, json={"message": message, "history": []})
    assert r.status_code == 200, r.text
    return json.loads(r.text.strip().split("\n\n")[-1].split("data: ", 1)[1])


async def stored(table="checkpoints") -> int:
    async with sessions()() as db:
        return await db.scalar(text(f"select count(*) from agent.{table}"))


async def test_conversation_is_saved_resumed_and_deleted(api, model):
    before = await stored()
    prompts = model(["Hello Asha."], ["Your name is Asha."])
    h = await new(api)
    await say(api, h, "I am Asha")
    await say(api, h, "Who am I?")
    second = [str(m.content) for m in prompts[1]]
    assert "call tools again" in second[0] and second[1].endswith("I am Asha") and second[2] == "Hello Asha."
    turns = (await api.get(URL, headers=h)).json()["turns"]
    assert [t["answer"] for t in turns] == ["Hello Asha.", "Your name is Asha."]
    assert (await api.delete(URL, headers=h)).status_code == 204
    assert (await api.get(URL, headers=h)).status_code == 404
    assert await stored() == before


async def test_tokens_are_private(api, model):
    model(["One."])
    a, b = await new(api), await new(api)
    await say(api, a, "secret question")
    assert (await api.get(URL, headers=b)).json() == {"turns": []}
    for bad in ({}, {"X-Conversation": "guess"}):
        assert (await api.get(URL, headers=bad)).status_code == 404
    assert (await api.post("/v1/chat", headers={"X-Conversation": "guess"}, json={"message": "x"})).status_code == 404
    async with sessions()() as db:
        ids = (await db.scalars(text("select id from conversations"))).all()
    assert a["X-Conversation"] not in ids  # only a hash is stored


async def test_old_figures_cannot_be_repeated_as_facts(api, model):
    model([FORECAST], ["Expect 12.5 mm."], ["As I said, 12.5 mm."])
    h = await new(api)
    chennai = {"label": "Chennai", "lat": 13.08, "lon": 80.27}
    first = await api.post("/v1/chat", headers=h, json={"message": "rain?", "place": chennai})
    assert '"fallback": false' in first.text
    # No tool call this turn, so the figure from the earlier answer is not accepted.
    assert (await say(api, h, "and again?"))["fallback"]


async def test_tool_data_is_not_saved(api, model):
    model([FORECAST], ["Expect 12.5 mm."])
    h = await new(api)
    await api.post(
        "/v1/chat", headers=h, json={"message": "rain?", "place": {"label": "Chennai", "lat": 13.08, "lon": 80.27}}
    )
    thread = conversations._id(h["X-Conversation"])
    s = (await graph.build(await conversations.saver()).aget_state({"configurable": {"thread_id": thread}})).values
    assert s["messages"] == [] and len(s["turns"]) == 1
    async with sessions()() as db:
        q = text("select count(*) from agent.checkpoint_writes where thread_id = :t")
        assert await db.scalar(q, {"t": thread}) == 0


async def test_long_conversations_are_trimmed(api, model, monkeypatch):
    monkeypatch.setattr(graph, "KEEP_TURNS", 2)
    model(["A."], ["B."], ["C."])
    h = await new(api)
    for q in ("1", "2", "3"):
        await say(api, h, q)
    assert [t["question"] for t in (await api.get(URL, headers=h)).json()["turns"]] == ["2", "3"]


async def test_expired_conversations_are_purged(api, model, db):
    before = await stored()
    model(["Hi."], ["Hi."])
    old, fresh = await new(api), await new(api)
    await say(api, old, "x")
    await say(api, fresh, "y")
    q = text("update conversations set last_used_at = now() - interval '31 days' where id = :i")
    await db.execute(q, {"i": conversations._id(old["X-Conversation"])})
    await db.commit()
    assert (await api.get(URL, headers=old)).status_code == 404  # hidden even before the worker runs
    assert await conversations.purge(db) == 1
    assert len((await api.get(URL, headers=fresh)).json()["turns"]) == 1
    await api.delete(URL, headers=fresh)
    assert await stored() == before


async def test_deleting_while_an_answer_is_written_leaves_nothing(api, model, db):
    before = await stored()
    h = await new(api)
    thread = conversations._id(h["X-Conversation"])

    class DeletesMidway:
        async def astream(self, messages):
            async with sessions()() as s:
                await conversations.remove(s, thread)
            yield AIMessageChunk(content="Done.")

    graph.build_model, real = (lambda: DeletesMidway()), graph.build_model
    try:
        await say(api, h, "x")
    finally:
        graph.build_model = real
    assert await stored() == before


async def test_stopping_early_closes_the_model_and_saves_no_turn(api):
    h = await new(api)
    thread, saver, closed = conversations._id(h["X-Conversation"]), await conversations.saver(), asyncio.Event()

    class Slow:
        async def astream(self, messages):
            try:
                yield AIMessageChunk(content="First. Second")
                await asyncio.sleep(60)
            finally:
                closed.set()

    graph.build_model, real = (lambda: Slow()), graph.build_model
    try:
        stream = graph.answer("x", [], "en", None, thread, saver)
        assert (await anext(stream))[0] == "token"
        await stream.aclose()
        await asyncio.wait_for(closed.wait(), 5)
    finally:
        graph.build_model = real
    assert await graph.saved_turns(thread, saver) == []


async def test_slow_model_times_out_to_data(api, monkeypatch):
    class Hangs:
        async def astream(self, messages):
            await asyncio.sleep(60)
            yield AIMessageChunk(content="never")

    monkeypatch.setattr(graph, "build_model", lambda: Hangs())
    monkeypatch.setattr(get_settings(), "llm_timeout_s", 0.2)
    ev = await ask(api)
    assert ev[-1][1]["fallback"] and "12.5 mm" in ev[-1][1]["text"]


@pytest.mark.parametrize("meta", [{"done_reason": "length"}, {"stop_reason": "refusal"}, {"stop_reason": "max_tokens"}])
async def test_cut_off_or_refused_answers_are_replaced(api, model, meta):
    model([FORECAST], ["It may ", AIMessageChunk(content="rain", response_metadata=meta)])
    assert (await ask(api))[-1][1]["fallback"]


async def test_tool_rounds_are_limited(api, model):
    prompts = model(*[[ToolCall(str(i), "get_forecast", {"location_id": "here"})] for i in range(10)])
    assert (await ask(api))[-1][1]["fallback"]
    assert len(prompts) == get_settings().max_tool_rounds + 1


async def test_save_failure_does_not_spoil_a_delivered_answer(api, model, monkeypatch):
    model(["Hello."])
    h = await new(api)

    async def broken(*a, **k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(type(await conversations.saver()), "aput", broken)
    r = await api.post("/v1/chat", headers=h, json={"message": "hi"})
    assert "event: done" in r.text and "event: error" not in r.text
